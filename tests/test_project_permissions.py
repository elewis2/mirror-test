import os
from http import HTTPStatus
import configparser
import pytest
import vardb_expression_api.main as vdbe_api
from vardb_expression_api import db
import jwt
from sqlalchemy import text
from vardb_expression_api.routes.expression_data import get_permitted_projects


# TODO: replace these tests with tests on dummy data


@pytest.fixture()
def keycloak_dev_app():
    """
    Provides a client with a connection to keycloak_dev. To be used for testing permissions
    when test users are defined on the keycloak_dev side.
    """
    vdbe_api.application.config['TESTING'] = True
    vdbe_api.application.config['ENV'] = 'development'
    global_config_path = vdbe_api.global_config_path
    current_config_path = os.path.join(global_config_path, 'development.ini')
    current_config = configparser.ConfigParser()
    current_config.read(current_config_path)
    vdbe_api.application.config.keycloak = current_config['keycloak']
    vdbe_api.application.config.db = current_config['db']
    with open(vdbe_api.application.config.keycloak['keyfile'], 'r') as keycloak_keyfile:
        vdbe_api.application.config.keycloak['key'] = keycloak_keyfile.read()
    yield vdbe_api.application


class TestProjectPermissions:
    def test_get_permitted_projects_gets_none(self, keycloak_dev_app):
        with keycloak_dev_app.test_client() as client:
            """Provides access to the app"""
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
                with conn.begin():
                    public_projects = conn.execute(
                        text(
                            f"""
                    select project_id, keycloak_role from metadata.keycloak_role
                    where keycloak_role like 'unrestricted%%';
                """
                        )
                    ).fetchall()
                public_projects = [x[0] for x in public_projects]
                public_projects.sort()
                permitted_projects.sort()
                assert permitted_projects == public_projects

    def test_get_permitted_projects_gets_pog_only(self, keycloak_dev_app):
        with keycloak_dev_app.test_client() as client:
            """Provides access to the app"""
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
                with conn.begin():
                    public_and_pog_projects = conn.execute(
                        text(
                            f"""
                    select project_id, keycloak_role from metadata.keycloak_role
                    where keycloak_role = 'pog_posix' or keycloak_role like 'unrestricted%%';
                """
                        )
                    ).fetchall()

                public_and_pog_projects = [x[0] for x in public_and_pog_projects]
                public_and_pog_projects = [
                    item for item in public_and_pog_projects if item is not None
                ]
                public_and_pog_projects.sort()

                permitted_projects = [item for item in permitted_projects if item is not None]
                permitted_projects.sort()

                assert permitted_projects == public_and_pog_projects
