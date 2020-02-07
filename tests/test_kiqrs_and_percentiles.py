import subprocess
import pandas as pd
import re
import datetime


def main():
    args = [
        'python3',
        '../get_kiqrs_and_percentiles.py',
        '--matrix-id',
        'test_coadread_tumour_v9',
        '--input-file',
        'v9_test_input.csv',
    ]

    subprocess.check_output(args=args)
    output_path = 'output_for_test_coadread_tumour_v9_v9_test_input.csv'
    df = pd.read_csv(output_path)
    df = df.set_index('input_gene_id')

    target = pd.read_csv('target_results.tsv', delimiter='\t')
    target = target.set_index('ID')

    df['target_kiqr'] = target['tcga_comp_COADREAD_kIQR']
    df['target_percentile'] = target['tcga_comp_COADREAD_percentile']
    df['kiqr_error'] = abs(df['target_kiqr'] - df['kiqr'])
    df['kiqr_percent_error'] = abs(df['kiqr_error'] / df['target_kiqr'])
    df['percentile_error'] = abs(100 * df['target_percentile'] - df['percentile'])

    mean_kiqr_error = df['kiqr_percent_error'].mean()
    mean_percentile_error = df['percentile_error'].mean()
    num_major_kiqr_errors = df[df['kiqr_percent_error'] > 0.001].shape[0]
    num_major_percentile_errors = df[df['percentile_error'] > 0.001].shape[0]

    print(f'mean kiqr error: {mean_kiqr_error}')
    print(f'mean percentile error: {mean_percentile_error}')
    print(f'num major kiqr errors: {num_major_kiqr_errors}')
    print(f'num major percentile errors: {num_major_percentile_errors}')

    session_id = re.sub(r'[\s:.-]+', '_', str(datetime.datetime.now()))

    output_path = f'test_output_{session_id}.csv'
    print(f'results output to {output_path}')
    df.to_csv(output_path)


main()
