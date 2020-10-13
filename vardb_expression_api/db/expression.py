from flask import abort
from sqlalchemy import text
from vardb_schema.tables.expression_matrix_tables import ExpressionMatrices
from vardb_schema.tools.load_tools import full_name

from vardb_expression_api import db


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


def check_matrix_access(token, matrix_id):
    realm_access_roles = token['realm_access']['roles']
    if 'vardb' in realm_access_roles:
        return
    conn = db.get_conn()
    matrix_project_ids = conn.execute(
        text(
            """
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
        abort(404, description="no data found for this matrix id")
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
