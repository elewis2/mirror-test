import os
from http import HTTPStatus
import configparser
import pytest
import vardb_expression_api.main as vdbe_api
from vardb_expression_api import db
from sqlalchemy.schema import CreateTable
from sqlalchemy import text
from vardb_expression_api.db.stats import (
    full_name,
    ExpressionMatrixCoverageValues,
    ExpressionMatrixGeneFunctions,
    ExpressionMatrixGenes,
    ExpressionMatrixGeneStats,
    ExpressionMatrixQuartiles,
    RSEMGenes,
    GeneModel,
    GeneCrossReference,
)


@pytest.fixture()
def test_app():
    """
    Provides an app with a connection to keycloak_dev and a db that could be empty.
    To be used when running tests that will set up their own dummy data.
    """
    vdbe_api.application.config['TESTING'] = True
    vdbe_api.application.config['ENV'] = 'test'
    global_config_path = vdbe_api.global_config_path
    current_config_path = os.path.join(global_config_path, 'test.ini')
    current_config = configparser.ConfigParser()
    current_config.read(current_config_path)
    vdbe_api.application.config.keycloak = current_config['keycloak']
    vdbe_api.application.config.db = current_config['db']
    with open(vdbe_api.application.config.keycloak['keyfile'], 'r') as keycloak_keyfile:
        vdbe_api.application.config.keycloak['key'] = keycloak_keyfile.read()
    yield vdbe_api.application


@pytest.fixture(scope='session')
def session_client():
    """Provides a client for tests that expect live db data."""
    vdbe_api.application.config['TESTING'] = True
    with vdbe_api.application.test_client() as client:
        data = {'username': os.environ['API_USER'], 'password': os.environ['API_PASS']}
        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.OK
        client.environ_base['HTTP_AUTHORIZATION'] = result.json['token']
        yield client


def create_temp_test_table_stmt(table, test_tablename):
    # remove constraints as not needed for these tests and complicated to create
    table.__table__.constraints = {}

    # remove non-null constraints (makes testing setup easier)
    col_keys = table.__table__.columns.keys()
    for key in col_keys:
        table.__table__.columns[key].nullable = True

    # get the create-table sql
    stmt = str(CreateTable(table.__table__).compile())

    # insert 'temp'
    stmt = 'CREATE TEMP TABLE'.join(stmt.split('CREATE TABLE'))

    # remove DATETIME since psycopg2 doesn't recognize it without importing sqlalchemy-hawq
    stmt = 'DATE'.join(stmt.split('DATETIME'))

    # use the test tablename instead of the regular schema and tablename
    stmt = test_tablename.join(stmt.split(full_name(table)))

    # remove PRIMARY KEY (and preceding comma) since hawq doesn't support this
    stmt = stmt.split('PRIMARY KEY')[0]
    stmt = stmt.strip()
    stmt = stmt.strip(',')

    # add back the closing parenthesis
    stmt = stmt + ')'
    return stmt


class SchemaForTest:
    matrix_genefuncs = None
    matrix_quartiles = None
    matrix_expvals = None
    matrix_covg = None
    matrix_genes = None
    matrix_genestats = None
    gene_models = None
    gene_xref = None
    stored_expvals = None


def get_schema_for_test(session_id):
    schema = SchemaForTest()
    schema.matrix_genefuncs = f'{session_id}_matrix_genefuncs'
    schema.matrix_quartiles = f'{session_id}_matrix_quartiles'
    schema.matrix_expvals = f'{session_id}_matrix_expvals'
    schema.matrix_covg = f'{session_id}_matrix_covg'
    schema.matrix_genes = f'{session_id}_matrix_genes'
    schema.matrix_genestats = f'{session_id}_matrix_genestats'
    schema.gene_models = f'{session_id}_gene_models'
    schema.gene_xref = f'{session_id}_gene_xref'
    schema.stored_expvals = f'{session_id}_stored_expvals'
    return schema


def create_schema_for_test_in_db(conn, sft):
    for pair in [
        (ExpressionMatrixCoverageValues, sft.matrix_expvals),
        (ExpressionMatrixGeneStats, sft.matrix_genestats),
        (ExpressionMatrixGenes, sft.matrix_genes),
        (ExpressionMatrixGeneFunctions, sft.matrix_genefuncs),
        (ExpressionMatrixQuartiles, sft.matrix_quartiles),
        (GeneCrossReference, sft.gene_xref),
        (GeneModel, sft.gene_models),
        (RSEMGenes, sft.stored_expvals),
    ]:
        conn.execute(text(create_temp_test_table_stmt(pair[0], pair[1])))
