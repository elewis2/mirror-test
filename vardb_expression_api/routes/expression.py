"""
Provides the expression endpoints.
"""
import uuid
from http import HTTPStatus

import pandas as pd
from flask import request
from flask_smorest import Blueprint, abort

# from jsonschema import validate
from jsonschema.exceptions import ValidationError
from marshmallow import Schema, fields, validate
from sqlalchemy import text
from vardb_expression_api import db
from vardb_expression_api.auth import validate_token
from vardb_expression_api.db.expression import (
    check_matrix_access,
    put_gene_ids_and_rpkms_into_db,
    verify_matrix_id,
)
from vardb_expression_api.db.stats import (
    get_percentile_and_kiqr,
    map_input_genes_to_matrix_gene_versions,
)
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrices,
    ExpressionMatrixGenes,
    ExpressionMatrixLibraries,
)
from vardb_schema.tables.metadata import Library
from vardb_schema.tools.load_tools import full_name


class MatrixSchema(Schema):
    entry_date = fields.Date(example='Fri, 21 Feb 2020 15:40:01 GMT')
    id = fields.String(example='tcga_brca_h2_t_brca_ms_matrices_v9')
    name = fields.String(example='tcga_brca_h2_t_brca_ms_matrices')
    version = fields.Int(example=9)
    deleted = fields.Bool()


class GeneSchema(Schema):
    gene_id = fields.String()


class LibrarySchema(Schema):
    id = fields.UUID()
    library_name = fields.String()


class InputRpkmSchema(Schema):
    rpkm = fields.Float(
        required=True,
        description='The experimental rpkm value for the current gene to compare to the current matrix',
    )


class InputRpkmGeneSchema(InputRpkmSchema):
    gene_id = fields.String(
        required=True, description='The ID of the gene as it appears in the matrix'
    )


class InputRpkmGeneListSchema(Schema):
    data = fields.List(
        fields.Nested(InputRpkmGeneSchema), required=True, validate=validate.Length(min=1)
    )


class StatsSchema(Schema):
    input_gene_id = fields.String(description='The input gene ID')
    mapped_gene_id = fields.String(description='The ID of the gene as it appears in the matrix')
    rpkm = fields.Float(description='The input RPKM')
    percentile = fields.Float(
        description='The percentile of the input RPKM as compared to the values in the matrix'
    )
    kiqr = fields.Float(
        description='The kth interquartile range of the input RPKM as compared to the distribution in the matrix'
    )


class StatsResultsList(Schema):
    result = fields.List(fields.Nested(StatsSchema))


def result_schema(schema, many=True):
    if many:
        return Schema.from_dict(
            {"result": fields.List(fields.Nested(schema))}, name=f'{schema.__name__}ResultList'
        )
    return Schema.from_dict({"result": fields.Nested(schema)}, name=f'{schema.__name__}Result')


blueprint = Blueprint('matrices', __name__, url_prefix='/matrices')


def get_session_id():
    return ''.join(str(uuid.uuid4()).split('-'))


@blueprint.route('', methods=['GET'])
@blueprint.response(result_schema(MatrixSchema, many=True))
def get_matrices():
    """
    Gets the list of matrices currently in the db.
    """
    conn = db.get_conn()
    matrix_names = conn.execute(f'select * from {full_name(ExpressionMatrices)};').fetchall()
    return db.jsonify_result(matrix_names)


@blueprint.route('/<string:matrix_id>/libraries', methods=['GET'])
@blueprint.response(result_schema(LibrarySchema, many=True))
def get_libraries_for_matrix(matrix_id):
    """
    Gets the list of libraries in the matrix with the specified id
    """
    token = validate_token(request)

    conn = db.get_conn()

    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if not matrix_id_found:
        abort(HTTPStatus.NOT_FOUND, description='matrix id not found')

    check_matrix_access(token, matrix_id)

    stmt = text(
        f"""SELECT
        DISTINCT { full_name(Library) }.id,
        { full_name(Library) }.library_name
    FROM
        { full_name(ExpressionMatrixLibraries) },
        { full_name(Library) }
    WHERE
        matrix_id = :m_id
        AND { full_name(ExpressionMatrixLibraries) }.library_id = { full_name(Library) }.id;
    """
    )
    libraries_for_matrix = conn.execute(stmt, m_id=matrix_id).fetchall()
    return db.jsonify_result(libraries_for_matrix)


@blueprint.route('/<string:matrix_id>/genes', methods=['GET'])
@blueprint.response(result_schema(GeneSchema, many=True))
def get_genes_for_matrix(matrix_id):
    """
    Gets the list of genes in the matrix with the specified id
    """
    conn = db.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"select gene_id from {full_name(ExpressionMatrixGenes)} where matrix_id = :m_id;"
        )
        genes_for_matrix = conn.execute(stmt, m_id=matrix_id).fetchall()
        return db.jsonify_result(genes_for_matrix)
    else:
        abort(HTTPStatus.NOT_FOUND, description='matrix id not found')


@blueprint.route('/<string:matrix_id>/stats', methods=['POST'])
@blueprint.arguments(InputRpkmGeneListSchema)
@blueprint.response(StatsResultsList)
def gene_stats_multiple(body, matrix_id):
    """
    Batch calculate the percentile and kIQR for input rpkm values against the current matrix
    """
    token = validate_token(request)
    df = pd.DataFrame(body['data'])

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, description='matrix id not found')

        check_matrix_access(token, matrix_id)
        raw_input_tablename = f'raw_input_{matrix_id}'
        session = get_session_id()
        put_gene_ids_and_rpkms_into_db(conn, raw_input_tablename, df)
        mapped_gene_ids = map_input_genes_to_matrix_gene_versions(
            conn, session, matrix_id, raw_input_tablename
        )
        output = get_percentile_and_kiqr(
            conn, session, matrix_id, raw_input_tablename, mapped_gene_ids
        )
        return db.jsonify_result(output)


@blueprint.route('/<string:matrix_id>/genes/<string:gene_id>/stats', methods=['POST'])
@blueprint.arguments(InputRpkmSchema)
@blueprint.response(StatsResultsList)
def gene_stats_single(body, matrix_id, gene_id):
    """
    Gets the percentile and kiqr of an rpkm value for a single gene compared to the current matrix
    """
    token = validate_token(request)

    try:
        rpkm = float(body['rpkm'])
    except ValueError as ve:
        abort(HTTPStatus.BAD_REQUEST, description=str(ve))

    df = pd.DataFrame([{'gene_id': gene_id, 'rpkm': rpkm}])

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, description='matrix id not found')

        check_matrix_access(token, matrix_id)
        raw_input_tablename = f'raw_input_{matrix_id}'
        session = get_session_id()
        put_gene_ids_and_rpkms_into_db(conn, raw_input_tablename, df)
        mapped_gene_ids = map_input_genes_to_matrix_gene_versions(
            conn, session, matrix_id, raw_input_tablename
        )
        output = get_percentile_and_kiqr(
            conn, session, matrix_id, raw_input_tablename, mapped_gene_ids
        )
        return db.jsonify_result(output)


@blueprint.route('/<string:matrix_id>/gene-mapping/<string:gene_id>', methods=['GET'])
def find_gene_id(matrix_id, gene_id):
    """
    Gets the id of the gene in the matrix corresponding to the input gene id, if any.
    Checks for the gene id in the list of matrix genes where the external_gene_id
    matches the input gene_id (eg 'ENS001' to 'ENS001.6_hg19'), or where the gene_id
    in the list of matrix genes matches the input gene id via the gene_cross_reference table
    (eg 'ENS001' to 'TGCA|13234_hg19').

    Args:
        matrix_id: the id of the matrix to get the gene_id in
        gene_id: the id of the gene to find in the matrix

    Returns:
        the id of the gene as it appears in the matrix definition.
    """
    token = validate_token(request)

    with db.Conn() as conn:
        verify_matrix_id(conn, matrix_id)
        check_matrix_access(token, matrix_id)
        match_in_same_genome_reference = conn.execute(
            text(
                """
        SELECT
            DISTINCT gene_id
        FROM
            expression_matrices.expression_matrix_genes
            JOIN gene_info.gene_model ON (
                gene_info.gene_model.id = expression_matrices.expression_matrix_genes.gene_id
            )
        WHERE
            matrix_id = :matrix_id
            AND gene_info.gene_model.external_gene_id = :gene_id;
        """
            ),
            matrix_id=matrix_id,
            gene_id=gene_id,
        ).fetchall()
        if match_in_same_genome_reference:
            return db.jsonify_result(match_in_same_genome_reference)

        match_in_cross_reference = conn.execute(
            text(
                """
        SELECT
            DISTINCT gene_id
        FROM
            expression_matrices.expression_matrix_genes emg
            JOIN gene_info.gene_cross_reference gcr ON (emg.gene_id = gcr.to_gene_id)
            JOIN gene_info.gene_model gm ON (gcr.from_gene_id = gm.id)
        WHERE
            emg.matrix_id = :matrix_id
            AND gm.external_gene_id = :gene_id;
        """
            ),
            matrix_id=matrix_id,
            gene_id=gene_id,
        ).fetchall()
        if match_in_cross_reference:
            return db.jsonify_result(match_in_cross_reference)
        return db.jsonify_result([])
