"""
Handles sql logic for doing calculations on the db side.

Calculates the iqrs and percentiles for an input list of expression_values compared to a specified matrix.

Does not use log values.

To get the quartiles, uses a formula equivalent to R's quantile type 7.

Uses 'median' strategy to get the percentile. That is:
    num_lower = number of expression values in the matrix that are lower than x
    num_equal = number of expression values equal to x
    num_total = total number of expression values in the matrix
    percentile(x) = ((2*num_lower + num_equal)/(2*num_total))*100

Where an input gene name maps to more than one gene name in the matrix, each unique pair is
    included in the output.

Where more than one input gene name maps to a single gene name in the matrix, each unique pair is
    included in the output.

"""
from typing import Dict, List, Optional

import pandas as pd
import sqlalchemy
from sqlalchemy import text
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrixCoverageValues,
    ExpressionMatrixQuartiles,
)
from vardb_schema.tables.gene_models import GeneCrossReference
from vardb_schema.tools.load_tools import full_name


def calculate_kiqrs(
    conn: sqlalchemy.engine.Connection, filtered_input_values: str, matrix_id: str, kiqrs: str
) -> None:
    """
    Generates sql to calculate iqrs. Adds rows with 'null' for iqr value if
    iqr can't be calculated due to divide-by-zero error.

    Args:
        conn (sqlalchemy.engine.Connection): the connection to the db
        filtered_input_values: the name of the table containing the input expression values for the genes actually found in the matrix
        matrix_id: the id of the matrix, used to restrict search
        kiqrs: the name of the temp table that will be created to store the iqrs
    """
    quartiles = f'{filtered_input_values}_quartiles'

    # get median and calculate iqr from expression_value quartiles table
    conn.execute(
        text(
            f"""
    CREATE temp TABLE { quartiles } AS
    SELECT
        gene_id,
        expression_value_q2 AS median,
        expression_value_q3 - expression_value_q1 AS iqr
    FROM
        { full_name(ExpressionMatrixQuartiles) }
    WHERE
        matrix_id = :matrix_id;

    """
        ),
        matrix_id=matrix_id,
    )

    # calculate the kiqrs
    conn.execute(
        f"""
    CREATE temp TABLE { kiqrs } AS
    SELECT
        { filtered_input_values }.mapped_gene_id,
        { filtered_input_values }.unique_mapped_gene_id_pair,
        (
            (
                { filtered_input_values }.expression_value :: float - { quartiles }.median
            ) / { quartiles }.iqr
        ) AS kiqr
    FROM
        { filtered_input_values },
        { quartiles }
    WHERE
        { filtered_input_values }.mapped_gene_id = { quartiles }.gene_id
        AND { quartiles }.iqr != 0;

    """
    )

    # add null values to the existing temp table for genes where the iqr couldn't be calculated
    conn.execute(
        f"""
    INSERT INTO
        { kiqrs }
    SELECT
        { filtered_input_values }.mapped_gene_id,
        { filtered_input_values }.unique_mapped_gene_id_pair,
        NULL
    FROM
        { filtered_input_values },
        { quartiles }
    WHERE
        { filtered_input_values }.mapped_gene_id = { quartiles }.gene_id
        AND { quartiles }.iqr = 0;

    """
    )


def calculate_percentiles(
    conn: sqlalchemy.engine.Connection,
    filtered_input_values: str,
    matrix_id: str,
    percentiles: str,
    session_id: str,
) -> None:
    """
    Generates sql to calculate percentiles.

    Args:
        filtered_input_values: the name of the table containing the input expression_valuex
        matrix_id: the id of the matrix, used to restrict search of the matrix_coverage_values
        percentiles: the name of the temp table that will be created to store the percentiles
        session_id: the string fragment to use to mark new tables as belonging to this session
    """

    matrix_coverage_values = full_name(ExpressionMatrixCoverageValues)

    # do all the expression_value comparisons, and mark which matrix values are equal to the input expression_value
    # and which are lower
    comparisons = f'vdbem_{session_id}_comparisons'
    conn.execute(
        text(
            f"""
    CREATE temp TABLE { comparisons } AS
    SELECT
        { filtered_input_values }.unique_mapped_gene_id_pair,
        { filtered_input_values }.mapped_gene_id,
        { filtered_input_values }.expression_value :: float = { matrix_coverage_values }.expression_value AS matrix_expression_value_is_equal,
        { filtered_input_values }.expression_value :: float > { matrix_coverage_values }.expression_value AS matrix_expression_value_is_lower
    FROM
        { filtered_input_values },
        { matrix_coverage_values }
    WHERE
        { filtered_input_values }.mapped_gene_id = { matrix_coverage_values }.gene_id
        AND { matrix_coverage_values }.matrix_id = :matrix_id;

    """
        ),
        matrix_id=matrix_id,
    )

    # count the equal values and the lower values
    comparison_counts = f'vdbem_{session_id}_comparison_counts'
    conn.execute(
        f"""CREATE temp TABLE { comparison_counts } AS
    SELECT
        unique_mapped_gene_id_pair,
        count(unique_mapped_gene_id_pair) AS num_records,
        sum(matrix_expression_value_is_equal :: int) AS num_equal,
        sum(matrix_expression_value_is_lower :: int) AS num_lower
    FROM
        { comparisons }
    GROUP BY
        unique_mapped_gene_id_pair;

    """
    )

    # do the percentile calculation, using the above counts
    conn.execute(
        f"""
    CREATE temp TABLE { percentiles } AS
    SELECT
        unique_mapped_gene_id_pair,
        (
            (num_lower :: float * 2 + num_equal :: float) / (num_records :: float * 2)
        ) * 100 AS percentile
    FROM
        { comparison_counts };

    """
    )


def get_percentile_and_kiqr(
    conn: sqlalchemy.engine.Connection,
    session_id: str,
    matrix_id: str,
    raw_input_table,
    mapped_gene_ids: str,
) -> List[Dict]:
    # TODO: remove unused argument raw_input_table
    # create a filtered version of the input (gene, expression_value) list, containing only the
    # expression_values for genes that are actually included in the matrix definition
    filtered_input_values = f'vdbem_{session_id}_filtered_input_values'
    conn.execute(
        f"""
    CREATE temp TABLE { filtered_input_values } AS
    SELECT
        *
    FROM
        { mapped_gene_ids }
    WHERE
        mapped_gene_id != 'no mapped gene id found';

    """
    )

    kiqrs = f'vdbem_{session_id}_kiqrs'
    calculate_kiqrs(
        conn=conn, filtered_input_values=filtered_input_values, matrix_id=matrix_id, kiqrs=kiqrs
    )

    percentiles = f'vdbem_{session_id}_percentiles'
    calculate_percentiles(
        conn=conn,
        filtered_input_values=filtered_input_values,
        matrix_id=matrix_id,
        percentiles=percentiles,
        session_id=session_id,
    )

    output_data = f'vdbem_output_{session_id}'
    conn.execute(
        f"""
    CREATE temp TABLE { output_data } AS
    SELECT
        { mapped_gene_ids }.input_gene_id,
        { mapped_gene_ids }.mapped_gene_id,
        { mapped_gene_ids }.unique_mapped_gene_id_pair,
        { mapped_gene_ids }.expression_value,
        { percentiles }.percentile,
        { kiqrs }.kiqr
    FROM
        { mapped_gene_ids },
        { kiqrs },
        { percentiles }
    WHERE
        { mapped_gene_ids }.unique_mapped_gene_id_pair = { kiqrs }.unique_mapped_gene_id_pair
        AND { mapped_gene_ids }.unique_mapped_gene_id_pair = { percentiles }.unique_mapped_gene_id_pair;
    """
    )

    conn.execute(
        f"""
    INSERT INTO
        { output_data }
    SELECT
        { mapped_gene_ids }.input_gene_id,
        { mapped_gene_ids }.mapped_gene_id
    FROM
        { mapped_gene_ids }
    WHERE
        { mapped_gene_ids }.mapped_gene_id = 'no mapped gene id found';
    """
    )

    conn.execute(
        f"""
    INSERT INTO
        { output_data }
    SELECT
        { mapped_gene_ids }.input_gene_id,
        { mapped_gene_ids }.mapped_gene_id,
        'no coverage data in this matrix' AS unique_mapped_gene_id_pair
    FROM
        { mapped_gene_ids }
    WHERE
        { mapped_gene_ids }.unique_mapped_gene_id_pair NOT IN (
            SELECT
                unique_mapped_gene_id_pair
            FROM
                { filtered_input_values }
        );

    """
    )

    output_list = conn.execute(
        f"""
    SELECT
        input_gene_id,
        mapped_gene_id as matrix_gene_id,
        expression_value as input_expression_value,
        percentile,
        kiqr
    FROM
        { output_data }
    ORDER BY
        { output_data }.unique_mapped_gene_id_pair;
    """
    ).fetchall()

    return output_list


def map_input_genes_to_matrix_gene_versions(
    conn: sqlalchemy.engine.Connection, session_id: str, matrix_id: str, raw_input_table: str
) -> str:
    """
    Do the percentile and kiqr calculations on some gene_id/expression_value input.

    Match either the input gene_id (ENSG003.13_hg19 -> ENSG003.13_hg19)
    or the version of the input gene_id that is actually used in the coverage analysis
    (ENSG003 -> ENGS003.13_hg19). Does not convert ensembl gene names to tcga gene names
    or vice versa.

    The field 'unique_mapped_gene_id_pair' is the combo of the input gene id and the
    corresponding matrix gene id.

    Args:
        conn: the connection to the db
        session_id: a string used to mark any temp storage as belonging to this session
        matrix_id: the id of the matrix of interest
        raw_input_table: the name of the table in the db containing the input gene ids and expression_values.

    Returns:
        the name of the table containing the results of the percentile and kiqr calculations.

    """

    mapped_gene_ids = f"raw_{session_id}_gene_ids"

    # makes a list of every possible gene id mapping for the given matrix,
    # then checks for matches to the input gene ids
    conn.execute(
        text(
            f"""
    CREATE temp TABLE { mapped_gene_ids } AS
        WITH mapped_genes as (
            WITH list_source as (SELECT
                gene_id,
                to_gene_id,
                self.external_gene_id AS self_external_gene_id,
                xref.external_gene_id AS xref_external_gene_id
            FROM
                expression_matrices.expression_matrix_genes emg
                LEFT JOIN gene_info.gene_model self ON (self.id = emg.gene_id)
                LEFT JOIN gene_info.gene_cross_reference gcr ON (gcr.from_gene_id = gene_id)
                LEFT JOIN gene_info.gene_model xref ON (xref.id = to_gene_id)
            WHERE
                matrix_id = :matrix_id)

        SELECT
            gene_id AS matrix_gene_id,
            gene_id AS input_id
        FROM
            list_source
        WHERE
            gene_id is not null
        UNION
        SELECT
            gene_id,
            to_gene_id
        FROM
            list_source
        WHERE gene_id is not null and to_gene_id is not null
        UNION
        SELECT
            gene_id,
            self_external_gene_id
        FROM
            list_source
        WHERE gene_id is not null and self_external_gene_id is not null
        UNION
        SELECT
            gene_id,
            xref_external_gene_id
        FROM
            list_source
        WHERE gene_id is not null and xref_external_gene_id is not null
        UNION
        SELECT
            gigm1.id as gene_id,
            gigm2.id as matrix_gene_id
        FROM
            gene_info.gene_model gigm1
            join gene_info.gene_model gigm2
            ON (
                gigm1.external_gene_id = gigm2.external_gene_id
                and gigm1.external_source_id != gigm2.external_source_id
                )
            )
    SELECT DISTINCT
        { raw_input_table }.gene_id AS input_gene_id,
        mapped_genes.matrix_gene_id AS mapped_gene_id,
        mapped_genes.matrix_gene_id || ',' || mapped_genes.input_id AS unique_mapped_gene_id_pair,
        { raw_input_table }.expression_value
    FROM
        { raw_input_table }
        JOIN mapped_genes ON ({raw_input_table}.gene_id = mapped_genes.input_id);
    """
        ),
        matrix_id=matrix_id,
    )

    conn.execute(
        f"""
    INSERT INTO
        { mapped_gene_ids }
    SELECT
        { raw_input_table }.gene_id AS input_gene_id,
        'no mapped gene id found' AS mapped_gene_id
    FROM
        { raw_input_table }
    WHERE
        { raw_input_table }.gene_id NOT IN (
            SELECT
                input_gene_id
            FROM
                { mapped_gene_ids }
        );
    """
    )

    return mapped_gene_ids


def map_input_genes_to_matrix_genes(
    conn: sqlalchemy.engine.Connection, session_id: str, matrix_id: str, raw_input_table: str
) -> str:
    """
    Do the percentile and kiqr calculations on some gene_id/expression_value input for which the gene model
    is not from the same genome reference as in the target matrix, ie the input is in ensembl and
    the matrix data is in the tcga format, or vice versa.

    The field 'unique_mapped_gene_id_pair' is the string combo of the ids of the from-gene and the to-gene.
    It is assumed that the input gene list contains no duplicates, and the matrix gene list contains
    no duplicates, but that the mapping of the input gene ids to the matrix gene ids might not be
    one-to-one or onto. To avoid making the decision about which mappings are valid, all unique
    pairs are included.

    Args:
        conn: the connection to the db
        session_id: a string used to mark any temp storage as belonging to this session
        matrix_id: the id of the matrix of interest
        raw_input_table: the name of the table in the db containing the input gene ids and expression_values.

    Returns:
        the table name containing the results of the percentile and kiqr calculations.

    """

    mapped_gene_ids = f"{raw_input_table}_mapped_gene_ids"
    conn.execute(
        f"""
    CREATE temp TABLE { mapped_gene_ids } AS
    SELECT
        { raw_input_table }.gene_id AS input_gene_id,
        gene_list.to_gene_id AS mapped_gene_id,
        gene_list.id AS unique_mapped_gene_id_pair,
        { raw_input_table }.expression_value
    FROM
        { raw_input_table },
        (
            SELECT
                DISTINCT id,
                from_gene_id,
                to_gene_id
            FROM
                { full_name(GeneCrossReference) }
        ) AS gene_list
    WHERE
        { raw_input_table }.gene_id = gene_list.from_gene_id;

    """
    )
    conn.execute(
        f"""
    INSERT INTO
        { mapped_gene_ids }
    SELECT
        { raw_input_table }.gene_id AS input_gene_id,
        'no mapped gene id found' AS mapped_gene_id
    FROM
        { raw_input_table }
    WHERE
        { raw_input_table }.gene_id NOT IN (
            SELECT
                input_gene_id
            FROM
                { mapped_gene_ids }
        );

    """
    )
    return mapped_gene_ids


def calculate_percentile_for_single_gene(
    conn: sqlalchemy.engine.Connection, matrix_id: str, gene_id: str, expression_value: float
) -> float:
    """
    Gets the percentile for an expression_value value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        expression_value: the input expression_value

    Returns:
        the percentile for the input expression_value
    """
    expression_value_comparisons = conn.execute(
        text(
            f"""SELECT
                CASE
                    WHEN expression_value = :input_expression_value THEN 'equal'
                    WHEN expression_value > :input_expression_value THEN 'greater'
                    WHEN expression_value < :input_expression_value THEN 'lower'
                    ELSE NULL
                END AS expression_value_comparison
            FROM
                { full_name(ExpressionMatrixCoverageValues) }
            WHERE
                matrix_id = :matrix_id
                AND gene_id = :gene_id
    """
        ),
        matrix_id=matrix_id,
        gene_id=gene_id,
        input_expression_value=expression_value,
    ).fetchall()
    df = pd.DataFrame(expression_value_comparisons, columns=['expression_value_comparisons'])
    total_record_count = df.shape[0]
    comparison_counts = df['expression_value_comparisons'].value_counts()
    lower = comparison_counts.get('lower', 0)
    equal = comparison_counts.get('equal', 0)
    percentile = (((lower * 2) + equal) / (total_record_count * 2)) * 100
    return percentile


def calculate_kiqr_for_single_gene(
    conn: sqlalchemy.engine.Connection, matrix_id: str, gene_id: str, expression_value: float
) -> Optional[float]:
    """
    Gets the kiqr for an expression_value value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        expression_value: the input expression_value

    Returns:
        the kiqr for the input expression_value
    """
    kiqr = conn.execute(
        text(
            f"""
        SELECT
            CASE
                WHEN expression_value_q3 = expression_value_q1 THEN NULL
                ELSE (:input_expression_value - expression_value_q2) /(expression_value_q3 - expression_value_q1)
            END AS kiqr
        FROM
            { full_name(ExpressionMatrixQuartiles) }
        WHERE
            matrix_id = :matrix_id
            AND gene_id = :gene_id;
    """
        ),
        input_expression_value=expression_value,
        matrix_id=matrix_id,
        gene_id=gene_id,
    ).fetchall()
    return kiqr[0]['kiqr']
