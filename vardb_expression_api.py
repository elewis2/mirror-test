import os
import json
from argparse_env import Action

from flask import Flask, request, g, abort, jsonify, Response
from sqlalchemy import create_engine
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tools.parsers import get_parser, add_args
from vardb_schema.tools.load_tools import full_name
from vardb_schema.tables.expression_matrix_tables import ExpressionMatrices


app = Flask(__name__)


def jsonify_result(result_list):
    return jsonify({'result': [dict(row) for row in result_list]})


def get_conn():
    conn = getattr(g, 'connection', None)

    if conn is None:

        parser = get_parser('parser for vardb')
        parser = add_args(parser, hawq=True)
        args, unknown = parser.parse_known_args()

        tr_url = get_url(args, test_refactor=True)
        tr_engine = create_engine(tr_url)
        conn = tr_engine.connect()

        app.logger.info(
            f"""db connection: host: {conn.engine.url.host},
            port: {conn.engine.url.port},
            database: {conn.engine.url.database}"""
        )

        g.connection = conn

    return conn


@app.route('/matrices', methods=['GET'])
def get_matrices():
    conn = get_conn()
    matrix_names = conn.execute(f'select * from {full_name(ExpressionMatrices)};').fetchall()
    return jsonify_result(matrix_names)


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
    app.add_url_rule('/', 'matrices', get_matrices)
    app.run(host=flask_args.hostname, port=flask_args.flask_port)
