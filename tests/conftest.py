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


@pytest.fixture()
def test_app():
    """
    Provides a client with a connection to keycloak_dev and a db that could be empty.
    To be used when running tests that will set up their own dummy data.
    """
    vdbe_api.app.config['TESTING'] = True
    vdbe_api.app.config['ENV'] = 'test'
    global_config_path = vdbe_api.global_config_path
    current_config_path = os.path.join(global_config_path, 'test.ini')
    current_config = configparser.ConfigParser()
    current_config.read(current_config_path)
    vdbe_api.app.config.keycloak = current_config['keycloak']
    vdbe_api.app.config.db = current_config['db']
    with open(vdbe_api.app.config.keycloak['keyfile'], 'r') as keycloak_keyfile:
        vdbe_api.app.config.keycloak['key'] = keycloak_keyfile.read()
    yield vdbe_api.app


@pytest.fixture()
def client():
    """Provides access to the app for tests that expect pre-prepared db data."""
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        data = {'username': os.environ['API_USER'], 'password': os.environ['API_PASS']}
        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.OK
        client.environ_base['HTTP_AUTHORIZATION'] = result.json['token']
        yield client


@pytest.fixture(scope='session')
def session_client():
    """Provides access to the app for tests that expect pre-prepared db data."""
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        data = {'username': os.environ['API_USER'], 'password': os.environ['API_PASS']}
        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.OK
        client.environ_base['HTTP_AUTHORIZATION'] = result.json['token']
        yield client
