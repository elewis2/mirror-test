import datetime
import os
from http import HTTPStatus
import configparser
import pandas as pd
import pytest
import vardb_expression_api.main as vdbe_api
from vardb_expression_api import db
import tests
import jwt
from vardb_expression_api.routes.expression_data import get_permitted_projects


@pytest.fixture()
def keycloak_dev_app():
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


class TestProjectPermissions:
    def test_get_permitted_projects_gets_none(self, keycloak_dev_app):
        with keycloak_dev_app.test_client() as client:
            """ Provides access to the app """
            data = {
                "username": "vardb2_testuser_vardb_only",
                "password": "test",
            }

            result = client.post('token', json=data)
            assert result.status_code == HTTPStatus.OK

            content = jwt.decode(
                jwt=result.json['token'],
                key=keycloak_dev_app.config.keycloak['key'],
                algorithms=['RS256'],
                audience=keycloak_dev_app.config.keycloak['aud'],
            )

            with db.Conn() as conn:
                permitted_projects = get_permitted_projects(conn=conn, token=content)
                assert not permitted_projects

    def test_get_permitted_projects_gets_pog_only(self, keycloak_dev_app):
        with keycloak_dev_app.test_client() as client:
            """ Provides access to the app """
            data = {
                "username": "vardb2_testuser_pog_only",
                "password": "test",
            }

            result = client.post('token', json=data)
            assert result.status_code == HTTPStatus.OK

            content = jwt.decode(
                jwt=result.json['token'],
                key=keycloak_dev_app.config.keycloak['key'],
                algorithms=['RS256'],
                audience=keycloak_dev_app.config.keycloak['aud'],
            )

            with db.Conn() as conn:
                permitted_projects = get_permitted_projects(conn=conn, token=content)
                assert permitted_projects == ['pog']

    def test_get_permitted_projects_gets_all_gtex(self, keycloak_dev_app):
        with keycloak_dev_app.test_client() as client:
            """ Provides access to the app """
            data = {
                "username": "vardb2_testuser_gtex_only",
                "password": "test",
            }

            result = client.post('token', json=data)
            assert result.status_code == HTTPStatus.OK

            content = jwt.decode(
                jwt=result.json['token'],
                key=keycloak_dev_app.config.keycloak['key'],
                algorithms=['RS256'],
                audience=keycloak_dev_app.config.keycloak['aud'],
            )

            with db.Conn() as conn:
                permitted_projects = get_permitted_projects(conn=conn, token=content)
                permitted_projects.sort()
                assert permitted_projects == ['gtex', 'gtex_v8']
