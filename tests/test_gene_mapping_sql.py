import os
from http import HTTPStatus
import configparser
import pytest
import uuid
import vardb_expression_api.main as vdbe_api
from vardb_expression_api import db
import jwt
from vardb_expression_api.routes.expression_data import get_permitted_projects
from sqlalchemy import text
from vardb_expression_api.db.gene_mapping_sql import CREATE_GENE_MAP
from vardb_schema.tables.gene_models import GeneModel, GeneCrossReference
from vardb_schema.tables.expression_matrix_tables import ExpressionMatrixGenes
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
    return f'genemap_test_{s_id}'


@pytest.fixture()
def matrix_genes(session_id):
    return f'{session_id}_matrix_genes'


@pytest.fixture()
def gene_models(session_id):
    return f'{session_id}_gene_models'


@pytest.fixture()
def gene_xref(session_id):
    return f'{session_id}_gene_xref'


@pytest.fixture()
def genemap_conn(dev_app, matrix_genes, gene_models, gene_xref):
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
                create temp table {matrix_genes}
                (matrix_id text, gene_id text);
            """
            )
            conn.execute(
                f"""
                create temp table {gene_models}
                (id text, external_gene_id text);
            """
            )
            conn.execute(
                f"""
                create temp table {gene_xref}
                (id text, to_gene_id text, from_gene_id text);
            """
            )

            yield conn


class TestGeneMapping:
    def test_sql_runs_without_error(
        self, session_id, genemap_conn, matrix_genes, gene_models, gene_xref
    ):
        test_id = 1
        test_input_tablename = f'test{test_id}_data_{session_id}'
        test_output_tablename = f'test{test_id}_output_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        genemap_conn.execute(
            f"""
            create temp table {test_input_tablename} (gene_id text, expression_value float);
            insert into {test_input_tablename} values ('A', 1.0), ('B', 2.0);
            insert into {matrix_genes} values ('{matrix_id}', 'A');

        """
        )
        genemap_conn.execute(
            text(
                CREATE_GENE_MAP.format(
                    tablename=test_output_tablename,
                    matrix_genes=matrix_genes,
                    gene_model=gene_models,
                    gene_xref=gene_xref,
                    raw_input_table=test_input_tablename,
                ),
            ),
            matrix_id=matrix_id,
        )

        output = genemap_conn.execute(f'select * from {test_output_tablename};').fetchall()
        assert output[0].keys() == [
            'input_gene_id',
            'mapped_gene_id',
            'unique_mapped_gene_id_pair',
            'expression_value',
        ]
        matches = {item['input_gene_id']: item['mapped_gene_id'] for item in output}
        assert matches['A'] == 'A'
        assert matches['B'] == 'no mapped gene id found'

    def test_finds_a_match_in_cross_reference(
        self, session_id, genemap_conn, matrix_genes, gene_models, gene_xref
    ):
        test_id = 2
        test_input_tablename = f'test{test_id}_data_{session_id}'
        test_output_tablename = f'test{test_id}_output_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        genemap_conn.execute(
            f"""
            create temp table {test_input_tablename} (gene_id text, expression_value float);
            insert into {test_input_tablename} values ('A', 1.0), ('B', 2.0), ('C', 3.0);
            insert into {matrix_genes} values ('{matrix_id}', 'A'), ('{matrix_id}', 'X');
            insert into {gene_xref} values ('C,X', 'C', 'X');
        """
        )
        genemap_conn.execute(
            text(
                CREATE_GENE_MAP.format(
                    tablename=test_output_tablename,
                    matrix_genes=matrix_genes,
                    gene_model=gene_models,
                    gene_xref=gene_xref,
                    raw_input_table=test_input_tablename,
                ),
            ),
            matrix_id=matrix_id,
        )

        output = genemap_conn.execute(f'select * from {test_output_tablename};').fetchall()
        matches = {item['input_gene_id']: item['mapped_gene_id'] for item in output}
        assert matches['A'] == 'A'
        assert matches['B'] == 'no mapped gene id found'
        assert matches['C'] == 'X'

    def test_finds_a_match_with_the_same_external_gene_id(
        self, session_id, genemap_conn, matrix_genes, gene_models, gene_xref
    ):
        test_id = 3
        test_input_tablename = f'test{test_id}_data_{session_id}'
        test_output_tablename = f'test{test_id}_output_{session_id}'
        matrix_id = f'test{test_id}_matrix'
        genemap_conn.execute(
            f"""
            create temp table {test_input_tablename} (gene_id text, expression_value float);
            insert into {test_input_tablename} values ('A', 1.0), ('B', 2.0), ('C.2', 2.0);;
            insert into {matrix_genes} values ('{matrix_id}', 'A'), ('{matrix_id}', 'C.1');
            insert into {gene_models} values ('C.1', 'C'), ('C.2', 'C');

        """
        )
        genemap_conn.execute(
            text(
                CREATE_GENE_MAP.format(
                    tablename=test_output_tablename,
                    matrix_genes=matrix_genes,
                    gene_model=gene_models,
                    gene_xref=gene_xref,
                    raw_input_table=test_input_tablename,
                ),
            ),
            matrix_id=matrix_id,
        )

        output = genemap_conn.execute(f'select * from {test_output_tablename};').fetchall()
        matches = {item['input_gene_id']: item['mapped_gene_id'] for item in output}
        assert matches['A'] == 'A'
        assert matches['B'] == 'no mapped gene id found'
        assert matches['C.2'] == 'C.1'

    def test_finds_a_match_by_matching_an_external_gene_id(
        self, session_id, genemap_conn, matrix_genes, gene_models, gene_xref
    ):
        test_id = 4
        test_input_tablename = f'test{test_id}_data_{session_id}'
        test_output_tablename = f'test{test_id}_output_{session_id}'
        matrix_id = f'test{test_id}_matrix'
        genemap_conn.execute(
            f"""
            create temp table {test_input_tablename} (gene_id text, expression_value float);
            insert into {test_input_tablename} values ('A', 1.0), ('B', 2.0), ('C', 3.0);
            insert into {matrix_genes} values ('{matrix_id}', 'A'), ('{matrix_id}', 'C.1');
            insert into {gene_xref} values ('C,X', 'C', 'X.1');
            insert into {gene_models} values ('C.1', 'C'), ('X.2', 'X');
        """
        )
        genemap_conn.execute(
            text(
                CREATE_GENE_MAP.format(
                    tablename=test_output_tablename,
                    matrix_genes=matrix_genes,
                    gene_model=gene_models,
                    gene_xref=gene_xref,
                    raw_input_table=test_input_tablename,
                ),
            ),
            matrix_id=matrix_id,
        )

        output = genemap_conn.execute(f'select * from {test_output_tablename};').fetchall()
        matches = {item['input_gene_id']: item['mapped_gene_id'] for item in output}
        assert matches['A'] == 'A'
        assert matches['B'] == 'no mapped gene id found'
        assert matches['C'] == 'C.1'
