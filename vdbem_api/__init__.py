import os
import json


from flask import Flask, request, g, abort, jsonify, Response
from sqlalchemy import create_engine
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tools.parsers import get_parser, add_args
from vardb_schema.tools.load_tools import full_name
from vardb_schema.tables.expression_matrix_tables import ExpressionMatrices


def jsonify_result(obj):
    return jsonify({'result': [dict(row) for row in obj]})


def get_conn():
    parser = parsers.get_parser('parser for flask')
    parser = parsers.add_args(parser, hawq=True)
    args, unknown = parser.parse_known_args()

    tr_url = connection_tools.get_url(args, test_refactor=True)
    tr_engine = create_engine(tr_url)
    conn = tr_engine.connect()
    return conn


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(SECRET_KEY='dev')

    if test_config is None:
        app.config.from_pyfile('config.py', silent=True)
    else:
        app.config.from_mapping(test_config)

    try:
        os.makedirs(app.instance_path)
    except OSError:
        pass

    conn = get_conn()

    @app.route('/matrix_ids', methods=['GET'])
    def matrix_ids():
        return get_matrices(conn)

    app.add_url_rule('/', endpoint='matrix_ids')
    return app


def get_matrices(conn):
    matrix_names = conn.execute(f'select id from {full_name(ExpressionMatrices)};').fetchall()
    return jsonify_result(matrix_names)
