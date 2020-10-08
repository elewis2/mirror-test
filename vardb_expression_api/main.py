"""Provides main app entrypoint."""
import os

from argparse_env import Action
from flask import Flask
from vardb_schema.tools.parsers import get_parser

from vardb_expression_api import config
from vardb_expression_api.routes import expression, token

app = Flask(__name__)
app.register_blueprint(token.blueprint)
app.register_blueprint(expression.blueprint)


if os.environ.get('VARDBMICRO_ENV', False) == 'DEV':
    app.keycloak_config = config.DEV_KEYCLOAK
else:
    app.keycloak_config = config.PROD_KEYCLOAK

with open(app.keycloak_config['keyfile'], 'r') as keycloak_keyfile:
    app.keycloak_key = keycloak_keyfile.read()


if __name__ == '__main__':
    flask_arg_parser = get_parser('parser for flask args')
    flask_arg_parser.add_argument('--flask-port', help='The port for flask', default='5001')
    flask_arg_parser.add_argument(
        '--hostname', help='The host for flask', env=True, required=True, action=Action
    )
    flask_arg_parser.add_argument(
        '--flask-env', help='The set of env vars to run flask', default='production'
    )
    flask_args, unknown = flask_arg_parser.parse_known_args()

    app.config.from_mapping(
        SECRET_KEY='dev', FLASK_ENV=flask_args.flask_env, FLASK_APP='vardb_expression_api'
    )

    app.run(host=flask_args.hostname, port=flask_args.flask_port)
