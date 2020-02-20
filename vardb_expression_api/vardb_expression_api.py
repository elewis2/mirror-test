"""Provides an interface with vardb."""
import os
import json


from argparse_env import Action
from flask import Flask, jsonify, abort, g
from sqlalchemy import create_engine
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tools.parsers import get_parser, add_args


from vardb_expression_api import expression_endpoints


app = Flask(__name__)
app.register_blueprint(expression_endpoints.bp)


def jsonify_result(result_list):
    """
    JSON-formats query results.

    Args:
        result_list (list of rows): sql query results

    Returns:
        (json): jsonified sql query results.
     """
    return jsonify({'result': [dict(row) for row in result_list]})


def set_conn():
    """
    Creates a connection to the database and adds it to persistent object storage.
     """
    parser = get_parser('parser for vardb')
    parser = add_args(parser, hawq=True)
    args, unknown = parser.parse_known_args()

    tr_url = get_url(args, test_refactor=True)
    tr_engine = create_engine(tr_url)
    g.conn = tr_engine.connect()

    app.logger.info(
        f"""
        connected to database: {g.conn.engine.url.database},
        host: {g.conn.engine.url.host},
        port: {g.conn.engine.url.port}"""
    )
    return g.conn


def get_conn():
    """
    Gets an existing database connection, or creates one.

    Returns:
        conn (sqlalchemy.engine.Connection): the connection to vardb
     """
    if 'conn' not in g or not g.conn:
        set_conn()
    else:
        app.logger.info(f"already connected to {g.conn.engine.url.database}")
    return g.conn


def close_conn(conn):
    """
    Closes the supplied connection and removes it from the context. This forces the deletion
    of any temp tables.
    """
    conn.close()
    g.conn = None


class Conn:
    """
    Wrapper for connections ensuring that the connection is closed and any exceptions are raised.
    Intended for use when a query creates temp tables.
     """

    def __init__(self):
        self.conn = get_conn()

    def __enter__(self):
        return self.conn

    def __exit__(self, type, value, traceback):
        close_conn(self.conn)
        if type is not None or value is not None or traceback is not None:
            raise Exception(type, value, traceback)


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

    set_conn()
    app.run(host=flask_args.hostname, port=flask_args.flask_port)
