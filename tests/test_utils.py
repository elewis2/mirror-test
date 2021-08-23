import os
from http import HTTPStatus
import configparser
import pytest
import uuid
import pandas as pd
import vardb_expression_api.main as vdbe_api
from vardb_expression_api import db
import jwt
from vardb_expression_api.routes.expression_data import get_permitted_projects
from sqlalchemy import text

from vardb_expression_api.db.expression import (
    put_gene_ids_and_expression_values_into_db,
    verify_matrix_id,
    check_matrix_access,
    get_permitted_projects,
    get_usage_notices,
)
from vardb_schema.tools.connection_tools import get_connection, get_url, get_session_id

"""
# TODO: module docstring
# TODO: update get_url args to match pr comments of other funcs
 """


# TODO: make configurable
DEFAULT_ROLE = 'vardb_admin'


@pytest.fixture()
def session_id():
    s_id = get_session_id()
    return f'microsv_utils_test_{s_id}'


@pytest.fixture()
def matrix_lookup(session_id):
    return f'{session_id}_matrix_lookup'


@pytest.fixture()
def keycloak_roles(session_id):
    return f'{session_id}_keycloak_roles'


@pytest.fixture()
def dev_app():
    """
    Provides a client with a connection to keycloak_dev. To be used for testing permissions
    when test users are defined on the keycloak_dev side.
    """
    vdbe_api.app.config['TESTING'] = True
    vdbe_api.app.config['ENV'] = 'development'
    global_config_path = vdbe_api.global_config_path
    current_config_path = os.path.join(global_config_path, 'development.ini')
    current_config = configparser.ConfigParser()
    current_config.read(current_config_path)
    vdbe_api.app.config.keycloak = current_config['keycloak']
    vdbe_api.app.config.db = current_config['db']
    with open(vdbe_api.app.config.keycloak['keyfile'], 'r') as keycloak_keyfile:
        vdbe_api.app.config.keycloak['key'] = keycloak_keyfile.read()
    yield vdbe_api.app


@pytest.fixture()
def utils_conn(dev_app, matrix_lookup, keycloak_roles):
    with dev_app.test_client() as client:
        data = {
            "username": "vardb2_testuser_vardb_only",
            "password": "test",
        }
        # sets up the app context and initializes the db
        result = client.post('token', json=data)

        with db.Conn() as conn:

            conn.execute(
                f"""
                create temp table {matrix_lookup}
                (id text, project_ids text[], entry_date date, deleted bool);

                create temp table {keycloak_roles}
                (id text,
                project_id text,
                usage_notice text,
                keycloak_role text);
            """
            )

            conn.execute(
                f"""

                insert into {matrix_lookup} values
                ('test_matrix_1', ARRAY['pog'], now(), False),
                ('test_matrix_2', ARRAY['other'], now(), False),
                ('test_matrix_3', ARRAY['pog','other'], now(), False),
                ('test_matrix_4', ARRAY['pog','other','proj_with_usage_notice'], now(), False),
                ('test_matrix_5', ARRAY['proj_with_usage_notice'], now(), False),
                ('test_matrix_6', ARRAY['pog'], current_date -48, False),
                ('test_matrix_6', ARRAY['pog'], now(), True);


                insert into {keycloak_roles} values
                ('pog', 'pog', null, 'pog_role'),
                ('other', 'pog', null, 'nonpog_role'),
                ('proj_with_usage_notice', 'proj_with_usage_notice', 'test_usage_notice', 'pog_role');

            """
            )

            yield conn


@pytest.fixture()
def token(dev_app):
    with dev_app.test_client() as client:
        data = {
            "username": "vardb2_testuser_pog_only",
            "password": "test",
        }

        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.OK

        content = jwt.decode(
            jwt=result.json['token'],
            key=dev_app.config.keycloak['key'],
            algorithms=['RS256'],
            audience=dev_app.config.keycloak['aud'],
        )
        return content


class TestPutGeneIdsAndExpressionDataIntoDB:
    def test_empty_df_returns_empty_result(self, utils_conn, session_id):
        test_id = 0
        df = pd.DataFrame()
        tablename = f'test{test_id}_utils'
        put_gene_ids_and_expression_values_into_db(conn=utils_conn, temp_tablename=tablename, df=df)
        loaded_values = utils_conn.execute(f'select * from {tablename};')
        assert loaded_values.keys() == ['gene_id', 'expression_value']
        assert len(loaded_values.fetchall()) == 0

    def test_basic_df_works(self, utils_conn, session_id):
        test_id = 1
        df = pd.DataFrame([['A', 1], ['B', 2]], columns=['gene_id', 'expression_value'])
        tablename = f'test{test_id}_utils'
        put_gene_ids_and_expression_values_into_db(conn=utils_conn, temp_tablename=tablename, df=df)
        loaded_values = utils_conn.execute(f'select * from {tablename};').fetchall()
        assert len(loaded_values) == 2
        assert loaded_values[0] == ('A', 1.0)
        assert loaded_values[1] == ('B', 2.0)

    def test_row_num_higher_than_chunksize_works(self, utils_conn, session_id):
        test_id = 2
        df = pd.DataFrame(
            [['A', 1], ['B', 2], ['C', 3], ['D', 4], ['E', 5]],
            columns=['gene_id', 'expression_value'],
        )
        tablename = f'test{test_id}_utils'
        put_gene_ids_and_expression_values_into_db(
            conn=utils_conn, temp_tablename=tablename, df=df, chunk_size=3
        )
        loaded_values = utils_conn.execute(f'select * from {tablename};').fetchall()
        assert len(loaded_values) == 5
        assert loaded_values[0] == ('A', 1.0)
        assert loaded_values[1] == ('B', 2.0)
        assert loaded_values[2] == ('C', 3.0)
        assert loaded_values[3] == ('D', 4.0)
        assert loaded_values[4] == ('E', 5.0)

    def test_bad_column_names(self, utils_conn, session_id):
        test_id = 2
        df = pd.DataFrame(
            [['A', 1], ['B', 2], ['C', 3], ['D', 4], ['E', 5]],
            columns=['test_gene_id', 'test_expression_value'],
        )
        tablename = f'test{test_id}_utils'
        try:
            put_gene_ids_and_expression_values_into_db(
                conn=utils_conn, temp_tablename=tablename, df=df, chunk_size=3
            )
            assert False
        except AttributeError:
            assert True

    def test_extra_column_names(self, utils_conn, session_id):
        test_id = 2
        df = pd.DataFrame(
            [['A', 1, 5], ['B', 2, 6]],
            columns=['gene_id', 'third_column', 'expression_value'],
        )
        tablename = f'test{test_id}_utils'
        put_gene_ids_and_expression_values_into_db(conn=utils_conn, temp_tablename=tablename, df=df)
        loaded_values = utils_conn.execute(f'select * from {tablename};').fetchall()
        assert len(loaded_values) == 2
        assert loaded_values[0] == ('A', 5.0)
        assert loaded_values[1] == ('B', 6.0)


class TestGetUsageNotices:
    def test_gets_usage_notice(self, utils_conn, matrix_lookup, keycloak_roles):
        notices = get_usage_notices(utils_conn, 'test_matrix_4', matrix_lookup, keycloak_roles)
        assert notices

    def test_no_usage_notice_found(self, utils_conn, matrix_lookup, keycloak_roles):
        notices = get_usage_notices(utils_conn, 'test_matrix_1', matrix_lookup, keycloak_roles)
        assert not notices

    def test_gets_usage_notice_when_only_one_project_has_one(
        self, utils_conn, matrix_lookup, keycloak_roles
    ):
        notices = get_usage_notices(utils_conn, 'test_matrix_5', matrix_lookup, keycloak_roles)
        assert notices


class TestCheckMatrixAccess:
    def test_403_when_accessing_unpermitted_matrix(self, utils_conn, matrix_lookup, keycloak_roles):
        token = {'realm_access': {'roles': ['pog_role']}}
        try:
            check_matrix_access(utils_conn, token, 'test_matrix_2', matrix_lookup, keycloak_roles)
            assert False
        except Exception as e:
            assert e.code == 403

    def test_404_when_matrix_id_not_found(self, utils_conn, matrix_lookup, keycloak_roles):
        token = {'realm_access': {'roles': ['pog_role']}}
        try:
            check_matrix_access(
                utils_conn, token, 'test_matrix_not_in_db', matrix_lookup, keycloak_roles
            )
            assert False
        except Exception as e:
            assert e.code == 404

    def test_access_ok(self, utils_conn, matrix_lookup, keycloak_roles):
        token = {'realm_access': {'roles': ['pog_role']}}
        try:
            check_matrix_access(utils_conn, token, 'test_matrix_1', matrix_lookup, keycloak_roles)
            assert True
        except Exception:
            assert False

    def test_access_denied_when_missing_permissions_for_one_project_in_a_list(
        self, utils_conn, matrix_lookup, keycloak_roles
    ):
        token = {'realm_access': {'roles': ['pog_role']}}
        try:
            check_matrix_access(utils_conn, token, 'test_matrix_3', matrix_lookup, keycloak_roles)
            assert False
        except Exception as e:
            assert e.code == 403


class TestVerifyMatrixId:
    def test_matrix_id_found(self, utils_conn, matrix_lookup):
        found = verify_matrix_id(utils_conn, 'test_matrix_1', matrix_lookup)
        assert found

    def test_matrix_id_not_found(self, utils_conn, matrix_lookup):
        found = verify_matrix_id(utils_conn, 'test_matrix_8', matrix_lookup)
        assert not found

    def test_deleted_matrix_not_found(self, utils_conn, matrix_lookup, keycloak_roles):
        found = verify_matrix_id(utils_conn, 'test_matrix_6', matrix_lookup)
        assert not found
