"""Provides an interface with vardb."""
import os
import json


from argparse_env import Action
from flask import Flask, jsonify, abort, g
from sqlalchemy import create_engine
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tools.parsers import get_parser, add_args


from vardb_expression_api import expression_endpoints
from vardb_expression_api import db

app = Flask(__name__)
app.register_blueprint(expression_endpoints.bp)
app.add_url_rule('/', 'matrices', expression_endpoints.get_matrices)


if __name__ == '__main__':
    flask_arg_parser = get_parser('parser for flask args')
    flask_arg_parser.add_argument('--flask-port', help='The port for flask', default='5001')
    flask_arg_parser.add_argument(
        '--hostname', help='The host for flask', env=True, required=True, action=Action
    )
    flask_arg_parser.add_argument(
        '--flask-env', help='The set of env vars to run flask', default='development'
    )
    flask_args, unknown = flask_arg_parser.parse_known_args()

    app.config.from_mapping(
        SECRET_KEY='dev', FLASK_ENV=flask_args.flask_env, FLASK_APP='vardb_expression_api'
    )
    app.add_url_rule('/', 'matrices', expression_endpoints.get_matrices)
    app.logger.info(f'will run on host: {flask_args.hostname} port: {flask_args.flask_port}')

    app.run(host=flask_args.hostname, port=flask_args.flask_port)
