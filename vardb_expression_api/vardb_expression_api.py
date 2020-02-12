"""
Provides an interface with vardb.

 """

import os
import json
from argparse_env import Action

from flask import Flask, jsonify, abort
from sqlalchemy import create_engine, text
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tools.parsers import get_parser, add_args
from vardb_schema.tools.load_tools import full_name
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrices,
    ExpressionMatrixLibraries,
    ExpressionMatrixGenes,
)
from vardb_schema.tables.metadata import Library

# stores any persistent objects
CONTEXT = {}

app = Flask(__name__)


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
    conn = tr_engine.connect()

    app.logger.info(
        f"""
        connected to database: {conn.engine.url.database},
        host: {conn.engine.url.host},
        port: {conn.engine.url.port}"""
    )
    CONTEXT['conn'] = conn


def get_conn():
    """
    Gets an existing database connection, or creates one.

    Returns:
        conn (sqlalchemy.engine.Connection): the connection to vardb
     """
    if 'conn' not in CONTEXT or not CONTEXT['conn']:
        set_conn()
    else:
        app.logger.info(f"already connected to {CONTEXT['conn'].engine.url.database}")
    return CONTEXT['conn']


def verify_matrix_id(matrix_id, conn):
    """
    Checks that the matrix id is in the database.

    Args:
        matrix_id (str): the id to check for
        conn (sqlalchemy.engine.Connection): the connection to the db

    Returns:
        matrix_id_found (bool): True if the matrix id is found
     """
    stmt = text(
        f"""select :m_id in (
            select matrices.id from {full_name(ExpressionMatrices)} as matrices, (
                select *, row_number() over(partition by id order by entry_date desc)
                from {full_name(ExpressionMatrices)}
            ) as matrices_sorted_by_date
            where matrices.id = matrices_sorted_by_date.id
            and matrices_sorted_by_date.row_number = 1
            and matrices_sorted_by_date.deleted = False
        );"""
    )
    matrix_id_found = conn.execute(stmt, m_id=matrix_id).fetchall()[0][0]
    return matrix_id_found


@app.route('/matrices', methods=['GET'])
def get_matrices():
    """
    Gets the list of matrices currently in the db.

    Returns:
        (json): a jsonified list of matrices currently in the db
     """
    conn = get_conn()
    matrix_names = conn.execute(f'select * from {full_name(ExpressionMatrices)};').fetchall()
    return jsonify_result(matrix_names)


@app.route('/matrices/<string:matrix_id>/libraries', methods=['GET'])
def get_libraries_for_matrix(matrix_id):
    """
    Gets the list of libraries in the matrix with the specified id.

    Args:
        matrix_id(str): the id of the matrix to get the libraries of

    Returns:
        (json): a list of ids and names for the libraries in the matrix

     """
    conn = get_conn()
    matrix_id_found = verify_matrix_id(matrix_id, conn)
    if matrix_id_found:
        stmt = text(
            f"""select distinct {full_name(Library)}.id, {full_name(Library)}.library_name
            from {full_name(ExpressionMatrixLibraries)}, {full_name(Library)}
            where matrix_id = :m_id
            and {full_name(ExpressionMatrixLibraries)}.library_id = {full_name(Library)}.id;"""
        )
        libraries_for_matrix = conn.execute(stmt, m_id=matrix_id).fetchall()
        return jsonify_result(libraries_for_matrix)
    else:
        abort(404, description='matrix id not found')


@app.route('/matrices/<string:matrix_id>/genes', methods=['GET'])
def get_genes_for_matrix(matrix_id):
    """
    Gets the list of genes in the matrix with the specified id.

    Args:
        matrix_id(str): the id of the matrix to get the list of genes for

    Returns:
        (json): the list of genes in the matrix
    """
    conn = get_conn()
    matrix_id_found = verify_matrix_id(matrix_id, conn)
    if matrix_id_found:
        stmt = text(
            f"select gene_id from {full_name(ExpressionMatrixGenes)} where matrix_id = :m_id;"
        )
        genes_for_matrix = conn.execute(stmt, m_id=matrix_id).fetchall()
        return jsonify_result(genes_for_matrix)
    else:
        abort(404, description='matrix id not found')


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
    app.logger.info(f'will run on host: {flask_args.hostname} port: {flask_args.flask_port}')

    set_conn()
    app.run(host=flask_args.hostname, port=flask_args.flask_port)
