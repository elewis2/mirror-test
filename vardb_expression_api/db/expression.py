from typing import Dict

import pandas
import sqlalchemy
from flask import abort
from sqlalchemy import text
from vardb_expression_api import db
from vardb_schema.tables.expression_matrix_tables import ExpressionMatrices
from vardb_schema.tools.load_tools import full_name
import numpy as np
import math


PUBLIC_ACCESS_ROLES = ['unrestricted', 'unrestricted_with_usage_notice']


def put_gene_ids_and_expression_values_into_db(
    conn: sqlalchemy.engine.Connection, temp_tablename: str, df: pandas.DataFrame
) -> None:
    """
    Enters gene-id and expression_value pairs into the db in preparation
    for percentile/kiqr calculations.

    Args:
        conn: the connection to the db
        temp_tablename: the name to use for the gene-id/expression_value table
        df: the df containing the data to input
    """
    conn.execute(
        f"""
    DROP TABLE IF EXISTS { temp_tablename } CASCADE;

    CREATE temp TABLE { temp_tablename } (gene_id text, expression_value float);

    """
    )

    # splits the df into chunks and executes one insert statement per chunk.
    num_chunks = math.ceil(len(df) / 200)
    chunks = np.array_split(df, num_chunks)

    for chunk in chunks:
        values = chunk.apply(lambda row: f"('{row.gene_id}',{row.expression_value})", axis=1)
        conn.execute(
            f"""
            insert into {temp_tablename} (gene_id, expression_value)
            values {','.join(values.to_list())};

        """
        )


def put_rsem_analysis_into_own_table(
    conn: sqlalchemy.engine.Connection, temp_tablename: str, analysis_id: str
) -> None:
    """
    Enters gene-id and tpm pairs into a table in the db in preparation
    for percentile/kiqr calculations.

    Args:
        conn: the connection to the db
        temp_tablename: the name to use for the gene-id/expression_value table
        df: the df containing the data to input
    """
    conn.execute(
        f"""
    DROP TABLE IF EXISTS { temp_tablename } CASCADE;

    CREATE temp TABLE { temp_tablename } (gene_id text, expression_value float);

    """
    )

    conn.execute(
        text(
            f"""
        insert into {temp_tablename} (gene_id, expression_value)
        select distinct gene_id, tpm
        from data.rsem_genes
        where analysis_id = :analysis_id;
        ;

    """
        ),
        analysis_id=analysis_id,
    )


def verify_matrix_id(conn: sqlalchemy.engine.Connection, matrix_id: str) -> bool:
    """
    Checks that the matrix id is in the database. Checks that the most recent version
    of the matrix does not have the 'deleted' flag.

    Args:
        matrix_id: the id to check for
        conn: the connection to the db

    Returns:
        matrix_id_found: True if the matrix id is found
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


def check_matrix_access(token: Dict, matrix_id: str) -> None:

    realm_access_roles = token['realm_access']['roles']
    if 'vardb' in realm_access_roles:
        return
    conn = db.get_conn()
    permitted_projects = get_permitted_projects(conn, token)
    matrix_project_ids = conn.execute(
        text(
            f"""
        select unnest(project_ids) as project_id
        from expression_matrices.expression_matrices
        where id = :matrix_id;
    """
        ),
        matrix_id=matrix_id,
    ).fetchall()
    if not matrix_project_ids:
        abort(404, description="no data found for this matrix id")
    matrix_project_ids = [item[0] for item in matrix_project_ids]
    for project_id in matrix_project_ids:
        if project_id not in permitted_projects:
            abort(
                403,
                description=f"""You don't have authorization to view data for this project.
    If you think you should be able to view this data,
    check that your keycloak roles are up to date.
    Projects included in this matrix are:
    {matrix_project_ids}""",
            )


def get_permitted_projects(conn, token):
    """
    Gets the user's roles from the token and compares them with the {keycloak_role: project_id}
    mapping in the db.

    Returns a list of project_ids for projects the user may access data from.
    """
    user_roles = token['realm_access']['roles']
    user_roles.extend(PUBLIC_ACCESS_ROLES)
    all_roles = conn.execute(
        """
    SELECT
        keycloak_role,
        array_agg(project_id) AS project_ids
    FROM
        metadata.keycloak_role
    GROUP BY
        keycloak_role;

    """
    ).fetchall()
    roles_dict = {
        item['keycloak_role']: item['project_ids']
        for item in all_roles
        if item['keycloak_role'] in user_roles
    }
    permitted_projects = []
    _ = [permitted_projects.extend(item) for item in roles_dict.values()]
    return permitted_projects


def get_usage_notices(conn, matrix_id):

    usage_notices = conn.execute(
        text(
            """
        select distinct usage_notice
        from (
            select unnest(project_ids) as project_id
            from expression_matrices.expression_matrices
            where id = :matrix_id
        ) em
        join metadata.keycloak_role
        using (project_id)
        where usage_notice is not null;
    """
        ),
        matrix_id=matrix_id,
    ).fetchall()
    usage_notices = [item[0] for item in usage_notices]
    return usage_notices
