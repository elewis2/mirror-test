"""
Tests the script get_iqrs_and_percentiles.py by comparing its output on the TCGA COADREAD_T matrix
to the same operations performed on the data stored in /projects/expression_matrices/V9/MAIN_MATRICES/*.

Uses the input file test_input.csv, which is prepared from test pog data.

The functions get_iqr and get_percentile are responsible for providing the 'correct' values so their
correctness should be

 """

import subprocess
import pandas as pd
from scipy import stats
import glob
import numpy as np
import statistics

# The output of the script to get iqrs and percentiles is being compared to the output of these
# formulas. If these formulas are correct and the output of the script matches their output, the
# output of the script is correct.


# IQR FORMULA:
def get_iqr(val, series):
    if series.quantile(0.75) == series.quantile(0.25):
        return np.nan
    return (val - series.quantile(0.5)) / (series.quantile(0.75) - series.quantile(0.25))


# PERCENTILE FORMULA:
def get_percentile(val, series):
    if series.shape[0] == 0:
        return np.nan
    lessthan = series[series < val].shape[0]  # the count of elements in the series less than val
    equal = series[series == val].shape[0]  # the count of elements in the series equal to val
    return ((2 * lessthan + equal) / (2 * series.shape[0])) * 100


def main():
    df = pd.read_csv('output_for_test2_coadread_tumour_v9_test_input.csv')
    TEST_SUBSET = df.set_index('input_gene_id').copy()
    TEST_GENES = TEST_SUBSET['rpkm'].to_dict()
    TEST_IQR = TEST_SUBSET['kiqr'].to_dict()
    TEST_PERCENTILE = TEST_SUBSET['percentile'].to_dict()

    COMPARISON_PERCENTILE = {}
    COMPARISON_PERCENTILE_DIFF = {}
    COMPARISON_IQR = {}
    COMPARISON_IQR_DIFF = {}

    files = glob.glob('/projects/expression_matrices/V9/MAIN_MATRICES/*')

    def name_in_test_set(test_gene_names, name):
        for gene in test_gene_names:
            if gene in name:
                return True
        return False

    test_set = [
        name
        for name in files
        if name_in_test_set(list(TEST_GENES.keys()), name.split('MAIN_MATRICES/')[1])
    ]

    print(f'checking {len(test_set)} genes...')

    for item in test_set:
        current_index = test_set.index(item)
        if not (current_index % 1000):
            print(f'{current_index} genes checked...')

        ensid = item.split('MAIN_MATRICES/')[1].split('_')[1].split('.')[0]
        series = pd.read_csv(item, delimiter='\t')['COADREAD_T'].dropna()

        input_rpkm = TEST_GENES[ensid]

        iqr = get_iqr(input_rpkm, series)
        percentile = get_percentile(input_rpkm, series)

        COMPARISON_PERCENTILE[ensid] = percentile
        COMPARISON_PERCENTILE_DIFF[ensid] = abs(percentile - TEST_PERCENTILE[ensid])
        COMPARISON_IQR[ensid] = iqr
        COMPARISON_IQR_DIFF[ensid] = abs(iqr - TEST_IQR[ensid])

    comparison_percentile_df = pd.DataFrame.from_dict(
        COMPARISON_PERCENTILE_DIFF, orient='index', columns=['perc_diff']
    )
    comparison_iqr_df = pd.DataFrame.from_dict(
        COMPARISON_IQR_DIFF, orient='index', columns=['iqr_diff']
    )
    diffs = comparison_percentile_df.join(comparison_iqr_df, how='outer')
    diffs = diffs.join(
        pd.DataFrame.from_dict(COMPARISON_PERCENTILE, orient='index', columns=['correct_perc'])
    )
    diffs = diffs.join(
        pd.DataFrame.from_dict(TEST_PERCENTILE, orient='index', columns=['test_perc'])
    )
    diffs = diffs.join(
        pd.DataFrame.from_dict(COMPARISON_IQR, orient='index', columns=['correct_iqr'])
    )
    diffs = diffs.join(pd.DataFrame.from_dict(TEST_IQR, orient='index', columns=['test_iqr']))

    print(f"percentile max diff: {max(diffs['perc_diff'])}")
    print(f"percentile average diff: {statistics.mean(diffs['perc_diff'])}")
    print(f"iqr max diff: {max(diffs['iqr_diff'])}")
    print(f"iqr average diff: {statistics.mean(diffs['iqr_diff'])}")

    diffs.to_csv('test_output.csv')


main()
