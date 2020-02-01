"""
Tests the script get_iqrs_and_percentiles.py by comparing its output on the TCGA COADREAD_T matrix
to the same operations performed on the data stored in /projects/expression_matrices/V9/MAIN_MATRICES/*.

Uses the input file test_input.csv, which is prepared from test pog data.

The functions get_iqr and get_percentile are taken to be correct, so these formulas should be
carefully reviewed.

 """
import pandas as pd
import glob
import numpy as np
import statistics

from scipy import stats

# The output of the script to get iqrs and percentiles is being compared to the output of the
# IQR and PERCENTILE formulas.
#
# Since their output is taken to be correct, these formulas should be carefully reviewed.


# IQR FORMULA:
def get_iqr(val, series, interpolation='linear'):
    """ Gets the kiqr of a value in a series.

    Args:
        val (float): the input value to get the kiqr of
        series (pd.Series): a pandas series of floats

    Returns:
        (float): the kiqr for val in series
     """
    if series.quantile(0.75, interpolation=interpolation) == series.quantile(
        0.25, interpolation=interpolation
    ):
        return np.nan
    return (val - series.quantile(0.5, interpolation=interpolation)) / (
        series.quantile(0.75, interpolation=interpolation)
        - series.quantile(0.25, interpolation=interpolation)
    )


# PERCENTILE FORMULA:
def get_percentile(val, series):
    """ Gets the percentile of val in series. Uses 'median' strategy.

    Args:
        val (float): the input value to get the percentile of
        series (pd.Series): a pandas series of floats

    Returns:
        (float): the percentile for val in series

     """
    if series.shape[0] == 0:
        return np.nan

    return stats.percentileofscore(series, val)


def main():

    # TODO: make fresh from matrix id and input filename
    df = pd.read_csv('output_for_test2_coadread_tumour_v9_test_input.csv')
    TEST_SUBSET = df.set_index('input_gene_id').copy()
    TEST_INPUTS = TEST_SUBSET['rpkm'].to_dict()
    TEST_IQR = TEST_SUBSET['kiqr'].to_dict()
    TEST_PERCENTILE = TEST_SUBSET['percentile'].to_dict()

    COMPARISON_PERCENTILE = {}
    COMPARISON_PERCENTILE_DIFF = {}
    COMPARISON_IQR = {}
    COMPARISON_IQR_DIFF = {}

    files = glob.glob('/projects/expression_matrices/V9/MAIN_MATRICES/*')

    test_gene_names = list(TEST_INPUTS.keys())

    def name_in_test_set(name):
        """
        Check if any of any member of an input string list is contained in a reference string.

        Args:
            name (str): a string that might contain one of the elements in test_gene_names
         """
        for gene in test_gene_names:
            if gene in name:
                return True
        return False

    test_set = [name for name in files if name_in_test_set(name.split('MAIN_MATRICES/')[1])]

    print(f'checking {len(test_set)} genes...')

    for item in test_set:
        current_index = test_set.index(item)
        if not (current_index % 1000):
            print(f'{current_index} genes checked...')

        ensg_id = item.split('MAIN_MATRICES/')[1].split('_')[1].split('.')[0]
        series = pd.read_csv(item, delimiter='\t')['COADREAD_T'].dropna()

        val = TEST_INPUTS[ensg_id]

        iqr = get_iqr(val, series)
        percentile = get_percentile(val, series)

        COMPARISON_PERCENTILE[ensg_id] = percentile
        COMPARISON_PERCENTILE_DIFF[ensg_id] = abs(percentile - TEST_PERCENTILE[ensg_id])
        COMPARISON_IQR[ensg_id] = iqr
        COMPARISON_IQR_DIFF[ensg_id] = abs(iqr - TEST_IQR[ensg_id])

    diffs = pd.DataFrame.from_dict(
        COMPARISON_PERCENTILE_DIFF, orient='index', columns=['perc_diff']
    )
    diffs['iqr_diff'] = pd.Series(COMPARISON_IQR_DIFF)
    diffs['correct_perc'] = pd.Series(COMPARISON_PERCENTILE)
    diffs['test_perc'] = pd.Series(TEST_PERCENTILE)
    diffs['correct_iqr'] = pd.Series(COMPARISON_IQR)
    diffs['test_iqr'] = pd.Series(TEST_IQR)

    def safe_iqr_diff_percentile(row):
        if pd.isna(row.iqr_diff) or pd.isna(row.correct_iqr):
            return np.nan
        else:
            return row.iqr_diff / row.correct_iqr

    diffs['iqr_percent_diff'] = diffs.apply(safe_iqr_diff_percentile, axis=1)

    print(f"percentile max diff: {max(diffs['perc_diff'].dropna())}")
    print(f"percentile average diff: {statistics.mean(diffs['perc_diff'].dropna())}")
    print(f"iqr max diff: {max(diffs['iqr_diff'].dropna())}")
    print(f"iqr average diff: {statistics.mean(diffs['iqr_diff'].dropna())}")
    print(f"iqr max percent diff: {max(diffs['iqr_percent_diff'].dropna())}")
    print(f"iqr average percent diff: {statistics.mean(diffs['iqr_percent_diff'].dropna())}")

    diffs.to_csv('test_output.csv')


main()
