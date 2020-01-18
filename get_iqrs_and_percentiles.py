import argparse
import datetime
from sqlalchemy import create_engine
import pandas as pd

from vardb_schema.tools.parsers import add_hawq_connection_args
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrixGenes,
    ExpressionMatrixCoverageValues,
    ExpressionMatrixRpkmQuartiles,
)
from vardb_schema.tables.gene_models import GeneCrossReference
from vardb_schema.tools.load_tools import df_to_base_table, full_name


def get_parser():
    """
    Gets the arg parser and adds the args needed.

    Returns:
        (argparse.ArgumentParser): parser of args for connecting to hawq evaluating one input file
     """
    parser = argparse.ArgumentParser(
        description='Gets command line args for connecting to db and options for running this microservice'
    )
    parser = add_hawq_connection_args(parser)
    parser.add_argument(
        '--matrix-id', help='The id in vardb of the expression matrix', required=True
    )
    parser.add_argument(
        '--input-file', help='The list of gene ids and rpkms to compare', required=True
    )
    return parser


def sql_to_calculate_iqrs(input_filtered, matrix_id, iqrs):
    """
    Generates sql to calculate iqrs. Adds rows with 'null' for iqr value if
    iqr can't be calculated due to divide-by-zero error.

    Args:
        input_filtered (str): the name of the table containing the input rpkms
        matrix_id (str): the id of the matrix, used to restrict search
        iqrs (str): the name of the temp table that will be created to store the iqrs

    Returns:
        (str): sql to generate the table containing the iqrs
    """
    matrix_quartiles = full_name(ExpressionMatrixRpkmQuartiles)
    return f"""create temp table {iqrs} as
        select {input_filtered}.gene_id,
        (
            ({input_filtered}.rpkm::float - {matrix_quartiles}.rpkm_q2)
            /({matrix_quartiles}.rpkm_q3 - {matrix_quartiles}.rpkm_q1)
        ) as kiqr
        from {input_filtered}, {matrix_quartiles}
        where {input_filtered}.gene_id = {matrix_quartiles}.gene_id
        and {matrix_quartiles}.matrix_id = '{matrix_id}'
        and {matrix_quartiles}.rpkm_q3 != {matrix_quartiles}.rpkm_q1;

        insert into {iqrs}
        select {input_filtered}.gene_id, null
        from {input_filtered}, {matrix_quartiles}
        where {input_filtered}.gene_id = {matrix_quartiles}.gene_id
        and {matrix_quartiles}.matrix_id = '{matrix_id}'
        and {matrix_quartiles}.rpkm_q3 = {matrix_quartiles}.rpkm_q1;"""


def sql_to_calculate_percentiles(input_filtered, matrix_id, percentiles):
    """
    Generates sql to calculate percentiles.

    Args:
        input_filtered (str): the name of the table containing the input rpkms
        matrix_coverage_values (str): the name of the table containing rpkms for this matrix
        matrix_id (str): the id of the matrix, used to restrict search of the matrix_coverage_values
        percentiles (str): the name of the temp table that will be created to store the percentiles

    Returns:
        (str): sql to generate the table containing the percentiles

    """

    matrix_coverage_values = full_name(ExpressionMatrixCoverageValues)

    # sql to do all the rpkm comparisons to mark which values are equal to and lower
    # than the input values
    result = f"""create temp table {input_filtered}_comparisons as
        select {input_filtered}.gene_id,
        {input_filtered}.rpkm = {matrix_coverage_values}.rpkm as matrix_rpkm_equal,
        {input_filtered}.rpkm > {matrix_coverage_values}.rpkm as matrix_rpkm_lower
        from {input_filtered}, {matrix_coverage_values}
        where {input_filtered}.gene_id = {matrix_coverage_values}.gene_id
        and {matrix_coverage_values}.matrix_id = '{matrix_id}';"""

    # sql to count how many rpkms are equal to the input rpkm and how many are lower
    result += f"""
        create temp table {input_filtered}_comparison_counts as
        select gene_id,
        count(gene_id) as num_records,
        sum(matrix_rpkm_equal::int) as num_equal,
        sum(matrix_rpkm_lower::int) as num_lower
        from {input_filtered}_comparisons group by gene_id;"""

    # sql to do the percentile calculation using the above results
    result += f"""
        create temp table {percentiles} as
        select gene_id,
        (
            (num_lower::float*2 + num_equal::float)
            / (num_records::float*2)
        )*100 as percentile
        from {input_filtered}_comparison_counts;"""

    return result


def main():
    args = get_parser().parse_args()

    input_file = args.input_file
    matrix_id = args.matrix_id
    session_id = ''.join(str(datetime.datetime.now().timestamp()).split('.'))

    input_table = f'vdbem_{session_id}_input'
    input_mapped_gene_ids = f"{input_table}_mapped_gene_ids"
    input_filtered = f'vdbem_{session_id}_input_filtered'
    iqrs = f'vdbem_{session_id}_iqrs'
    percentiles = f'vdbem_{session_id}_percentiles'

    tr_url = get_url(args, test_refactor=True)
    tr_engine = create_engine(tr_url, echo=args.echo)
    conn = tr_engine.connect()

    print('----------------------------')
    print(f"""input file path: {input_file} \nmatrix id: {matrix_id}""")

    df = pd.read_csv(input_file)

    # don't use genes that appear multiple times (due to eg bad gene model conversion strategy)
    # TODO: improve handling of this problem
    df['count'] = df.groupby(['gene_id'])['gene_id'].transform('count')
    df = df[df['count'] == 1]
    df = df[['gene_id', 'rpkm']].copy()

    conn.execute(f'drop table if exists {input_table};')

    df_to_base_table(
        tablename=input_table,
        hdfs_dir=args.hdfs_dir,
        scratch_dir=args.scratch_dir,
        conn=conn,
        df=df,
    )

    # get the names used in the tcga data corresponding to the ens names in the input file
    conn.execute(
        f"""
        create temp table {input_mapped_gene_ids} as
        select {input_table}.gene_id as input_gene_id,
        {full_name(GeneCrossReference)}.to_gene_id as gene_id,
        {input_table}.rpkm
        from {input_table}, {full_name(GeneCrossReference)}
        where {input_table}.gene_id = {full_name(GeneCrossReference)}.from_gene_id;
    """
    )

    # create a filtered version of the input gene list containing only the
    # genes included in the matrix definition
    conn.execute(
        f"""create temp table {input_filtered} as
        select {input_mapped_gene_ids}.gene_id, {input_mapped_gene_ids}.rpkm
        from {input_mapped_gene_ids}, {full_name(ExpressionMatrixGenes)}
        where {input_mapped_gene_ids}.gene_id = {full_name(ExpressionMatrixGenes)}.gene_id
        and {full_name(ExpressionMatrixGenes)}.matrix_id = '{matrix_id}';"""
    )

    conn.execute(
        sql_to_calculate_iqrs(input_filtered=input_filtered, matrix_id=matrix_id, iqrs=iqrs)
    )

    conn.execute(
        sql_to_calculate_percentiles(
            input_filtered=input_filtered, matrix_id=matrix_id, percentiles=percentiles
        )
    )

    output_list = conn.execute(
        f"""select
        {input_mapped_gene_ids}.input_gene_id,
        {input_mapped_gene_ids}.gene_id,
        {input_mapped_gene_ids}.rpkm,
        {percentiles}.percentile,
        {iqrs}.kiqr
        from {input_mapped_gene_ids}
        join {iqrs} using (gene_id)
        join {percentiles} using (gene_id);"""
    ).fetchall()
    output_df = pd.DataFrame(output_list, columns=['gene_id', 'iqr', 'percentile'])
    output_filename = f'output_for_{matrix_id}_{input_file}'
    output_df.to_csv(output_filename)

    print(f'output written to {output_filename}')
    print('----------------------------')

    conn.execute(f'drop table {input_table};')


main()
