from pathlib import Path
import os
import json

from flask import Blueprint, abort, request
import pandas as pd
from sqlalchemy import text
from jsonschema import validate
from jsonschema.exceptions import ValidationError
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrices,
    ExpressionMatrixLibraries,
    ExpressionMatrixGenes,
)
from vardb_schema.tables.metadata import Library
from vardb_schema.tools.load_tools import full_name
from vardb_expression_api import vardb_expression_api as vdb_api


from get_kiqrs_and_percentiles import do_calculations


bp = Blueprint('expression_endpoints', __name__, url_prefix='/expression')


GENE_ID_AND_RPKM_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {"gene_id": {"type": "string"}, "rpkm": {"type": "number"}},
        "required_properties": ['gene_id', 'rpkm'],
        "minProperties": 2,
    },
    "minItems": 1,
}


def validate_json(json_input):
    try:
        validate(json_input, schema=GENE_ID_AND_RPKM_SCHEMA)
        return True
    except ValidationError as e:
        abort(404, f'json validation failed with error {e}')


def put_gene_ids_and_rpkms_into_db(conn, temp_tablename, df):
    conn.execute(f'create temp table {temp_tablename} (gene_id text, rpkm float);')

    def insert_row(row):
        stmt = text(f'insert into {temp_tablename} (gene_id, rpkm) values (:gene_id, :rpkm);')
        conn.execute(stmt, gene_id=row.gene_id, rpkm=row.rpkm)

    df.apply(insert_row, axis=1)


def verify_matrix_id(conn, matrix_id):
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


@bp.route('/percentile_and_kiqr/<string:matrix_id>', methods=['POST'])
def percentile_and_kiqr(matrix_id):
    json_input = request.get_json()
    validate_json(json.loads(json_input))
    df = pd.read_json(json_input)
    with vdb_api.Conn() as conn:
        raw_input_tablename = f'raw_input_{matrix_id}'
        verify_matrix_id(conn, matrix_id)
        put_gene_ids_and_rpkms_into_db(conn, raw_input_tablename, df)
        output = do_calculations(
            conn=conn, session_id='1', matrix_id=matrix_id, raw_input_table=raw_input_tablename
        )
        return vdb_api.jsonify_result(output)


@bp.route('/matrices', methods=['GET'])
def get_matrices():
    """
    Gets the list of matrices currently in the db.

    Returns:
        (json): a jsonified list of matrices currently in the db
     """
    conn = vdb_api.get_conn()
    matrix_names = conn.execute(f'select * from {full_name(ExpressionMatrices)};').fetchall()
    return vdb_api.jsonify_result(matrix_names)


@bp.route('/<string:matrix_id>/libraries', methods=['GET'])
def get_libraries_for_matrix(matrix_id):
    """
    Gets the list of libraries in the matrix with the specified id.

    Args:
        matrix_id(str): the id of the matrix to get the libraries of

    Returns:
        (json): a list of ids and names for the libraries in the matrix

     """
    conn = vdb_api.get_conn()

    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"""select distinct {full_name(Library)}.id, {full_name(Library)}.library_name
            from {full_name(ExpressionMatrixLibraries)}, {full_name(Library)}
            where matrix_id = :m_id
            and {full_name(ExpressionMatrixLibraries)}.library_id = {full_name(Library)}.id;"""
        )
        libraries_for_matrix = conn.execute(stmt, m_id=matrix_id).fetchall()
        return vdb_api.jsonify_result(libraries_for_matrix)
    else:
        abort(404, description='matrix id not found')


@bp.route('/<string:matrix_id>/genes', methods=['GET'])
def get_genes_for_matrix(matrix_id):
    """
    Gets the list of genes in the matrix with the specified id.

    Args:
        matrix_id(str): the id of the matrix to get the list of genes for

    Returns:
        (json): the list of genes in the matrix
    """
    conn = vdb_api.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"select gene_id from {full_name(ExpressionMatrixGenes)} where matrix_id = :m_id;"
        )
        genes_for_matrix = conn.execute(stmt, m_id=matrix_id).fetchall()
        return vdb_api.jsonify_result(genes_for_matrix)
    else:
        abort(404, description='matrix id not found')
