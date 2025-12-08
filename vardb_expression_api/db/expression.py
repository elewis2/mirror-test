from typing import Dict

import pandas
import sqlalchemy
from flask import abort
from sqlalchemy import text
from vardb_expression_api import db
from vardb_schema.tables.expression_matrix_tables import ExpressionMatrices
from vardb_schema.tables.gene_expression import RSEMGenes
from vardb_schema.tables.metadata import KeycloakRole
from vardb_schema.tables.gene_models import GeneModel
from vardb_schema.tools.load_tools import full_name
import numpy as np
import math


PUBLIC_ACCESS_ROLES = ['unrestricted', 'unrestricted_with_usage_notice']


def load_df_in_chunks(conn, df, tablename, column_names, chunk_size=200):
    """
    Loads contents of a df into a db. Inserts all values as strings because that is least
    likely to cause errors.

    Args:
        conn: the connection to the db
        df: the dataframe containing the columns to insert
        tablename: the name of the table in the db to insert into; must have column names
            matching the columns in the df that will be inserted
        column_names: the list of columns to insert. each name in column_names must
            match a column name in the df and a column name in the table
        chunk_size: the size of chunk to use

    """
    num_chunks = math.ceil(len(df) / chunk_size)
    chunks = np.array_split(df, num_chunks)

    column_list = ','.join(column_names)

    def row_to_string(row):
        return "(" + ','.join([f"'{row[col]}'" for col in column_names]) + ")"

    for chunk in chunks:
        values = chunk.apply(row_to_string, axis=1)
        with conn.begin():
            conn.execute(
                text(
                    f"""
            insert into {tablename} ({column_list})
            values {','.join(values.to_list())};
        """
                )
            )


def put_gene_ids_and_expression_values_into_db(
    conn: sqlalchemy.engine.Connection, temp_tablename: str, df: pandas.DataFrame, chunk_size=200
) -> None:
    """
    Enters gene-id and expression_value pairs into the db in preparation
    for percentile/kiqr calculations.

    Args:
        conn: the connection to the db
        temp_tablename: the name to use for the gene-id/expression_value table
        df: the df containing the data to input.
            Must contain columns 'gene_id' and 'expression_value'.
        chunk_size: the size of chunk to use.
    """
    with conn.begin():
        conn.execute(
            text(
                f"""
    DROP TABLE IF EXISTS { temp_tablename } CASCADE;

    CREATE temp TABLE { temp_tablename } (gene_id text, expression_value float);

    """
            )
        )
    if df.empty:
        return

    # splits the df into chunks and executes one insert statement per chunk.
    num_chunks = math.ceil(len(df) / chunk_size)
    chunks = np.array_split(df, num_chunks)

    for chunk in chunks:
        values = chunk.apply(lambda row: f"('{row.gene_id}',{row.expression_value})", axis=1)
        with conn.begin():
            conn.execute(
                text(
                    f"""
            insert into {temp_tablename} (gene_id, expression_value)
            values {','.join(values.to_list())};

        """
                )
            )


def put_rsem_analysis_into_own_table(
    conn: sqlalchemy.engine.Connection,
    temp_tablename: str,
    analysis_id: str,
    expression_data_table: str = full_name(RSEMGenes),
) -> None:
    """
    Enters gene-id and tpm pairs into a table in the db in preparation
    for percentile/kiqr calculations.

    Args:
        conn: the connection to the db
        temp_tablename: the name to use for the gene-id/expression_value table
        df: the df containing the data to input
    """
    with conn.begin():
        conn.execute(
            text(
                f"""
    DROP TABLE IF EXISTS { temp_tablename } CASCADE;

    CREATE temp TABLE { temp_tablename } (gene_id text, expression_value float);

    """
            )
        )

    with conn.begin():
        conn.execute(
            text(
                f"""
        insert into {temp_tablename} (gene_id, expression_value)
        select distinct gene_id, tpm
        from {expression_data_table}
        where analysis_id = :analysis_id;
        ;

    """
            ),
            {'analysis_id': analysis_id},
        )


def put_rsem_analysis_subset_into_own_table(
    conn: sqlalchemy.engine.Connection,
    temp_tablename: str,
    analysis_id: str,
    expression_data_table: str = full_name(RSEMGenes),
    gene_models: str = full_name(GeneModel),
    gene_list_table: str = 'gene_info.gene_list',
    gene_list_name: str = 'adult_differentially_expressed_genes',
) -> None:
    """
    Enters gene-id and tpm pairs into a table in the db in preparation
    for percentile/kiqr calculations.

    Args:
        conn: the connection to the db
        temp_tablename: the name to use for the gene-id/expression_value table
        df: the df containing the data to input
    """
    with conn.begin():
        conn.execute(
            text(
                f"""
    DROP TABLE IF EXISTS { temp_tablename } CASCADE;

    CREATE temp TABLE { temp_tablename } (gene_id text, expression_value float);

    """
            )
        )

    with conn.begin():
        conn.execute(
            text(
                f"""
        insert into {temp_tablename} (gene_id, expression_value)
        select distinct gigl.list_gene_id, tpm
        from {expression_data_table} exp
        join {gene_models} gigm on (gigm.id = exp.gene_id)
        join {gene_list_table} gigl on (gigm.external_gene_id = gigl.list_gene_id)
        where analysis_id = :analysis_id
        and list_name = :list_name;
        ;
    """
            ),
            {'list_name': gene_list_name, 'analysis_id': analysis_id},
        )


def verify_matrix_id(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    matrix_lookup: str = full_name(ExpressionMatrices),
) -> bool:
    """
    Checks that the matrix id is in the database. Checks that the most recent version
    of the matrix does not have the 'deleted' flag.

    Args:
        matrix_id: the id to check for
        conn: the connection to the db
        matrix_lookup: the full name of the table to query

    Returns:
        matrix_id_found: True if the matrix id is found
    """
    stmt = f"""SELECT
            :m_id IN (
                SELECT
                    matrices.id
                FROM
                    {matrix_lookup} AS matrices,
                    (
                        SELECT
                            *,
                            row_number() over(
                                PARTITION by id
                                ORDER BY
                                    entry_date DESC
                            )
                        FROM
                            {matrix_lookup}
                    ) AS matrices_sorted_by_date
                WHERE
                    matrices.id = matrices_sorted_by_date.id
                    AND matrices_sorted_by_date.row_number = 1
                    AND matrices_sorted_by_date.deleted = False
            );
        """
    with conn.begin():
        matrix_id_found = conn.execute(text(stmt), {'m_id': matrix_id}).fetchall()[0][0]
    return matrix_id_found


def check_matrix_access(
    conn,
    token,
    matrix_id,
    matrix_lookup=full_name(ExpressionMatrices),
    keycloak_roles=full_name(KeycloakRole),
) -> None:
    """
    Checks that the user is permitted to access the data for this matrix. Aborts with
    error code 403 if the user is not permitted to access the data and 404 if the
    matrix is not found.

    Args:
        token: the auth token provided by keycloak
        matrix_id: the id of the matrix to check
        conn: the connection to the db
        matrix_lookup: the full name of the matrix table to query
        keycloak_roles: the full name of the keycloak role table to query

    """
    realm_access_roles = token['realm_access']['roles']
    if 'vardb' in realm_access_roles:
        return
    permitted_projects = get_permitted_projects(conn, token, keycloak_roles)
    with conn.begin():
        matrix_project_ids = conn.execute(
            text(
                f"""
        select unnest(project_ids) as project_id
        from {matrix_lookup}
        where id = :matrix_id;
    """
            ),
            {'matrix_id': matrix_id},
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


def get_permitted_projects(conn, token, keycloak_roles=full_name(KeycloakRole)):
    """
    Gets the user's roles from the token and compares them with the {keycloak_role: project_id}
    mapping in the db.

    Args:
        token: the auth token provided by keycloak
        conn: the connection to the db
        keycloak_roles: the full name of the keycloak role table to query

    Returns:
        a list of project_ids for projects the user may access data from.
    """
    user_roles = token['realm_access']['roles']
    user_roles.extend(PUBLIC_ACCESS_ROLES)
    with conn.begin():
        all_roles = conn.execute(
            text(
                f"""
    SELECT
        keycloak_role,
        array_agg(project_id) AS project_ids
    FROM
        {keycloak_roles}
    GROUP BY
        keycloak_role;

    """
            )
        ).fetchall()
    roles_dict = {
        item._mapping['keycloak_role']: item._mapping['project_ids']
        for item in all_roles
        if item._mapping['keycloak_role'] in user_roles
    }
    permitted_projects = []
    _ = [permitted_projects.extend(item) for item in roles_dict.values()]
    permitted_projects = [] # test setting this as empty to check if pr notices
    return permitted_projects


def get_all_projects(conn):
    """
    Gets all projects in the db.

    Returns a list of project_ids for all projects.
    """
    with conn.begin():
        all_roles = conn.execute(
            text(
                """
    SELECT
        keycloak_role,
        array_agg(project_id) AS project_ids
    FROM
        metadata.keycloak_role
    GROUP BY
        keycloak_role;

    """
            )
        ).fetchall()
    roles_dict = {item[0]: item[1] for item in all_roles}
    all_projects = []
    _ = [all_projects.extend(item) for item in roles_dict.values()]
    testarr = ['hello']
    return all_projects + testarr


def get_project_ids_for_alternate_project_references(conn, token):
    """
    Gets a dict of alternate project references to main project ids in the db.

    """
    with conn.begin():
        all_alts = conn.execute(
            text(
                """
    SELECT DISTINCT
        altname,
        project_id
    FROM
        metadata.alternate_project_name;

    """
            )
        ).fetchall()
    alts_dict = {item[0]: item[1] for item in all_alts}
    return alts_dict


def get_usage_notices(
    conn,
    matrix_id,
    matrix_lookup=full_name(ExpressionMatrices),
    keycloak_roles=full_name(KeycloakRole),
):
    """
    Gets a list of usage notices associated with projects that have data in the matrix with
    the matrix id provided.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check for usage notices for
        matrix_lookup: the full name of the table to get the project/matrix info from
        keycloak_roles: the full name of the keycloak role table to query

    Returns:
        a list of strings
    """
    with conn.begin():
        usage_notices = conn.execute(
            text(
                f"""
        select distinct usage_notice
        from (
            select unnest(project_ids) as project_id
            from {matrix_lookup}
            where id = :matrix_id
        ) em
        join {keycloak_roles}
        using (project_id)
        where usage_notice is not null;
    """
            ),
            {'matrix_id': matrix_id},
        ).fetchall()
    usage_notices = [item[0] for item in usage_notices]
    return usage_notices
