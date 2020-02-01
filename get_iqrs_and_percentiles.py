"""
Calculates the iqrs and percentiles for an input list of rpkms compared to a specified matrix.

Does not use log values.
NB: ***This means that all rpkms in the matrix are used to produce the iqr and
the percentiles, even those equal to 0.***

To get the iqr, uses pre-calculated rpkm quartile values stored in vardb. So:
    iqr(x) = (x - q2_rpkm)/q3_pkm - q1_rpkm)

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

import argparse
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


minval = 0.001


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
    parser.add_argument(
        '--log',
        help='The log setting to use. Default is None. Other possible values are reg and minvals.',
        required=False,
        action='store_true',
    )
    return parser.parse_args()


def calculate_iqrs(conn, filtered_input_rpkms, matrix_id, iqrs, log):
    """
    Generates sql to calculate iqrs. Adds rows with 'null' for iqr value if
    iqr can't be calculated due to divide-by-zero error.

    Uses midpoint interpolation for quartile values that fall between two values in the set.
    Does NOT use Tukey's hinges.

    Args:
        conn (sqlalchemy.Engine.connection): the connection to the db
        filtered_input_rpkms (str): the name of the table containing the input rpkms for the genes
            actually found in the matrix
        matrix_id (str): the id of the matrix, used to restrict search
        iqrs (str): the name of the temp table that will be created to store the iqrs
        logtype(str): the log strategy to use to get the iqrs.

    Returns:
        (str): sql to generate the table containing the iqrs
    """
    rpkm_val = 'rpkm'
    if log:
        rpkm_val = f'case when rpkm > 0 then log(rpkm) else log({minval}) end as rpkm'

    # assign row numbers to the sorted rpkms
    conn.execute(
        f"""
        create temp table rpkm_row_numbers as
        select matrix_id, gene_id, {rpkm_val},
        row_number() over(partition by gene_id order by rpkm) as row_num
        from expression_matrices.expression_matrix_coverage_values
        where matrix_id = '{matrix_id}';
    """
    )

    # get the total number of rows
    conn.execute(
        f"""
        create temp table total_rpkms as
        select gene_id, count(gene_id) as total
        from rpkm_row_numbers group by gene_id;
    """
    )

    # determine the row numbers associated with the ith and jth rows on either side of each
    # quartile value. if the quartile falls on a single element of the set, the ith and jth rows
    # should be the same. does NOT use tukey's hinges
    conn.execute(
        f"""
        create temp table median_quartile_row_nums as
        select gene_id, total / 2 as ith_row,
        case when mod(total, 2) = 0 then (total / 2) + 1
        else total / 2 end as jth_row
        from total_rpkms;

        create temp table first_quartile_row_nums as
        select gene_id, ith_row / 2 as ith_row,
        case when mod(ith_row, 2) = 0 then (ith_row / 2) + 1
        else ith_row / 2 end as jth_row
        from median_quartile_row_nums;

        create temp table third_quartile_row_nums as
        select gene_id, (ith_row / 2) + ith_row as ith_row,
        case when mod(ith_row, 2) = 0 then (ith_row / 2) + ith_row
        else (ith_row / 2) + ith_row end as jth_row
        from median_quartile_row_nums;
    """
    )

    # get the rpkms associated with the ith and jth row numbers, for each quartile
    conn.execute(
        f"""
        create temp table median_ith_values as
        select rpkm_row_numbers.gene_id, rpkm from rpkm_row_numbers, median_quartile_row_nums
        where rpkm_row_numbers.row_num = median_quartile_row_nums.ith_row
        and rpkm_row_numbers.gene_id = median_quartile_row_nums.gene_id;

        create temp table first_quartile_ith_values as
        select rpkm_row_numbers.gene_id, rpkm from rpkm_row_numbers, first_quartile_row_nums
        where rpkm_row_numbers.row_num = first_quartile_row_nums.ith_row
        and rpkm_row_numbers.gene_id = first_quartile_row_nums.gene_id;

        create temp table third_quartile_ith_values as
        select rpkm_row_numbers.gene_id, rpkm from rpkm_row_numbers, third_quartile_row_nums
        where rpkm_row_numbers.row_num = third_quartile_row_nums.ith_row
        and rpkm_row_numbers.gene_id = third_quartile_row_nums.gene_id;

        create temp table median_jth_values as
        select rpkm_row_numbers.gene_id, rpkm from rpkm_row_numbers, median_quartile_row_nums
        where rpkm_row_numbers.row_num = median_quartile_row_nums.jth_row
        and rpkm_row_numbers.gene_id = median_quartile_row_nums.gene_id;

        create temp table first_quartile_jth_values as
        select rpkm_row_numbers.gene_id, rpkm from rpkm_row_numbers, first_quartile_row_nums
        where rpkm_row_numbers.row_num = first_quartile_row_nums.jth_row
        and rpkm_row_numbers.gene_id = first_quartile_row_nums.gene_id;

        create temp table third_quartile_jth_values as
        select rpkm_row_numbers.gene_id, rpkm from rpkm_row_numbers, third_quartile_row_nums
        where rpkm_row_numbers.row_num = third_quartile_row_nums.jth_row
        and rpkm_row_numbers.gene_id = third_quartile_row_nums.gene_id;
    """
    )

    # calculate the kiqr, given the rpkm quartile values. uses midpoint interpolation
    conn.execute(
        """
        create temp table quartiles as
        select median_ith_values.gene_id,
        (median_ith_values.rpkm + median_jth_values.rpkm)::float/2 as q2,
        (first_quartile_ith_values.rpkm + first_quartile_jth_values.rpkm)::float/2 as q1,
        (third_quartile_ith_values.rpkm + third_quartile_jth_values.rpkm)::float/2 as q3
        from median_ith_values join median_jth_values using (gene_id)
        join first_quartile_ith_values using (gene_id)
        join first_quartile_jth_values using (gene_id)
        join third_quartile_ith_values using (gene_id)
        join third_quartile_jth_values using (gene_id);
    """
    )

    # create the temp table storing the successfully calculated iqrs
    input_rpkm = f'{filtered_input_rpkms}.rpkm::float'
    if log:
        input_rpkm = f'case when {filtered_input_rpkms}.rpkm::float > 0 then log({filtered_input_rpkms}.rpkm::float) else log({minval}) end'

    conn.execute(
        f"""
        create temp table {iqrs} as
        select {filtered_input_rpkms}.mapped_gene_id,
        {filtered_input_rpkms}.unique_mapped_gene_id_pair,
        (
            (({input_rpkm}) - quartiles.q2)
            /(quartiles.q3 - quartiles.q1)
        ) as kiqr
        from {filtered_input_rpkms}, quartiles
        where {filtered_input_rpkms}.mapped_gene_id = quartiles.gene_id
        and quartiles.q3 != quartiles.q1;
    """
    )

    # add null values to the existing temp table for rpkms where the iqr couldn't be calculated
    conn.execute(
        f"""
        insert into {iqrs}
        select {filtered_input_rpkms}.unique_mapped_gene_id_pair, {filtered_input_rpkms}.mapped_gene_id, null
        from {filtered_input_rpkms}, quartiles
        where {filtered_input_rpkms}.mapped_gene_id = quartiles.gene_id
        and quartiles.q3 = quartiles.q1;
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


def main():
    args = get_args()
    log = args.log
    import pdb

    pdb.set_trace()

    input_file = args.input_file
    matrix_id = args.matrix_id
    session_id = re.sub(r'[\s:.-]+', '_', str(datetime.datetime.now()))

    tr_url = get_url(args, test_refactor=True)
    tr_engine = create_engine(tr_url, echo=args.echo)
    conn = tr_engine.connect()

    print('----------------------------')
    print(f"""input file path: {input_file} \nmatrix id: {matrix_id}""")

    df = pd.read_csv(input_file)

    # don't use genes that appear multiple times in the input
    # (due to eg bad gene model conversion strategy)
    df['count'] = df.groupby(['gene_id'])['gene_id'].transform('count')
    df = df[df['count'] == 1]
    df = df[['gene_id', 'rpkm']].copy()

    raw_input_table = f'vdbem_{session_id}_input'
    conn.execute(f'drop table if exists {raw_input_table};')
    df_to_base_table(
        tablename=raw_input_table,
        hdfs_dir=args.hdfs_dir,
        scratch_dir=args.scratch_dir,
        conn=conn,
        df=df,
    )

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

    iqrs = f'vdbem_{session_id}_iqrs'
    calculate_iqrs(
        conn=conn,
        filtered_input_rpkms=filtered_input_rpkms,
        matrix_id=matrix_id,
        iqrs=iqrs,
        log=log,
    )

    percentiles = f'vdbem_{session_id}_percentiles'
    calculate_percentiles(
        conn=conn,
        filtered_input_rpkms=filtered_input_rpkms,
        matrix_id=matrix_id,
        percentiles=percentiles,
        session_id=session_id,
    )

    output_list = conn.execute(
        f"""
        select
        {mapped_gene_ids}.input_gene_id,
        {mapped_gene_ids}.mapped_gene_id,
        {mapped_gene_ids}.unique_mapped_gene_id_pair,
        {mapped_gene_ids}.rpkm,
        {percentiles}.percentile,
        {iqrs}.kiqr
        from {mapped_gene_ids}, {iqrs}, {percentiles}
        where {mapped_gene_ids}.unique_mapped_gene_id_pair = {iqrs}.unique_mapped_gene_id_pair
        and {mapped_gene_ids}.unique_mapped_gene_id_pair = {percentiles}.unique_mapped_gene_id_pair
        order by {mapped_gene_ids}.unique_mapped_gene_id_pair;
    """
    ).fetchall()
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
    input_filename = Path(input_file).stem
    logstr = ''
    if log:
        logstr = f'_logtype_minvals'
    output_filename = f'output_for_{matrix_id}_{input_filename}{logstr}.csv'
    output_df.to_csv(output_filename)

    print(f'output written to {output_filename}')
    print('----------------------------')

    conn.execute(f'drop table {raw_input_table};')


main()
