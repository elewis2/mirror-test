"""
Provides the expression endpoints.
 """

import json
import uuid

import pandas as pd
from flask import Blueprint, abort, request
from jsonschema import validate
from jsonschema.exceptions import ValidationError
from sqlalchemy import text
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrices,
    ExpressionMatrixGenes,
    ExpressionMatrixLibraries,
)
from vardb_schema.tables.metadata import Library
from vardb_schema.tools.load_tools import full_name

from vardb_expression_api import db
from vardb_expression_api.auth import validate_token
from vardb_expression_api.percentile_and_kiqr_logic import (
    get_percentile_and_kiqr,
    map_input_genes_to_matrix_gene_versions,
    map_input_genes_to_matrix_genes,
)

blueprint = Blueprint('expression_endpoints', __name__, url_prefix='/matrices')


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
    """
    Validate the form of the input list of gene-id and rpkm pairs.

    Args:
        json_input: the object to validate.
    """
    try:
        validate(json_input, schema=GENE_ID_AND_RPKM_SCHEMA)
        return True
    except ValidationError as e:
        abort(404, f"""json validation failed with error {e}.""")


def get_session_id():
    return ''.join(str(uuid.uuid4()).split('-'))


def put_gene_ids_and_rpkms_into_db(conn, temp_tablename, df):
    """
    Enters gene-id and rpkm pairs into the db in preparation for percentile/kiqr calculations.

    Args:
        conn: the connection to the db
        temp_tablename: the name to use for the gene-id/rpkm table
        df: the df containing the data to input
    """
    conn.execute(
        f"""
    DROP TABLE IF EXISTS { temp_tablename } CASCADE;

    CREATE temp TABLE { temp_tablename } (gene_id text, rpkm float);

    """
    )

    df.apply(
        lambda row: conn.execute(
            text(
                f"""INSERT INTO
                { temp_tablename } (gene_id, rpkm)
            VALUES
                (:gene_id, :rpkm);"""
            ),
            gene_id=row.gene_id,
            rpkm=row.rpkm,
        ),
        axis=1,
    )


def verify_matrix_id(conn, matrix_id):
    """
    Checks that the matrix id is in the database. Checks that the most recent version
    of the matrix does not have the 'deleted' flag.

    Args:
        matrix_id (str): the id to check for
        conn (sqlalchemy.engine.Connection): the connection to the db

    Returns:
        matrix_id_found (bool): True if the matrix id is found
    """
    stmt = text(
        f"""SELECT
            :m_id IN (
                SELECT
                    matrices.id
                FROM
                    { full_name(ExpressionMatrices) } AS matrices,
                    (
                        SELECT
                            *,
                            row_number() over(
                                PARTITION by id
                                ORDER BY
                                    entry_date DESC
                            )
                        FROM
                            { full_name(ExpressionMatrices) }
                    ) AS matrices_sorted_by_date
                WHERE
                    matrices.id = matrices_sorted_by_date.id
                    AND matrices_sorted_by_date.row_number = 1
                    AND matrices_sorted_by_date.deleted = False
            );
        """
    )
    matrix_id_found = conn.execute(stmt, m_id=matrix_id).fetchall()[0][0]
    return matrix_id_found


@blueprint.route('', methods=['GET'])
def get_matrices():
    """
    Gets the list of matrices currently in the db.

    Returns:
        (json): a jsonified list of matrices currently in the db
    """
    conn = db.get_conn()
    matrix_names = conn.execute(f'select * from {full_name(ExpressionMatrices)};').fetchall()
    return db.jsonify_result(matrix_names)


def check_matrix_access(token, matrix_id):
    realm_access_roles = token['realm_access']['roles']
    if 'vardb' in realm_access_roles:
        return
    conn = db.get_conn()
    matrix_project_ids = conn.execute(
        text(
            f"""
        SELECT
            DISTINCT project_id
        FROM
            expression_matrices.expression_matrix_libraries
            JOIN metadata.library ON (
                expression_matrices.expression_matrix_libraries.library_id = metadata.library.id)
        WHERE
            matrix_id = :matrix_id
            """
        ),
        matrix_id=matrix_id,
    ).fetchall()
    if not matrix_project_ids:
        abort(404, description=f"no data found for this matrix id")
    matrix_project_ids = [item[0] for item in matrix_project_ids]
    if 'gtex_dart' in realm_access_roles and matrix_project_ids == ['gtex']:
        return
    if 'tcga_dart' in realm_access_roles and matrix_project_ids == ['tcga']:
        return
    if 'pog_posix' in realm_access_roles and matrix_project_ids == ['pog']:
        return
    abort(
        403,
        description=f"""You don't have authorization to view data for this project.
        If you think you should be able to view this data, check that your keycloak roles are up to date.
        Projects included are {matrix_project_ids}""",
    )


@blueprint.route('/<string:matrix_id>/libraries', methods=['GET'])
def get_libraries_for_matrix(matrix_id):
    """
    Gets the list of libraries in the matrix with the specified id.

    Args:
        matrix_id(str): the id of the matrix to get the libraries of

    Returns:
        (json): a list of ids and names for the libraries in the matrix

    """
    token = validate_token(request)

    conn = db.get_conn()

    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if not matrix_id_found:
        abort(404, description='matrix id not found')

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
def get_genes_for_matrix(matrix_id):
    """
    Gets the list of genes in the matrix with the specified id.

    Args:
        matrix_id(str): the id of the matrix to get the list of genes for

    Returns:
        (json): the list of genes in the matrix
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
        abort(404, description='matrix id not found')


@blueprint.route('/<string:matrix_id>/stats', methods=['POST'])
def gene_stats_multiple(matrix_id):
    """
    Gets the percentile and kiqr for each gene and rpkm in an input list of gene ids
    and rpkms, for the given matrix id.

    Args:
        matrix_id: the id of the matrix with respect to which to get the percentile and
        kiqr of the input gene id/rpkm pairs.

    Returns:
        the results of the percentile/kiqr calculation for each input gene-id/rpkm pair.
    """
    token = validate_token(request)
    json_input = request.get_json()
    if not json_input:
        json_input = request.data.decode('utf-8')

    # TODO: not working for some reason. fix as part of VDB-1004
    # validate_json(json.loads(json_input))

    df = pd.read_json(json_input)

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(404, description='matrix id not found')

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
def gene_stats_single(matrix_id, gene_id):
    """
    Gets the percentile and kiqr for a single gene.
    The rpkm should be passed as a plain float (not in json).

    Args:
        matrix_id: the id of the matrix with respect to which to get the percentile and
        kiqr of the input gene id/rpkm pairs.
        gene_id: the id of the gene to get the stats for

    Returns:
        the results of the percentile/kiqr calculation for the input gene-id/rpkm pair.
    """
    token = validate_token(request)

    try:
        rpkm = float(request.data.decode('utf-8'))
    except ValueError as ve:
        abort(400, description=str(ve))

    df = pd.DataFrame([{'gene_id': gene_id, 'rpkm': rpkm}])

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(404, description='matrix id not found')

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
                f"""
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
                f"""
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
