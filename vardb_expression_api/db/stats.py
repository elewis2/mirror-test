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
import numpy as np
import pandas as pd
import sqlalchemy
import uuid
import math
from sqlalchemy import text
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrixCoverageValues,
    ExpressionMatrixQuartiles,
    ExpressionMatrixGenes,
    ExpressionMatrixGeneFunctions,
    ExpressionMatrixGeneStats,
)
from vardb_schema.tables.gene_expression import RSEMGenes
from vardb_schema.tables.gene_models import GeneCrossReference, GeneModel
from vardb_schema.tools.load_tools import full_name
from .stats_sql import (
    CALCULATE_KIQRS,
    CALCULATE_PERCENTILES,
    CALCULATE_ZSCORES,
    CALCULATE_NORMALIZED_ZSCORES,
    CALCULATE_PERCENT_ZEROES_FOR_ALL_GENES,
    CALCULATE_KIQR_FOR_SINGLE_GENE,
    CALCULATE_PERCENTILE_FOR_SINGLE_GENE,
    CALCULATE_ZSCORE_FOR_SINGLE_GENE,
    CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_SINGLE_GENE,
    CALCULATE_PERCENT_ZEROES_FOR_SINGLE_GENE,
    CALCULATE_SPEARMAN_CORRELATION,
    CALCULATE_PERCENTILE_FOR_SINGLE_GENE_FOR_MULTIPLE_INPUTS,
    CALCULATE_KIQR_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE,
    CALCULATE_ZSCORE_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE,
    CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE,
)
from .gene_mapping_sql import CREATE_GENE_MAP, GET_GENEMAPPED_INPUT
from .expression import (
    put_gene_ids_and_expression_values_into_db,
    put_rsem_analysis_into_own_table,
    put_rsem_analysis_subset_into_own_table,
)


class VardbMicroError(Exception):
    pass


def calculate_kiqrs(
    conn: sqlalchemy.engine.Connection,
    input_vals: str,
    matrix_id: str,
    matrix_quartiles: str,
) -> None:
    """
    Gets a dataframe containing mapped gene ids and kiqrs for this matrix and this
    set of input values.

    Args:
        conn (sqlalchemy.engine.Connection): the connection to the db
        input_vals: the full name of the table containing the input expression
            values for the genes actually found in the matrix
        matrix_id: the id of the matrix, used to restrict search
        matrix_quartiles: the full name of the table containing the matrix quartile values

    Returns:
        dataframe

    Raises:
        VardbMicroError if the sql results have unexpected columns
    """
    with conn.begin():
        result_proxy = conn.execute(
            text(
                CALCULATE_KIQRS.format(input_expvals=input_vals, matrix_quartiles=matrix_quartiles)
            ),
            {'matrix_id': matrix_id},
        )
        keys = result_proxy.keys()
        if keys != ['unique_mapped_gene_id_pair', 'kiqr']:
            raise VardbMicroError('unexpected column names in sql results')
        results = result_proxy.fetchall()

    return pd.DataFrame(results, columns=keys)


def calculate_percentiles(
    conn: sqlalchemy.engine.Connection,
    input_vals: str,
    matrix_id: str,
    matrix_expvals: str,
) -> None:
    """
    Gets a dataframe containing mapped gene ids and kiqrs for this matrix and this
    set of input values.

    Args:
        conn (sqlalchemy.engine.Connection): the connection to the db
        input_vals: the full name of the table containing the input expression
            values for the genes actually found in the matrix
        matrix_id: the id of the matrix, used to restrict search
        matrix_expvals: the full name of the table containing the matrix expression values

    Returns:
        dataframe

    Raises:
        VardbMicroError if the sql results have unexpected columns

    """
    with conn.begin():
        result_proxy = conn.execute(
            text(
                CALCULATE_PERCENTILES.format(
                    input_expvals=input_vals, matrix_expvals=matrix_expvals
                )
            ),
            {'matrix_id': matrix_id},
        )
        keys = result_proxy.keys()
        if keys != ['unique_mapped_gene_id_pair', 'percentile']:
            raise VardbMicroError('unexpected column names in sql results')
        results = result_proxy.fetchall()
    return pd.DataFrame(results, columns=keys)


def calculate_zscores(
    conn: sqlalchemy.engine.Connection,
    input_vals: str,
    matrix_id: str,
    matrix_genefuncs: str,
) -> None:
    """
    Gets a dataframe containing mapped gene ids and kiqrs for this matrix and this
    set of input values.

    Args:
        conn (sqlalchemy.engine.Connection): the connection to the db
        input_vals: the full name of the table containing the input expression
            values for the genes actually found in the matrix
        matrix_id: the id of the matrix, used to restrict search
        matrix_genefuncs: the full name of the table containing the matrix avg and stddev values

    Returns:
        dataframe

    Raises:
        VardbMicroError if the sql results have unexpected columns
    """
    with conn.begin():
        result_proxy = conn.execute(
            text(
                CALCULATE_ZSCORES.format(
                    input_expvals=input_vals, matrix_genefuncs=matrix_genefuncs
                )
            ),
            {'matrix_id': matrix_id},
        )
        keys = result_proxy.keys()
        if keys != ['unique_mapped_gene_id_pair', 'zscore']:
            raise VardbMicroError('unexpected column names in sql results')
        results = result_proxy.fetchall()
    return pd.DataFrame(results, columns=keys)


def calculate_normalized_log2_minval_zscores(
    conn: sqlalchemy.engine.Connection, input_vals: str, matrix_id: str, matrix_genestats: str
) -> None:
    avg = 'log2_with_minval_avg'
    stdev = 'log2_with_minval_stdev_ddof1'
    processed_expression_value = """
        log(2, (expression_value + 0.001)::numeric)::float
    """
    zscore_name = 'zscore_on_log2_with_minval'
    with conn.begin():
        result_proxy = conn.execute(
            text(
                CALCULATE_NORMALIZED_ZSCORES.format(
                    input_expvals=input_vals,
                    matrix_genestats=matrix_genestats,
                    processed_expression_value=processed_expression_value,
                )
            ),
            {'matrix_id': matrix_id, 'avg': avg, 'stdev': stdev},
        )
        keys = result_proxy.keys()
        if keys != ['unique_mapped_gene_id_pair', 'zscore']:
            raise VardbMicroError('unexpected column names in sql results')
        results = result_proxy.fetchall()
    df = pd.DataFrame(results, columns=keys)
    df = df.rename(columns={'zscore': zscore_name})
    return df


def calculate_normalized_log2_no_zeroes_zscores(
    conn: sqlalchemy.engine.Connection, input_vals: str, matrix_id: str, matrix_genestats: str
) -> None:
    avg = 'log2_with_no_zeroes_avg'
    stdev = 'log2_with_no_zeroes_stdev_ddof1'
    # note that in psql log(1, base) gives a division by zero error; so we have to check
    # whether the input = 1 before calling log(input, base)
    processed_expression_value = """
        CASE WHEN expression_value = 0.0 THEN null
        WHEN expression_value is null THEN null
        WHEN expression_value = 1.0 THEN 0
        ELSE log(2, (expression_value)::numeric)::float END
    """
    zscore_name = 'zscore_on_log2_with_no_zeroes'
    with conn.begin():
        result_proxy = conn.execute(
            text(
                CALCULATE_NORMALIZED_ZSCORES.format(
                    input_expvals=input_vals,
                    matrix_genestats=matrix_genestats,
                    processed_expression_value=processed_expression_value,
                )
            ),
            {'matrix_id': matrix_id, 'avg': avg, 'stdev': stdev},
        )
        keys = result_proxy.keys()
        if keys != ['unique_mapped_gene_id_pair', 'zscore']:
            raise VardbMicroError('unexpected column names in sql results')
        results = result_proxy.fetchall()
    df = pd.DataFrame(results, columns=keys)
    df = df.rename(columns={'zscore': zscore_name})
    return df


def calculate_percent_zeroes(
    conn: sqlalchemy.engine.Connection, matrix_expvals: str, matrix_id: str
) -> None:
    with conn.begin():
        result_proxy = conn.execute(
            text(CALCULATE_PERCENT_ZEROES_FOR_ALL_GENES.format(matrix_expvals=matrix_expvals)),
            {'matrix_id': matrix_id},
        )
        keys = result_proxy.keys()
        if 'mapped_gene_id' not in keys or 'percent_zeroes' not in keys:
            raise VardbMicroError('expected column names not found in sql results')
        results = result_proxy.fetchall()
    df = pd.DataFrame(results, columns=keys)
    df = df[['mapped_gene_id', 'percent_zeroes']].copy()
    return df


def get_all_stats(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    input_vals: str,
    matrix_expvals: str = full_name(ExpressionMatrixCoverageValues),
    matrix_quartiles: str = full_name(ExpressionMatrixQuartiles),
    matrix_genefuncs: str = full_name(ExpressionMatrixGeneFunctions),
    matrix_genestats: str = full_name(ExpressionMatrixGeneStats),
) -> List[Dict]:
    """
    Gets a dataframe containing mapped gene ids, kiqrs and percentiles for this matrix and
    set of input values.

    Args:
        conn (sqlalchemy.engine.Connection): the connection to the db
        input_vals: the full name of the table containing the input expression
            values for the genes actually found in the matrix
        matrix_id: the id of the matrix, used to restrict search
        matrix_expvals: the full name of the table containing the matrix expression values
        matrix_quartiles: the full name of the table containing the matrix quartile values
        matrix_genefuncs: the full name of the table containing the matrix gene func values

    Returns:
        dataframe

    Raises:
        VardbMicroError if the sql results have unexpected columns

    """
    with conn.begin():
        gene_mappings = conn.execute(text(GET_GENEMAPPED_INPUT.format(genemapped_input=input_vals)))
        keys = gene_mappings.keys()
        if keys != [
            'input_gene_id',
            'mapped_gene_id',
            'unique_mapped_gene_id_pair',
            'expression_value',
        ]:
            raise VardbMicroError('unexpected column names in sql results')

        df = pd.DataFrame(gene_mappings.fetchall(), columns=keys)

    kiqrs = calculate_kiqrs(
        conn=conn,
        input_vals=input_vals,
        matrix_id=matrix_id,
        matrix_quartiles=matrix_quartiles,
    )
    df = df.merge(kiqrs, how='left', on='unique_mapped_gene_id_pair')

    percentiles = calculate_percentiles(
        conn=conn,
        input_vals=input_vals,
        matrix_id=matrix_id,
        matrix_expvals=matrix_expvals,
    )
    df = df.merge(percentiles, how='left', on='unique_mapped_gene_id_pair')

    zscores = calculate_zscores(
        conn=conn, input_vals=input_vals, matrix_id=matrix_id, matrix_genefuncs=matrix_genefuncs
    )

    df = df.merge(zscores, how='left', on='unique_mapped_gene_id_pair')

    log2_zscores_with_no_zeroes = calculate_normalized_log2_no_zeroes_zscores(
        conn=conn, input_vals=input_vals, matrix_id=matrix_id, matrix_genestats=matrix_genestats
    )

    df = df.merge(log2_zscores_with_no_zeroes, how='left', on='unique_mapped_gene_id_pair')
    df = df.drop_duplicates()

    log2_zscores_with_minvals = calculate_normalized_log2_minval_zscores(
        conn=conn, input_vals=input_vals, matrix_id=matrix_id, matrix_genestats=matrix_genestats
    )

    df = df.merge(log2_zscores_with_minvals, how='left', on='unique_mapped_gene_id_pair')
    df = df.drop_duplicates()

    percent_zeroes = calculate_percent_zeroes(
        conn=conn, matrix_id=matrix_id, matrix_expvals=matrix_expvals
    )
    df = df.merge(percent_zeroes, how='left', on='mapped_gene_id')
    df = df.drop_duplicates()
    return df


def create_matrix_gene_to_input_gene_map(
    conn: sqlalchemy.engine.Connection,
    session_id: str,
    matrix_id: str,
    raw_input_table: str,
    matrix_genes: str = full_name(ExpressionMatrixGenes),
    gene_model: str = full_name(GeneModel),
    gene_xref: str = full_name(GeneCrossReference),
) -> str:
    """
    Do the percentile and kiqr calculations on some gene_id/expression_value input.

    Attempts to match gene ids used in the input values to gene ids used in the matrix.

    Possible matches:
        exact match: eg ENSG003.13_hg19 -> ENSG003.13_hg19
        external gene id to versioned gene id: eg ENSG003 -> ENSG003.13_hg19
        versioned gene id to different versioned gene id: eg ENSG01.1_hg19 -> ENSG01.2->hg19
        gene id to gene id with different external source: eg ENSG002.1_hg19 -> TCGA|gene10_hg19
        external gene id to gene id with different external source: eg ENSG002 -> TCGA|gene10_hg19

    The field 'unique_mapped_gene_id_pair' is the combo of the input gene id and the
    corresponding matrix gene id, joined by a comma: eg, 'ENSG003,ENSG003.1_hg19' and is unique in
    this table (except for null values where no mapping is found).

    Args:
        conn: the connection to the db
        session_id: a string used to mark any temp storage as belonging to this session
        matrix_id: the id of the matrix of interest
        raw_input_table: the name of the table in the db containing the input gene ids and expression_values.
        gene_model: the full name of the table containing gene model information
        gene_xref: the full name of the table containing gene cross reference information
        matrix_genes: the full name of the table containing the list of matrix gene ids

    Returns:
        the name of the table containing the results of the percentile and kiqr calculations.

    """

    mapped_gene_ids = f"microsv_{session_id}_mapped_gene_ids"
    with conn.begin():
        conn.execute(
            text(
                CREATE_GENE_MAP.format(
                    tablename=mapped_gene_ids,
                    matrix_genes=matrix_genes,
                    gene_model=gene_model,
                    gene_xref=gene_xref,
                    raw_input_table=raw_input_table,
                )
            ),
            {'matrix_id': matrix_id},
        )

    return mapped_gene_ids


def do_stats_on_input_df(
    conn,
    df,
    matrix_id,
    matrix_genes=full_name(ExpressionMatrixGenes),
    gene_model=full_name(GeneModel),
    gene_xref=full_name(GeneCrossReference),
    matrix_expvals=full_name(ExpressionMatrixCoverageValues),
    matrix_quartiles=full_name(ExpressionMatrixQuartiles),
    matrix_genefuncs=full_name(ExpressionMatrixGeneFunctions),
    matrix_genestats=full_name(ExpressionMatrixGeneStats),
):
    """
    For a provided dataframe containing gene ids and expression values, gets percentile and stats
    information for this info compared to the provided matrix_id.

    Args:
        conn: the connection to the db
        df: a dataframe containing 'gene_id' and 'expression_value' columns
        matrix_id: the id of the matrix of interest
        gene_model: the full name of the table containing gene model information
        gene_xref: the full name of the table containing gene cross reference information
        matrix_genes: the full name of the table containing the list of matrix gene ids
        matrix_expvals: the full name of the table containing the list of matrix expression values
        matrix_quartiles: the full name of the table containing the list of matrix quartiles
        matrix_genefuncs: the full name of the table containing the list of matrix gene funcs
    Returns:
        dataframe
    """
    session_id = ''.join(str(uuid.uuid4()).split('-'))
    session_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, matrix_id + session_id)
    tablename_frag = ''.join(str(session_uuid).split('-'))
    raw_input_tablename = f'microsv_raw_input_{tablename_frag}'
    put_gene_ids_and_expression_values_into_db(conn, raw_input_tablename, df)
    mapped_input_values = create_matrix_gene_to_input_gene_map(
        conn, session_id, matrix_id, raw_input_tablename, matrix_genes, gene_model, gene_xref
    )
    output = get_all_stats(
        conn,
        matrix_id,
        mapped_input_values,
        matrix_expvals,
        matrix_quartiles,
        matrix_genefuncs,
        matrix_genestats,
    )
    return output


def do_stats_on_input_analysis_id(
    conn,
    analysis_id,
    matrix_id,
    matrix_genes=full_name(ExpressionMatrixGenes),
    gene_model=full_name(GeneModel),
    gene_xref=full_name(GeneCrossReference),
    matrix_expvals=full_name(ExpressionMatrixCoverageValues),
    matrix_quartiles=full_name(ExpressionMatrixQuartiles),
    rsem_data=full_name(RSEMGenes),
    matrix_genefuncs=full_name(ExpressionMatrixGeneFunctions),
    matrix_genestats=full_name(ExpressionMatrixGeneStats),
):
    """
    For a provided rsem analysis_id, gets percentile and stats
    information for this info compared to the provided matrix_id.

    Args:
        conn: the connection to the db
        analysis_id: the id to look for in the rsem table
        matrix_id: the id of the matrix of interest
        rsem_data: the full name of the table containing rsem gene data
        gene_model: the full name of the table containing gene model information
        gene_xref: the full name of the table containing gene cross reference information
        matrix_genes: the full name of the table containing the list of matrix gene ids
        matrix_expvals: the full name of the table containing the list of matrix expression values
        matrix_quartiles: the full name of the table containing the list of matrix quartiles
        matrix_genefuncs: the full name of the table containing the list of matrix genefuncs

    Returns:
        dataframe
    """
    session_id = ''.join(str(uuid.uuid4()).split('-'))
    session_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, matrix_id + session_id)
    tablename_frag = ''.join(str(session_uuid).split('-'))
    raw_input_tablename = f'microsv_raw_input_{tablename_frag}'
    put_rsem_analysis_into_own_table(
        conn, raw_input_tablename, analysis_id, expression_data_table=rsem_data
    )
    mapped_input_values = create_matrix_gene_to_input_gene_map(
        conn, session_id, matrix_id, raw_input_tablename, matrix_genes, gene_model, gene_xref
    )
    output = get_all_stats(
        conn,
        matrix_id,
        mapped_input_values,
        matrix_expvals,
        matrix_quartiles,
        matrix_genefuncs,
        matrix_genestats,
    )
    return output


def do_stats_for_multiple_inputs_on_single_gene(
    conn,
    orig_df,
    matrix_id,
    gene_id,
    matrix_genes=full_name(ExpressionMatrixGenes),
    gene_model=full_name(GeneModel),
    gene_xref=full_name(GeneCrossReference),
    matrix_expvals=full_name(ExpressionMatrixCoverageValues),
    matrix_quartiles=full_name(ExpressionMatrixQuartiles),
    rsem_data=full_name(RSEMGenes),
    matrix_genefuncs=full_name(ExpressionMatrixGeneFunctions),
    matrix_genestats=full_name(ExpressionMatrixGeneStats),
):
    chunk_size = 100
    num_chunks = math.ceil(len(orig_df) / chunk_size)
    chunks = np.array_split(orig_df, num_chunks)

    output_list = []

    percent_zeroes = calculate_percent_zeroes_for_single_gene(conn, matrix_id, gene_id)
    for df in chunks:
        raw_input_tablename = put_labels_and_expression_values_into_db(conn, df)

        def get_log2_expval_with_minval(expression_value):
            if expression_value < 0.001:
                expression_value = 0.001
            return math.log(expression_value, 2)

        df['log2_expression_value_with_minval'] = df['expression_value'].apply(
            get_log2_expval_with_minval
        )
        raw_input_tablename2 = put_labels_and_expression_values_into_db(
            conn,
            df[['label', 'log2_expression_value_with_minval']],
            expression_value_key='log2_expression_value_with_minval',
        )

        def get_log2_expval_no_zeroes(expression_value):
            if expression_value == 0:
                return None
            return math.log(expression_value, 2)

        df['log2_expression_value_no_zeroes'] = df['expression_value'].apply(
            get_log2_expval_no_zeroes
        )
        prepped_df = df[['label', 'log2_expression_value_no_zeroes']].copy()
        prepped_df = prepped_df[~pd.isnull(prepped_df['log2_expression_value_no_zeroes'])]
        raw_input_tablename3 = put_labels_and_expression_values_into_db(
            conn, prepped_df, expression_value_key='log2_expression_value_no_zeroes'
        )

        percentile = calculate_percentile_for_multiple_values_for_single_gene(
            conn, matrix_id, gene_id, raw_input_tablename
        )

        kiqr = calculate_kiqr_for_multiple_values_for_single_gene(
            conn, matrix_id, gene_id, raw_input_tablename
        )

        zscore = calculate_zscore_for_multiple_values_for_single_gene(
            conn, matrix_id, gene_id, raw_input_tablename
        )
        log2_zscore_with_minvals = (
            calculate_log2_zscore_with_minvals_for_multiple_values_for_single_gene(
                conn, matrix_id, gene_id, raw_input_tablename2
            )
        )
        log2_zscore_with_no_zeroes = (
            calculate_log2_zscore_with_no_zeroes_for_multiple_values_for_single_gene(
                conn, matrix_id, gene_id, raw_input_tablename3
            )
        )

        df = df.merge(percentile, how='outer', on='label')
        df = df.merge(kiqr, how='outer', on='label')
        df = df.merge(zscore, how='outer', on='label')
        df = df.merge(log2_zscore_with_minvals, how='outer', on='label')
        df = df.merge(log2_zscore_with_no_zeroes, how='outer', on='label')
        df['percent_zeroes'] = percent_zeroes
        output_list.append(df)

    output_df = pd.concat(output_list)
    return output_df


def put_labels_and_expression_values_into_db(
    conn, df, chunk_size=200, label_key='label', expression_value_key='expression_value'
):
    """

    Args:
        conn: the connection to the db
        df: a dataframe containing 'gene_id' and 'expression_value' columns
    Returns:
        raw_input_tablename: str referring to the raw input table
    """
    session_id = ''.join(str(uuid.uuid4()).split('-'))
    session_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, session_id)
    tablename_frag = ''.join(str(session_uuid).split('-'))
    raw_input_tablename = f'microsv_raw_input_{tablename_frag}'

    with conn.begin():
        conn.execute(
            text(
                f"""
    DROP TABLE IF EXISTS { raw_input_tablename } CASCADE;

    CREATE temp TABLE { raw_input_tablename } (label text, input_expression_value float);

    """
            )
        )
    if df.empty:
        return

    # splits the df into chunks and executes one insert statement per chunk.
    num_chunks = math.ceil(len(df) / chunk_size)
    chunks = np.array_split(df, num_chunks)

    for chunk in chunks:

        def get_values(row):
            expval = row[expression_value_key]
            label = row[label_key]
            return f"('{label}',{expval})"

        values = chunk.apply(get_values, axis=1)
        with conn.begin():
            conn.execute(
                text(
                    f"""
                insert into {raw_input_tablename} (label, input_expression_value)
                values {','.join(values.to_list())};

            """
                )
            )
    return raw_input_tablename


def calculate_percentile_for_multiple_values_for_single_gene(
    conn,
    matrix_id,
    gene_id,
    raw_input_tablename,
    matrix_expvals: str = full_name(ExpressionMatrixCoverageValues),
):
    session_id = ''.join(str(uuid.uuid4()).split('-'))
    session_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, session_id)
    tablename_frag = ''.join(str(session_uuid).split('-'))
    matrix_expvals_input = f'mexp_{tablename_frag}'
    with conn.begin():
        conn.execute(
            text(
                f"""
        create temp table {matrix_expvals_input}
        as
        select * from {matrix_expvals}
        where matrix_id = :matrix_id
        and gene_id = :gene_id;
    """
            ),
            {'matrix_id': matrix_id, 'gene_id': gene_id},
        )
    with conn.begin():
        expression_value_comparisons = conn.execute(
            text(
                CALCULATE_PERCENTILE_FOR_SINGLE_GENE_FOR_MULTIPLE_INPUTS.format(
                    matrix_expvals=matrix_expvals_input, input_expvals=raw_input_tablename
                )
            ),
            {'matrix_id': matrix_id, 'gene_id': gene_id},
        ).fetchall()
    df = pd.DataFrame(expression_value_comparisons, columns=['label', 'value', 'count'])
    df_labels = df[['label']].drop_duplicates()
    df_lower = df[df['value'] == 'lower'].rename(columns={'count': 'lower'})
    df_greater = df[df['value'] == 'greater'].rename(columns={'count': 'greater'})
    df_equal = df[df['value'] == 'equal'].rename(columns={'count': 'equal'})

    df_all = (
        df_labels.merge(df_lower, how='outer', on='label')
        .merge(df_greater, how='outer', on='label')
        .merge(df_equal, how='outer', on='label')
    )

    df_all['equal'].fillna(0, inplace=True)
    df_all['greater'].fillna(0, inplace=True)
    df_all['lower'].fillna(0, inplace=True)

    df_all['total'] = df_all.apply(lambda row: row.equal + row.greater + row.lower, axis=1)

    df_all['percentile'] = df_all.apply(
        lambda row: (((row.lower * 2) + row.equal) / (row.total * 2)) * 100, axis=1
    )
    return df_all[['label', 'percentile']]


def calculate_percentile_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    expression_value: float,
    matrix_expvals: str = full_name(ExpressionMatrixCoverageValues),
) -> float:
    """
    Gets the percentile for an expression_value value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        expression_value: the input expression_value
        matrix_expvals: the full name of the table containing the matrix expression values

    Returns:
        the percentile for the input expression_value
    """
    with conn.begin():
        expression_value_comparisons = conn.execute(
            text(CALCULATE_PERCENTILE_FOR_SINGLE_GENE.format(matrix_expvals=matrix_expvals)),
            {
                'matrix_id': matrix_id,
                'gene_id': gene_id,
                'input_expression_value': expression_value,
            },
        ).fetchall()
    df = pd.DataFrame(expression_value_comparisons, columns=['expression_value_comparisons'])
    total_record_count = df.shape[0]
    comparison_counts = df['expression_value_comparisons'].value_counts()
    lower = comparison_counts.get('lower', 0)
    equal = comparison_counts.get('equal', 0)
    percentile = (((lower * 2) + equal) / (total_record_count * 2)) * 100
    return percentile


def calculate_kiqr_for_multiple_values_for_single_gene(
    conn,
    matrix_id,
    gene_id,
    raw_input_tablename,
    matrix_quartiles: str = full_name(ExpressionMatrixQuartiles),
) -> Optional[float]:
    """
    Gets the kiqr for an expression_value value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        matrix_quartiles: the full name of the table containing the matrix quartile values

    Returns:
        the kiqr for the input expression_value
    """
    with conn.begin():
        kiqr = conn.execute(
            text(
                CALCULATE_KIQR_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE.format(
                    matrix_quartiles=matrix_quartiles, input_expvals=raw_input_tablename
                )
            ),
            {'matrix_id': matrix_id, 'gene_id': gene_id},
        ).fetchall()
    df = pd.DataFrame(kiqr, columns=['label', 'kiqr'])
    return df


def calculate_kiqr_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    expression_value: float,
    matrix_quartiles: str = full_name(ExpressionMatrixQuartiles),
) -> Optional[float]:
    """
    Gets the kiqr for an expression_value value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        expression_value: the input expression_value
        matrix_quartiles: the full name of the table containing the matrix quartile values

    Returns:
        the kiqr for the input expression_value
    """
    with conn.begin():
        kiqr = conn.execute(
            text(CALCULATE_KIQR_FOR_SINGLE_GENE.format(matrix_quartiles=matrix_quartiles)),
            {
                'matrix_id': matrix_id,
                'gene_id': gene_id,
                'input_expression_value': expression_value,
            },
        ).fetchall()
    return kiqr[0]._mapping['kiqr']


def calculate_zscore_for_multiple_values_for_single_gene(
    conn,
    matrix_id,
    gene_id,
    raw_input_tablename,
    matrix_genefuncs: str = full_name(ExpressionMatrixGeneFunctions),
) -> Optional[float]:
    """
    Gets the zscore for an expression_value value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        expression_value: the input expression_value
        matrix_funcs: the full name of the table containing the matrix gene function values

    Returns:
        the zscore for the input expression_value
    """
    with conn.begin():
        zscore = conn.execute(
            text(
                CALCULATE_ZSCORE_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE.format(
                    matrix_genefuncs=matrix_genefuncs, input_expvals=raw_input_tablename
                )
            ),
            {'matrix_id': matrix_id, 'gene_id': gene_id},
        ).fetchall()
    df = pd.DataFrame(zscore, columns=['label', 'zscore'])
    return df


def calculate_zscore_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    expression_value: float,
    matrix_genefuncs: str = full_name(ExpressionMatrixGeneFunctions),
) -> Optional[float]:
    """
    Gets the zscore for an expression_value value for a single gene in the given matrix.

    Args:
        conn: the connection to the db
        matrix_id: the id of the matrix to check
        gene_id: the id of the gene to check
        expression_value: the input expression_value
        matrix_funcs: the full name of the table containing the matrix gene function values

    Returns:
        the zscore for the input expression_value
    """
    with conn.begin():
        zscore = conn.execute(
            text(CALCULATE_ZSCORE_FOR_SINGLE_GENE.format(matrix_genefuncs=matrix_genefuncs)),
            {
                'matrix_id': matrix_id,
                'gene_id': gene_id,
                'input_expression_value': expression_value,
            },
        ).fetchall()
    return zscore[0]._mapping['zscore']


def calculate_log2_zscore_with_minvals_for_multiple_values_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    raw_input_tablename: str,
    matrix_genestats: str = full_name(ExpressionMatrixGeneStats),
):
    with conn.begin():
        zscore = conn.execute(
            text(
                CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE.format(
                    matrix_genestats=matrix_genestats, input_expvals=raw_input_tablename
                )
            ),
            {
                'matrix_id': matrix_id,
                'gene_id': gene_id,
                'avg_stat_type': 'log2_with_minval_avg',
                'stdev_stat_type': 'log2_with_minval_stdev_ddof1',
            },
        ).fetchall()
    df = pd.DataFrame(zscore, columns=['label', 'zscore_for_log2_with_minvals'])
    return df


def calculate_log2_zscore_with_minvals_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    expression_value: float,
    matrix_genestats: str = full_name(ExpressionMatrixGeneStats),
):
    if expression_value == 0:
        input_expression_value = 0.001
    else:
        input_expression_value = expression_value
    input_expression_value = math.log(input_expression_value, 2)
    with conn.begin():
        zscore = conn.execute(
            text(
                CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_SINGLE_GENE.format(
                    matrix_genestats=matrix_genestats
                )
            ),
            {
                'matrix_id': matrix_id,
                'gene_id': gene_id,
                'input_expression_value': input_expression_value,
                'avg_stat_type': 'log2_with_minval_avg',
                'stdev_stat_type': 'log2_with_minval_stdev_ddof1',
            },
        ).fetchall()
    if zscore:
        return zscore[0]._mapping['zscore']
    return None


def calculate_log2_zscore_with_no_zeroes_for_multiple_values_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    raw_input_tablename: str,
    matrix_genestats: str = full_name(ExpressionMatrixGeneStats),
):
    with conn.begin():
        zscore = conn.execute(
            text(
                CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE.format(
                    matrix_genestats=matrix_genestats, input_expvals=raw_input_tablename
                )
            ),
            {
                'matrix_id': matrix_id,
                'gene_id': gene_id,
                'avg_stat_type': 'log2_with_no_zeroes_avg',
                'stdev_stat_type': 'log2_with_no_zeroes_stdev_ddof1',
            },
        ).fetchall()
    df = pd.DataFrame(zscore, columns=['label', 'zscore_on_log2_with_no_zeroes'])
    return df


def calculate_log2_zscore_with_no_zeroes_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    expression_value: float,
    matrix_genestats: str = full_name(ExpressionMatrixGeneStats),
):
    if expression_value == 0:
        return None
    else:
        input_expression_value = math.log(expression_value, 2)
    with conn.begin():
        zscore = conn.execute(
            text(
                CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_SINGLE_GENE.format(
                    matrix_genestats=matrix_genestats
                )
            ),
            {
                'matrix_id': matrix_id,
                'gene_id': gene_id,
                'input_expression_value': input_expression_value,
                'avg_stat_type': 'log2_with_no_zeroes_avg',
                'stdev_stat_type': 'log2_with_no_zeroes_stdev_ddof1',
            },
        ).fetchall()
    if zscore:
        return zscore[0]._mapping['zscore']
    return zscore


def calculate_percent_zeroes_for_single_gene(
    conn: sqlalchemy.engine.Connection,
    matrix_id: str,
    gene_id: str,
    matrix_expvals: str = full_name(ExpressionMatrixCoverageValues),
):
    with conn.begin():
        zero_percents = conn.execute(
            text(CALCULATE_PERCENT_ZEROES_FOR_SINGLE_GENE.format(matrix_expvals=matrix_expvals)),
            {'matrix_id': matrix_id, 'gene_id': gene_id},
        ).fetchall()
    if len(zero_percents) == 1:
        return zero_percents[0]._mapping['percent_zeroes']
    if len(zero_percents) > 1:
        return 'more than one result returned'
    return 'gene not found in matrix'


def do_gene_map_for_single_gene(
    conn,
    session_id,
    matrix_id,
    gene_id,
    gene_model=full_name(GeneModel),
    gene_xref=full_name(GeneCrossReference),
    matrix_genes=full_name(ExpressionMatrixGenes),
):
    raw_input_table = text('(select :input_gene_id as gene_id, 0 as expression_value)')
    output_table = f'microsv_genemap_{session_id}'
    with conn.begin():
        conn.execute(
            text(
                CREATE_GENE_MAP.format(
                    tablename=output_table,
                    raw_input_table=raw_input_table,
                    gene_model=full_name(GeneModel),
                    gene_xref=full_name(GeneCrossReference),
                    matrix_genes=full_name(ExpressionMatrixGenes),
                )
            ),
            {'matrix_id': matrix_id, 'input_gene_id': gene_id},
        )

    with conn.begin():
        mapped_ids = conn.execute(
            text(
                f"""
        select distinct mapped_gene_id as gene_id from {output_table};
    """
            )
        ).fetchall()

    return mapped_ids


def get_gene_list_name(conn, matrix_id, analysis_id):
    default_adult_gene_list_name = 'adult_differentially_expressed_genes'

    pediatric_projects = ['target', 'profyle', 'pediatric']
    if any([proj in matrix_id for proj in pediatric_projects]):
        return 'peds_differentially_expressed_genes'

    if matrix_id in [
        'tcga_brca_er_pos__her2_neg_v10_tpm',
        'tcga_brca_er_neg__her2_neg_v10_tpm',
        'tcga_brca_er_pos__her2_pos_v10_tpm',
        'tcga_brca_er_neg__her2_pos_v10_tpm',
    ]:
        return 'tcga_brca_v10_receptor_status_differentially_expressed_genes'
    if matrix_id in [
        'tcga_brca_luma_v10_tpm',
        'tcga_brca_lumb_v10_tpm',
        'tcga_brca_her2_v10_tpm',
        'tcga_brca_basal_v10_tpm',
    ]:
        return 'tcga_brca_v10_molecular_differentially_expressed_genes'
    return default_adult_gene_list_name


def do_spearman_corr_on_input_analysis_id(
    conn,
    analysis_id,
    matrix_id,
    gene_list_name=None,
    matrix_genes=full_name(ExpressionMatrixGenes),
    gene_model=full_name(GeneModel),
    gene_xref=full_name(GeneCrossReference),
    matrix_expvals=full_name(ExpressionMatrixCoverageValues),
    gene_list_table='gene_info.gene_list',
    rsem_data=full_name(RSEMGenes),
):
    """

    Args:
        conn: the connection to the db
        analysis_id: the id to look for in the rsem table
        matrix_id: the id of the matrix of interest
        rsem_data: the full name of the table containing rsem gene data
        gene_model: the full name of the table containing gene model information
        gene_xref: the full name of the table containing gene cross reference information
        matrix_genes: the full name of the table containing the list of matrix gene ids
        matrix_expvals: the full name of the table containing the list of matrix expression values
        matrix_quartiles: the full name of the table containing the list of matrix quartiles

    Returns:
        dataframe
    """
    if not gene_list_name:
        gene_list_name = get_gene_list_name(conn, matrix_id, analysis_id)
    session_id = ''.join(str(uuid.uuid4()).split('-'))
    session_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, matrix_id + session_id)
    tablename_frag = ''.join(str(session_uuid).split('-'))
    raw_input_tablename = f'microsv_raw_input_{tablename_frag}'

    put_rsem_analysis_subset_into_own_table(
        conn,
        temp_tablename=raw_input_tablename,
        analysis_id=analysis_id,
        expression_data_table=rsem_data,
        gene_list_table=gene_list_table,
        gene_list_name=gene_list_name,
    )
    with conn.begin():
        raw_input_exists = conn.execute(
            text(f'select exists (select * from {raw_input_tablename});')
        ).fetchall()[0][0]
    if not raw_input_exists:
        return {'output': [], 'gene_list': [], 'gene_list_name': gene_list_name}
    mapped_input_values = create_matrix_gene_to_input_gene_map(
        conn, session_id, matrix_id, raw_input_tablename, matrix_genes, gene_model, gene_xref
    )
    with conn.begin():
        gene_list = conn.execute(
            text(
                f"""
        select input_gene_id as list_gene_id,
        unique_mapped_gene_id_pair is not null as gene_used
        from {mapped_input_values};
    """
            )
        ).fetchall()
    with conn.begin():
        output = conn.execute(
            text(
                CALCULATE_SPEARMAN_CORRELATION.format(
                    input_expvals=mapped_input_values, matrix_expvals=matrix_expvals
                )
            ),
            {'matrix_id': matrix_id},
        ).fetchall()

    return {'output': output, 'gene_list': gene_list, 'gene_list_name': gene_list_name}


def get_expression_for_gene_in_multiple_matrices(
    conn,
    gene_id,
    matrix_list,
    matrix_covg=full_name(ExpressionMatrixCoverageValues),
    gigm=full_name(GeneModel),
):
    gene_query = """
        select distinct id
        from {gigm}
        where external_gene_id = :gene_id;
    """
    with conn.begin():
        gene_id_list = conn.execute(
            text(gene_query.format(gigm=gigm)), {'gene_id': gene_id}
        ).fetchall()
    gene_id_list = [item[0] for item in gene_id_list]

    stmt = """
        SELECT
            matrix_id,
            gene_id,
            array_agg(expression_value) as expression_values

        FROM (
            SELECT DISTINCT matrix_id,
            analysis_id,
            expression_value,
            gene_id
            from {matrix_covg}
        WHERE matrix_id in :matrix_ids
        AND gene_id in :gene_id_list) t
        group by 1,2;
    """
    with conn.begin():
        output = conn.execute(
            text(stmt.format(matrix_covg=matrix_covg)),
            {'matrix_ids': tuple(matrix_list), 'gene_id_list': tuple(gene_id_list)},
        ).fetchall()
    return output


def get_deseq_data_for_cohorts(conn, cohort_a_id, cohort_b_id, deseq='expression_matrices.deseq2'):
    stmt = """
        select * from {deseq}
        where cohort_a_id = :cohort_a_id
        and cohort_b_id = :cohort_b_id;
    """
    with conn.begin():
        output = conn.execute(
            text(stmt.format(deseq=deseq)), {'cohort_a_id': cohort_a_id, 'cohort_b_id': cohort_b_id}
        ).fetchall()
    return output
