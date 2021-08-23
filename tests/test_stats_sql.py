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
from vardb_expression_api.db.stats_sql import CALCULATE_KIQRS, CALCULATE_PERCENTILES
from vardb_expression_api.db.stats import get_percentile_and_kiqr
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrixQuartiles,
    ExpressionMatrixCoverageValues,
)
from vardb_schema.tools.connection_tools import get_connection, get_url, get_session_id

"""
# TODO: module docstring
# TODO: update get_url args to match pr comments of other funcs
 """

# import datetime
# import re
# from argparse import Namespace
# from typing import List

# from sqlalchemy import Sequence, Table
# from sqlalchemy.engine import Connection, create_engine
# from sqlalchemy.engine.url import URL


# TODO: make configurable
DEFAULT_ROLE = 'vardb_admin'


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
def session_id():
    s_id = get_session_id()
    return f'stats_sql_test_{s_id}'


@pytest.fixture()
def matrix_expvals(session_id):
    return f'{session_id}_matrix_expvals'


@pytest.fixture()
def matrix_quartiles(session_id):
    return f'{session_id}_matrix_quartiles'


@pytest.fixture()
def stats_conn(dev_app, matrix_expvals, matrix_quartiles):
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
                create temp table {matrix_expvals}
                (
                    matrix_id text,
                    gene_id text,
                    expression_value float
                );
            """
            )
            conn.execute(
                f"""
                create temp table {matrix_quartiles}
                (
                    matrix_id text,
                    gene_id text,
                    expression_value_q1 float,
                    expression_value_q2 float,
                    expression_value_q3 float
                );
            """
            )

            yield conn


class TestKiqrSql:
    def test_sql_runs_without_error(self, session_id, stats_conn, matrix_quartiles):
        test_id = 1
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values ('A,A','A', 1.0), ('B,B1', 'B',2.0 ), ('C,C','C', 3.0);
            insert into {matrix_quartiles} values ('{matrix_id}', 'A', 1, 2, 3),('{matrix_id}', 'B', 1, 2, 3);

        """
        )
        results = stats_conn.execute(
            text(
                CALCULATE_KIQRS.format(
                    input_expvals=input_expvals, matrix_quartiles=matrix_quartiles
                )
            ),
            matrix_id=matrix_id,
        ).fetchall()
        assert len(results) > 0
        df = pd.DataFrame(results, columns=results[0].keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'kiqr']


class TestPercentileSql:
    def test_sql_runs_without_error(self, session_id, stats_conn, matrix_expvals):
        test_id = 1
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values ('A,A','A', 1.0), ('B,B1', 'B',2.0 ), ('C,C','C', 3.0);
            insert into {matrix_expvals} values
                ('{matrix_id}', 'A', 1),
                ('{matrix_id}', 'A', 2),
                ('{matrix_id}', 'A', 3),
                ('{matrix_id}', 'A', 4),
                ('{matrix_id}', 'A', 5),
                ('{matrix_id}', 'B', 1),
                ('{matrix_id}', 'B', 2),
                ('{matrix_id}', 'B', 3),
                ('{matrix_id}', 'C', 3),
                ('{matrix_id}', 'C', 2),
                ('{matrix_id}', 'C', 1);

        """
        )
        results = stats_conn.execute(
            text(
                CALCULATE_PERCENTILES.format(
                    input_expvals=input_expvals, matrix_expvals=matrix_expvals
                )
            ),
            matrix_id=matrix_id,
        ).fetchall()
        assert len(results) > 0
        df = pd.DataFrame(results, columns=results[0].keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'percentile']


class TestGetPercentileAndKiqr:
    def test_sql_runs_without_error(self, session_id, stats_conn, matrix_quartiles, matrix_expvals):
        test_id = 1
        matrix_id = f'test{test_id}_matrix'
        input_expvals = f'test{test_id}_inputs_{session_id}'
        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                input_gene_id text,
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A','A,A','A', 1.0),
                ('B1','B,B1', 'B',2.0 ),
                ('C','C,C','C', 3.0);
            insert into {matrix_quartiles} values
                ('{matrix_id}', 'A', 1, 2, 3),
                ('{matrix_id}', 'B', 1, 2, 3);
            insert into {matrix_expvals} values
                ('{matrix_id}', 'A', 1),
                ('{matrix_id}', 'A', 2),
                ('{matrix_id}', 'A', 3),
                ('{matrix_id}', 'A', 4),
                ('{matrix_id}', 'A', 5),
                ('{matrix_id}', 'B', 1),
                ('{matrix_id}', 'B', 2),
                ('{matrix_id}', 'B', 3),
                ('{matrix_id}', 'C', 3),
                ('{matrix_id}', 'C', 2),
                ('{matrix_id}', 'C', 1);
        """
        )
        results = get_percentile_and_kiqr(
            conn=stats_conn,
            session_id=session_id,
            matrix_id=matrix_id,
            input_vals=input_expvals,
            matrix_expvals=matrix_expvals,
            matrix_quartiles=matrix_quartiles,
        )
        assert not results.empty
        assert [col for col in results.columns] == [
            'input_gene_id',
            'mapped_gene_id',
            'unique_mapped_gene_id_pair',
            'expression_value',
            'kiqr',
            'percentile',
        ]
