"""Provides main app entrypoint."""
from argparse_env import Action
from flask import Flask
import os
from vardb_schema.tools.parsers import get_parser

from vardb_expression_api import auth, expression_endpoints, config

app = Flask(__name__)
app.register_blueprint(auth.blueprint)
app.register_blueprint(expression_endpoints.blueprint)
app.add_url_rule('/', 'matrices', expression_endpoints.get_matrices)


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
    app.add_url_rule('/', 'matrices', expression_endpoints.get_matrices)
    # app.logger.info(f'will run on host: {flask_args.hostname} port: {flask_args.flask_port}')

    app.run(host=flask_args.hostname, port=flask_args.flask_port)
