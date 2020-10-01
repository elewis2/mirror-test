import datetime
import os
import re
import subprocess

import pandas as pd
import pytest
import tempfile

from .conftest import TEST_MATRIX_ID


pytestmark = pytest.mark.skipif(True, reason='not updated for current deployment')


class TestKiqrsAndPercentiles:
    def test_kiqrs_and_percentiles(self, engine, hdfs_dir):

        conn = engine.connect()

        session_id = re.sub(r'[\s:.-]+', '_', str(datetime.datetime.now()))
        TEST_FILEPATH = os.path.join(os.path.dirname(__file__), 'v9_test_input.csv')
        df = pd.read_csv(TEST_FILEPATH)

        import pdb

        pdb.set_trace()

        with tempfile.TemporaryDirectory() as scratch_dir:
            df = do_calculations_on_dataframe(
                conn,
                session_id=session_id,
                matrix_id=TEST_MATRIX_ID,
                df=df,
                hdfs_dir=hdfs_dir,
                scratch_dir=scratch_dir,
            )

        # don't bother looking at gene ids that might not have mapped correctly
        df = df.drop_duplicates(subset=['input_gene_id'])
        df = df.drop_duplicates(subset=['mapped_gene_id'])
        gene_ids_with_problems = ['ENSG00000015568', 'ENSG00000184110', 'ENSG00000187510']
        df = df[~df['input_gene_id'].apply(lambda x: x in gene_ids_with_problems)]

        df = df.set_index('input_gene_id')

        target = pd.read_csv('tests/target_results.tsv', delimiter='\t')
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

        assert mean_kiqr_error < 0.00001
        assert mean_percentile_error < 0.00001
        assert num_major_kiqr_errors < 6
        assert num_major_percentile_errors < 6
