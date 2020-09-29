"""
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

import re
import datetime
from pathlib import Path

from sqlalchemy import create_engine
import pandas as pd

from vardb_schema.tools.parsers import get_parser, add_args
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrixGenes,
    ExpressionMatrixCoverageValues,
    ExpressionMatrixRpkmQuartiles,
)
from vardb_schema.tables.gene_models import GeneCrossReference
from vardb_schema.tools.load_tools import df_to_base_table, full_name


def get_args():
    """
    Gets the arg parser and adds the args needed.

    Returns:
        (argparse.ArgumentParser): parser of args for connecting to hawq evaluating one input file
     """
    parser = get_parser(description='Gets args for connecting to db and running this microservice')
    parser = add_args(parser, hawq=True, hdfs=True)
    parser.add_argument(
        '--matrix-id', help='The id in vardb of an expression matrix.', required=True
    )
    parser.add_argument(
        '--input-file',
        help='The complete pathway to the input file. See README for format requirements.',
        required=True,
    )
    return parser.parse_args()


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
        create temp table {quartiles} as select gene_id,
        rpkm_q2 as median,
        rpkm_q3 - rpkm_q1 as iqr
        from {full_name(ExpressionMatrixRpkmQuartiles)}
        where matrix_id = '{matrix_id}';
    """
    )

    # calculate the kiqrs
    conn.execute(
        f"""
        create temp table {kiqrs} as
        select {filtered_input_rpkms}.mapped_gene_id,
        {filtered_input_rpkms}.unique_mapped_gene_id_pair,
        (
            ({filtered_input_rpkms}.rpkm::float - {quartiles}.median)/{quartiles}.iqr
        ) as kiqr
        from {filtered_input_rpkms}, {quartiles}
        where {filtered_input_rpkms}.mapped_gene_id = {quartiles}.gene_id
        and {quartiles}.iqr != 0;
    """
    )

    # add null values to the existing temp table for genes where the iqr couldn't be calculated
    conn.execute(
        f"""
        insert into {kiqrs}
        select {filtered_input_rpkms}.unique_mapped_gene_id_pair,
        {filtered_input_rpkms}.mapped_gene_id, null
        from {filtered_input_rpkms}, {quartiles}
        where {filtered_input_rpkms}.mapped_gene_id = {quartiles}.gene_id
        and {quartiles}.iqr = 0;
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
        create temp table {comparisons} as
        select {filtered_input_rpkms}.unique_mapped_gene_id_pair, {filtered_input_rpkms}.mapped_gene_id,
        {filtered_input_rpkms}.rpkm::float = {matrix_coverage_values}.rpkm as matrix_rpkm_is_equal,
        {filtered_input_rpkms}.rpkm::float > {matrix_coverage_values}.rpkm as matrix_rpkm_is_lower
        from {filtered_input_rpkms}, {matrix_coverage_values}
        where {filtered_input_rpkms}.mapped_gene_id = {matrix_coverage_values}.gene_id
        and {matrix_coverage_values}.matrix_id = '{matrix_id}';
    """
    )

    # count the equal values and the lower values
    comparison_counts = f'vdbem_{session_id}_comparison_counts'
    conn.execute(
        f"""
        create temp table {comparison_counts} as
        select unique_mapped_gene_id_pair,
        count(unique_mapped_gene_id_pair) as num_records,
        sum(matrix_rpkm_is_equal::int) as num_equal,
        sum(matrix_rpkm_is_lower::int) as num_lower
        from {comparisons} group by unique_mapped_gene_id_pair;
    """
    )

    # do the percentile calculation, using the above counts
    conn.execute(
        f"""
        create temp table {percentiles} as
        select unique_mapped_gene_id_pair,
        (
            (num_lower::float*2 + num_equal::float)
            / (num_records::float*2)
        )*100 as percentile
        from {comparison_counts};
    """
    )


def do_calculations_unmapped(conn, session_id, matrix_id, raw_input_table):
    """
    Do the percentile and kiqr calculations on some gene_id/rpkm input.

    Match either the input gene_id (ENSG003.13_hg19 -> ENSG003.13_hg19)
    or the version of the input gene_id that is actually used in the coverage analysis
    (ENSG003 -> ENGS003.13_hg19). Does not convert ensembl gene names to tcga gene names
    or vice versa.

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
        create temp table {mapped_gene_ids} as
        select {raw_input_table}.gene_id as input_gene_id,
        gene_info.gene_model.id as mapped_gene_id,
        gene_info.gene_model.id as unique_mapped_gene_id_pair,
        {raw_input_table}.rpkm
        from {raw_input_table}
        join gene_info.gene_model
            on ({raw_input_table}.gene_id = gene_info.gene_model.external_gene_id
            OR
            {raw_input_table}.gene_id = gene_info.gene_model.id
            )
        join expression_matrices.expression_matrix_genes
            on (gene_info.gene_model.id = expression_matrices.expression_matrix_genes.gene_id)
        where expression_matrices.expression_matrix_genes.matrix_id = '{matrix_id}';
    """
    )
    conn.execute(
        f"""
        insert into {mapped_gene_ids}
        select {raw_input_table}.gene_id as input_gene_id,
        'no mapped gene id found' as mapped_gene_id
        from {raw_input_table}
        where {raw_input_table}.gene_id not in (select input_gene_id from {mapped_gene_ids});
    """
    )

    # create a filtered version of the input (gene, rpkm) list, containing only the
    # rpkms for genes that are actually included in the matrix definition
    filtered_input_rpkms = f'vdbem_{session_id}_filtered_input_rpkms'
    conn.execute(
        f"""
        create temp table {filtered_input_rpkms} as
        select * from {mapped_gene_ids}
        where mapped_gene_id != 'no mapped gene id found';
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

    output_data = f'vdbem_output_{session_id}_{matrix_id}'
    conn.execute(
        f"""
        create temp table {output_data} as
        select
        {mapped_gene_ids}.input_gene_id,
        {mapped_gene_ids}.mapped_gene_id,
        {mapped_gene_ids}.unique_mapped_gene_id_pair,
        {mapped_gene_ids}.rpkm,
        {percentiles}.percentile,
        {kiqrs}.kiqr
        from {mapped_gene_ids}, {kiqrs}, {percentiles}
        where {mapped_gene_ids}.unique_mapped_gene_id_pair = {kiqrs}.unique_mapped_gene_id_pair
        and {mapped_gene_ids}.unique_mapped_gene_id_pair = {percentiles}.unique_mapped_gene_id_pair;
    """
    )

    conn.execute(
        f"""
        insert into {output_data}
        select {mapped_gene_ids}.input_gene_id, {mapped_gene_ids}.mapped_gene_id
        from {mapped_gene_ids}
        where {mapped_gene_ids}.mapped_gene_id = 'no mapped gene id found';
    """
    )

    conn.execute(
        f"""
        insert into {output_data}
        select {mapped_gene_ids}.input_gene_id,
        {mapped_gene_ids}.mapped_gene_id,
        'no coverage data in this matrix' as unique_mapped_gene_id_pair
        from {mapped_gene_ids}
        where {mapped_gene_ids}.unique_mapped_gene_id_pair not in
            (select unique_mapped_gene_id_pair
            from {filtered_input_rpkms});
    """
    )

    output_list = conn.execute(
        f"""
        select * from {output_data} order by {output_data}.unique_mapped_gene_id_pair;
    """
    ).fetchall()
    return output_list


def do_calculations_mapped(conn, session_id, matrix_id, raw_input_table):

    # get the names used in the tcga data corresponding to the ens names in the input file.
    # the field 'unique_mapped_gene_id_pair' is the string combo of the ids of the from-gene and the to-gene.
    # it is assumed that the input gene list contains no duplicates, and the matrix gene list contains
    # no duplicates, but that the mapping of the input gene ids to the matrix gene ids might not be
    # one-to-one or onto. to avoid making the decision about which mappings are valid, all unique
    # pairs are included.
    mapped_gene_ids = f"{raw_input_table}_mapped_gene_ids"
    conn.execute(
        f"""
        create temp table {mapped_gene_ids} as
        select {raw_input_table}.gene_id as input_gene_id,
        gene_list.to_gene_id as mapped_gene_id,
        gene_list.id as unique_mapped_gene_id_pair,
        {raw_input_table}.rpkm
        from {raw_input_table},
            (
                select distinct id, from_gene_id, to_gene_id
                from {full_name(GeneCrossReference)}
            ) as gene_list
        where {raw_input_table}.gene_id = gene_list.from_gene_id;
    """
    )
    conn.execute(
        f"""
        insert into {mapped_gene_ids}
        select {raw_input_table}.gene_id as input_gene_id,
        'no mapped gene id found' as mapped_gene_id
        from {raw_input_table}
        where {raw_input_table}.gene_id not in (select input_gene_id from {mapped_gene_ids});
    """
    )

    # create a filtered version of the input (gene, rpkm) list, containing only the
    # rpkms for genes that are actually included in the matrix definition
    filtered_input_rpkms = f'vdbem_{session_id}_filtered_input_rpkms'
    conn.execute(
        f"""
        create temp table {filtered_input_rpkms} as
        select {mapped_gene_ids}.mapped_gene_id,
        {mapped_gene_ids}.unique_mapped_gene_id_pair,
        {mapped_gene_ids}.rpkm
        from {mapped_gene_ids}, {full_name(ExpressionMatrixGenes)}
        where {mapped_gene_ids}.mapped_gene_id = {full_name(ExpressionMatrixGenes)}.gene_id
        and {full_name(ExpressionMatrixGenes)}.matrix_id = '{matrix_id}';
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

    output_data = f'vdbem_output_{session_id}_{matrix_id}'
    conn.execute(
        f"""
        create temp table {output_data} as
        select
        {mapped_gene_ids}.input_gene_id,
        {mapped_gene_ids}.mapped_gene_id,
        {mapped_gene_ids}.unique_mapped_gene_id_pair,
        {mapped_gene_ids}.rpkm,
        {percentiles}.percentile,
        {kiqrs}.kiqr
        from {mapped_gene_ids}, {kiqrs}, {percentiles}
        where {mapped_gene_ids}.unique_mapped_gene_id_pair = {kiqrs}.unique_mapped_gene_id_pair
        and {mapped_gene_ids}.unique_mapped_gene_id_pair = {percentiles}.unique_mapped_gene_id_pair;
    """
    )

    conn.execute(
        f"""
        insert into {output_data}
        select {mapped_gene_ids}.input_gene_id, {mapped_gene_ids}.mapped_gene_id
        from {mapped_gene_ids}
        where {mapped_gene_ids}.mapped_gene_id = 'no mapped gene id found';
    """
    )

    conn.execute(
        f"""
        insert into {output_data}
        select {mapped_gene_ids}.input_gene_id,
        {mapped_gene_ids}.mapped_gene_id,
        'no coverage data in this matrix' as unique_mapped_gene_id_pair
        from {mapped_gene_ids}
        where {mapped_gene_ids}.unique_mapped_gene_id_pair not in
            (select unique_mapped_gene_id_pair
            from {filtered_input_rpkms});
    """
    )

    output_list = conn.execute(
        f"""
        select * from {output_data} order by {output_data}.unique_mapped_gene_id_pair;
    """
    ).fetchall()
    return output_list


def do_calculations_on_dataframe(conn, session_id, matrix_id, df, hdfs_dir, scratch_dir):
    """
    Upload a given dataframe to the database and run the calculations on all its contents.

    Args:
        conn (sqlalchemy.engine.Connection): the connection to the db
        session_id (str): string to use to mark temp tables as belonging to this session
        matrix_id (str): the id of the matrix to use for calculations
        df (pandas.DataFrame): dataframe containing the input gene/rpkm values
        hdfs_dir (str): the temp hdfs directory to use to move the df into the db
        scratch_dir (str): the temp directory to use to move the df into the db

    Returns:
        output_df (pandas.DataFrame): a dataframe containing the output of the calculations
     """
    # don't use genes that appear multiple times in the input
    # (due to eg bad gene model conversion strategy)
    df['count'] = df.groupby(['gene_id'])['gene_id'].transform('count')
    df = df[df['count'] == 1]
    df = df[['gene_id', 'rpkm']].copy()

    raw_input_table = f'vdbem_{session_id}_{matrix_id}_input'
    conn.execute(f'drop table if exists {raw_input_table};')
    df_to_base_table(
        tablename=raw_input_table, hdfs_dir=hdfs_dir, scratch_dir=scratch_dir, conn=conn, df=df
    )

    output_list = do_calculations(conn, session_id, matrix_id, raw_input_table)
    output_df = pd.DataFrame(
        output_list,
        columns=[
            'input_gene_id',
            'mapped_gene_id',
            'unique_mapped_pair',
            'rpkm',
            'percentile',
            'kiqr',
        ],
    )
    conn.execute(f'drop table {raw_input_table};')
    return output_df


def main():
    args = get_args()

    input_file = args.input_file
    matrix_id = args.matrix_id
    session_id = re.sub(r'[\s:.-]+', '_', str(datetime.datetime.now()))

    tr_url = get_url(args)
    tr_engine = create_engine(tr_url, echo=args.echo)
    conn = tr_engine.connect()
    print('----------------------------')
    print(f"""input file path: {input_file} \nmatrix id: {matrix_id}""")

    df = pd.read_csv(input_file)
    output_df = do_calculations_on_dataframe(
        conn, session_id, matrix_id, df, args.hdfs_dir, args.scratch_dir
    )

    input_filename = Path(input_file).stem
    output_filename = f'output_for_{matrix_id}_{input_filename}.csv'
    output_df.to_csv(output_filename)

    print(f'output written to {output_filename}')
    print('----------------------------')


if __name__ == '__main__':
    main()
