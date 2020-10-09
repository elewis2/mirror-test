"""
Handles sql logic for doing calculations on the db side.

Calculates the iqrs and percentiles for an input list of rpkms compared to a specified matrix.

Does not use log values.

To get the quartiles, uses a formula equivalent to R's quantile type 7.

Uses 'median' strategy to get the percentile. That is:
    num_lower = number of rpkms in the matrix that are lower than x
    num_equal = number of rpkms equal to x
    num_total = total number of rpkms in the matrix
    percentile(x) = ((2*num_lower + num_equal)/(2*num_total))*100

Where an input gene name maps to more than one gene name in the matrix, each unique pair is
    included in the output.

Where more than one input gene name maps to a single gene name in the matrix, each unique pair is
    included in the output.

"""
import pandas as pd
from sqlalchemy import text

from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrixCoverageValues,
    ExpressionMatrixRpkmQuartiles,
)
from vardb_schema.tables.gene_models import GeneCrossReference
from vardb_schema.tools.load_tools import full_name


def calculate_kiqrs(conn, filtered_input_rpkms, matrix_id, kiqrs):
    """
    Generates sql to calculate iqrs. Adds rows with 'null' for iqr value if
    iqr can't be calculated due to divide-by-zero error.

    Args:
        conn (sqlalchemy.Engine.connection): the connection to the db
        filtered_input_rpkms (str): the name of the table containing the input rpkms for the genes
            actually found in the matrix
        matrix_id (str): the id of the matrix, used to restrict search
        kiqrs (str): the name of the temp table that will be created to store the iqrs

    Returns:
        (str): sql to generate the table containing the kiqrs
    """
    quartiles = f'{filtered_input_rpkms}_quartiles'

    # get median and calculate iqr from rpkm quartiles table
    conn.execute(
        f"""
    CREATE temp TABLE { quartiles } AS
    SELECT
        gene_id,
        rpkm_q2 AS median,
        rpkm_q3 - rpkm_q1 AS iqr
    FROM
        { full_name(ExpressionMatrixRpkmQuartiles) }
    WHERE
        matrix_id = '{matrix_id}';

    """
    )

    # calculate the kiqrs
    conn.execute(
        f"""
    CREATE temp TABLE { kiqrs } AS
    SELECT
        { filtered_input_rpkms }.mapped_gene_id,
        { filtered_input_rpkms }.unique_mapped_gene_id_pair,
        (
            (
                { filtered_input_rpkms }.rpkm :: float - { quartiles }.median
            ) / { quartiles }.iqr
        ) AS kiqr
    FROM
        { filtered_input_rpkms },
        { quartiles }
    WHERE
        { filtered_input_rpkms }.mapped_gene_id = { quartiles }.gene_id
        AND { quartiles }.iqr != 0;

    """
    )

    # add null values to the existing temp table for genes where the iqr couldn't be calculated
    conn.execute(
        f"""
    INSERT INTO
        { kiqrs }
    SELECT
        { filtered_input_rpkms }.unique_mapped_gene_id_pair,
        { filtered_input_rpkms }.mapped_gene_id,
        NULL
    FROM
        { filtered_input_rpkms },
        { quartiles }
    WHERE
        { filtered_input_rpkms }.mapped_gene_id = { quartiles }.gene_id
        AND { quartiles }.iqr = 0;

    """
    )


def calculate_percentiles(conn, filtered_input_rpkms, matrix_id, percentiles, session_id):
    """
    Generates sql to calculate percentiles.

    Args:
        filtered_input_rpkms (str): the name of the table containing the input rpkms
        matrix_coverage_values (str): the name of the table containing rpkms for this matrix
        matrix_id (str): the id of the matrix, used to restrict search of the matrix_coverage_values
        percentiles (str): the name of the temp table that will be created to store the percentiles
        session_id (str): the string fragment to use to mark new tables as belonging to this session

    Returns:
        (str): sql to generate the table containing the percentiles

    """

    matrix_coverage_values = full_name(ExpressionMatrixCoverageValues)

    # do all the rpkm comparisons, and mark which matrix values are equal to the input rpkm
    # and which are lower
    comparisons = f'vdbem_{session_id}_comparisons'
    conn.execute(
        f"""
    CREATE temp TABLE { comparisons } AS
    SELECT
        { filtered_input_rpkms }.unique_mapped_gene_id_pair,
        { filtered_input_rpkms }.mapped_gene_id,
        { filtered_input_rpkms }.rpkm :: float = { matrix_coverage_values }.rpkm AS matrix_rpkm_is_equal,
        { filtered_input_rpkms }.rpkm :: float > { matrix_coverage_values }.rpkm AS matrix_rpkm_is_lower
    FROM
        { filtered_input_rpkms },
        { matrix_coverage_values }
    WHERE
        { filtered_input_rpkms }.mapped_gene_id = { matrix_coverage_values }.gene_id
        AND { matrix_coverage_values }.matrix_id = '{matrix_id}';

    """
    )

    # count the equal values and the lower values
    comparison_counts = f'vdbem_{session_id}_comparison_counts'
    conn.execute(
        f"""CREATE temp TABLE { comparison_counts } AS
    SELECT
        unique_mapped_gene_id_pair,
        count(unique_mapped_gene_id_pair) AS num_records,
        sum(matrix_rpkm_is_equal :: int) AS num_equal,
        sum(matrix_rpkm_is_lower :: int) AS num_lower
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


def get_percentile_and_kiqr(conn, session_id, matrix_id, raw_input_table, mapped_gene_ids):
    # create a filtered version of the input (gene, rpkm) list, containing only the
    # rpkms for genes that are actually included in the matrix definition
    filtered_input_rpkms = f'vdbem_{session_id}_filtered_input_rpkms'
    conn.execute(
        f"""
    CREATE temp TABLE { filtered_input_rpkms } AS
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
        conn=conn, filtered_input_rpkms=filtered_input_rpkms, matrix_id=matrix_id, kiqrs=kiqrs
    )

    percentiles = f'vdbem_{session_id}_percentiles'
    calculate_percentiles(
        conn=conn,
        filtered_input_rpkms=filtered_input_rpkms,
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
        { mapped_gene_ids }.rpkm,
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
                { filtered_input_rpkms }
        );

    """
    )

    output_list = conn.execute(
        f"""
    SELECT
        *
    FROM
        { output_data }
    ORDER BY
        { output_data }.unique_mapped_gene_id_pair;
    """
    ).fetchall()
    return output_list


def map_input_genes_to_matrix_gene_versions(conn, session_id, matrix_id, raw_input_table):
    """
    Do the percentile and kiqr calculations on some gene_id/rpkm input.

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
        raw_input_table: the name of the table in the db containing the input gene ids
            and rpkms.

    Returns:
        the results of the percentile and kiqr calculations.

    """

    mapped_gene_ids = f"raw_{session_id}_gene_ids"
    conn.execute(
        f"""
    CREATE temp TABLE { mapped_gene_ids } AS
    SELECT
        { raw_input_table }.gene_id AS input_gene_id,
        gene_info.gene_model.id AS mapped_gene_id,
        gene_info.gene_model.id AS unique_mapped_gene_id_pair,
        { raw_input_table }.rpkm
    FROM
        { raw_input_table }
        JOIN gene_info.gene_model ON (
            { raw_input_table }.gene_id = gene_info.gene_model.external_gene_id
            OR { raw_input_table }.gene_id = gene_info.gene_model.id
        )
        JOIN expression_matrices.expression_matrix_genes ON (
            gene_info.gene_model.id = expression_matrices.expression_matrix_genes.gene_id
        )
    WHERE
        expression_matrices.expression_matrix_genes.matrix_id = '{matrix_id}';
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


def map_input_genes_to_matrix_genes(conn, session_id, matrix_id, raw_input_table):
    """
    Do the percentile and kiqr calculations on some gene_id/rpkm input for which the gene model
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
        raw_input_table: the name of the table in the db containing the input gene ids
            and rpkms.

    Returns:
        the results of the percentile and kiqr calculations.

    """

    mapped_gene_ids = f"{raw_input_table}_mapped_gene_ids"
    conn.execute(
        f"""
    CREATE temp TABLE { mapped_gene_ids } AS
    SELECT
        { raw_input_table }.gene_id AS input_gene_id,
        gene_list.to_gene_id AS mapped_gene_id,
        gene_list.id AS unique_mapped_gene_id_pair,
        { raw_input_table }.rpkm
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


def calculate_percentile_for_single_gene(conn, matrix_id, gene_id, rpkm):
    """
    Gets the percentile for an rpkm value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        rpkm: the input rpkm

    Returns:
        float: the percentile for the input rpkm
    """
    rpkm_comparisons = conn.execute(
        text(
            f"""SELECT
                CASE
                    WHEN rpkm = :input_rpkm THEN 'equal'
                    WHEN rpkm > :input_rpkm THEN 'greater'
                    WHEN rpkm < :input_rpkm THEN 'lower'
                    ELSE NULL
                END AS rpkm_comparison
            FROM
                { full_name(ExpressionMatrixCoverageValues) }
            WHERE
                matrix_id = :matrix_id
                AND gene_id = :gene_id
    """
        ),
        matrix_id=matrix_id,
        gene_id=gene_id,
        input_rpkm=rpkm,
    ).fetchall()
    df = pd.DataFrame(rpkm_comparisons, columns=['rpkm_comparisons'])
    total_record_count = df.shape[0]
    comparison_counts = df['rpkm_comparisons'].value_counts()
    lower = comparison_counts.get('lower', 0)
    equal = comparison_counts.get('equal', 0)
    percentile = (((lower * 2) + equal) / (total_record_count * 2)) * 100
    return percentile


def calculate_kiqr_for_single_gene(conn, matrix_id, gene_id, rpkm):
    """
    Gets the kiqr for an rpkm value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        rpkm: the input rpkm

    Returns:
        float or null: the kiqr for the input rpkm
    """
    kiqr = conn.execute(
        text(
            f"""
        SELECT
            CASE
                WHEN rpkm_q3 = rpkm_q1 THEN NULL
                ELSE (:input_rpkm - rpkm_q2) /(rpkm_q3 - rpkm_q1)
            END AS kiqr
        FROM
            { full_name(ExpressionMatrixRpkmQuartiles) }
        WHERE
            matrix_id = :matrix_id
            AND gene_id = :gene_id;
    """
        ),
        input_rpkm=rpkm,
        matrix_id=matrix_id,
        gene_id=gene_id,
    ).fetchall()
    return kiqr[0]['kiqr']
