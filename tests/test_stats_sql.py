"""
Tests sql from stats_sql.py.
 """
import pytest
import math
import pandas as pd
from scipy.stats import spearmanr, percentileofscore
from sqlalchemy import text
from vardb_expression_api import db
from vardb_expression_api.db.stats_sql import (
    CALCULATE_KIQRS,
    CALCULATE_PERCENTILES,
    CALCULATE_ZSCORES,
    CALCULATE_SPEARMAN_CORRELATION,
    CALCULATE_NORMALIZED_ZSCORES,
)
from vardb_expression_api.db.stats import (
    get_all_stats,
    calculate_normalized_log2_minval_zscores,
    calculate_normalized_log2_no_zeroes_zscores,
)
from vardb_schema.tools.connection_tools import get_session_id


@pytest.fixture()
def session_id():
    s_id = get_session_id()
    return f'stats_sql_test_{s_id}'


@pytest.fixture()
def matrix_expvals(session_id):
    return f'{session_id}_matrix_expvals'


@pytest.fixture()
def matrix_quartiles(session_id):
    return f'{session_id}_matrix_quartiles'


@pytest.fixture()
def matrix_genefuncs(session_id):
    return f'{session_id}_matrix_genefuncs'


@pytest.fixture()
def matrix_genestats(session_id):
    return f'{session_id}_matrix_genestats'


@pytest.fixture()
def stats_conn(test_app, matrix_expvals, matrix_quartiles, matrix_genefuncs, matrix_genestats):
    with test_app.test_client() as client:
        data = {
            "username": "vardb2_testuser_vardb_only",
            "password": "test",
        }
        # sets up the app context and initializes the db
        result = client.post('token', json=data)

        with db.Conn() as conn:

            conn.execute(
                f"""
                create temp table {matrix_expvals}
                (
                    matrix_id text,
                    gene_id text,
                    expression_value float,
                    analysis_id text
                );
            """
            )
            conn.execute(
                f"""
                create temp table {matrix_quartiles}
                (
                    matrix_id text,
                    gene_id text,
                    expression_value_q1 float,
                    expression_value_q2 float,
                    expression_value_q3 float
                );
            """
            )
            conn.execute(
                f"""
                create temp table {matrix_genefuncs}
                (
                    matrix_id text,
                    gene_id text,
                    expression_value_avg float,
                    expression_value_stddev float
                );
            """
            )

            conn.execute(
                f"""
                create temp table {matrix_genestats}
                (
                    matrix_id text,
                    gene_id text,
                    stat_type text,
                    stat_value float
                );
            """
            )

            yield conn


class TestKiqrSql:
    def test_kiqr_sql_runs_without_error(self, session_id, stats_conn, matrix_quartiles):
        test_id = '_kiqr'
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', 2),
                ('B,B1','B',2.0 ),
                ('C,C','C', 3.0);
            insert into {matrix_quartiles} values
                ('{matrix_id}', 'A', 3, 5, 7),
                ('{matrix_id}', 'B', 1, 1, 1),
                ('{matrix_id}', 'C', 0, 0, 0);
        """
        )
        results = stats_conn.execute(
            text(
                CALCULATE_KIQRS.format(
                    input_expvals=input_expvals, matrix_quartiles=matrix_quartiles
                )
            ),
            matrix_id=matrix_id,
        ).fetchall()
        assert len(results) == 3
        df = pd.DataFrame(results, columns=results[0].keys())

        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'kiqr']

        # check expected null results (since thirdq-firstq is 0) are actually null
        assert pd.isnull(df[df.unique_mapped_gene_id_pair == 'C,C'].iloc[0].kiqr)
        assert pd.isnull(df[df.unique_mapped_gene_id_pair == 'B,B1'].iloc[0].kiqr)

        # check non-null results are correct
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].kiqr == -0.75


class TestZScoreSql:
    def test_zscore_sql_runs_without_error(self, session_id, stats_conn, matrix_genefuncs):
        test_id = '_zs'
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', 4.0),
                ('B,B1','B',2.0 ),
                ('C,C','C', 3.0);
            insert into {matrix_genefuncs} values
                ('{matrix_id}', 'A', 5, 10),
                ('{matrix_id}', 'B', 1, 5),
                ('{matrix_id}', 'C', 2, 0);

        """
        )
        results = stats_conn.execute(
            text(
                CALCULATE_ZSCORES.format(
                    input_expvals=input_expvals, matrix_genefuncs=matrix_genefuncs
                )
            ),
            matrix_id=matrix_id,
        ).fetchall()

        assert len(results) == 3
        df = pd.DataFrame(results, columns=results[0].keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'zscore']

        # check expected null result (since stddev is 0) is actually null
        assert pd.isnull(df[df.unique_mapped_gene_id_pair == 'C,C'].iloc[0].zscore)

        # check non-null results are correct
        assert df[df.unique_mapped_gene_id_pair == 'B,B1'].iloc[0].zscore == 0.2
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore == -0.1


class TestZScoreOnLog2WithMinvalsSql:
    # note - testing the function that calls the sql here instead of the raw sql, because
    # some sql is added by the function (ie, the expression to get the log of the input value
    # and the values of stat_type to use to get the right avg and stdev)
    def test_minvals_zscore_sql_runs_without_error(self, session_id, stats_conn, matrix_genestats):
        test_id = '_zs_minval'
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', 4.0),
                ('B,B1','B',0 ),
                ('C,C','C', 3.0);
            insert into {matrix_genestats} values
                ('{matrix_id}', 'A', 'log2_with_minval_avg', 1),
                ('{matrix_id}', 'A', 'log2_with_minval_stdev_ddof1', 3),
                ('{matrix_id}', 'B', 'log2_with_minval_avg', 2),
                ('{matrix_id}', 'B', 'log2_with_minval_stdev_ddof1', 4),
                ('{matrix_id}', 'C', 'log2_with_minval_avg', 5),
                ('{matrix_id}', 'C', 'log2_with_minval_stdev_ddof1', 0);
        """
        )

        df = calculate_normalized_log2_minval_zscores(
            stats_conn,
            input_vals=input_expvals,
            matrix_id=matrix_id,
            matrix_genestats=matrix_genestats,
        )
        assert df.shape[0] == 3

        assert [col for col in df.columns] == [
            'unique_mapped_gene_id_pair',
            'zscore_on_log2_with_minval',
        ]

        # check expected null result (since stddev is 0) is actually null
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'C,C'].iloc[0].zscore_on_log2_with_minval
        )

        # check non-null results are correct
        expected_b = (math.log(0 + 0.001, 2) - 2.0) / 4.0
        assert round(
            df[df.unique_mapped_gene_id_pair == 'B,B1'].iloc[0].zscore_on_log2_with_minval, 8
        ) == round(expected_b, 8)

        expected_a = (math.log(4 + 0.001, 2) - 1.0) / 3.0
        assert round(
            df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_minval, 8
        ) == round(expected_a, 8)


class TestZScoreOnLog2WithNoZeroesSql:
    def test_no_zeroes_zscore_sql_runs_without_error(
        self, session_id, stats_conn, matrix_genestats
    ):
        test_id = '_zs_no_zeroes'
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', 4.0),
                ('B,B1','B',0 ),
                ('C,C','C', 3.0);
            insert into {matrix_genestats} values
                ('{matrix_id}', 'A', 'log2_with_no_zeroes_avg', 1),
                ('{matrix_id}', 'A', 'log2_with_no_zeroes_stdev_ddof1', 3),
                ('{matrix_id}', 'B', 'log2_with_no_zeroes_avg', 2),
                ('{matrix_id}', 'B', 'log2_with_no_zeroes_stdev_ddof1', 4),
                ('{matrix_id}', 'C', 'log2_with_no_zeroes_avg', 5),
                ('{matrix_id}', 'C', 'log2_with_no_zeroes_stdev_ddof1', 0);

        """
        )
        df = calculate_normalized_log2_no_zeroes_zscores(
            stats_conn,
            input_vals=input_expvals,
            matrix_id=matrix_id,
            matrix_genestats=matrix_genestats,
        )

        assert [col for col in df.columns] == [
            'unique_mapped_gene_id_pair',
            'zscore_on_log2_with_no_zeroes',
        ]

        # check expected null result (since stddev is 0) is actually null
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'C,C'].iloc[0].zscore_on_log2_with_no_zeroes
        )
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'B,B1'].iloc[0].zscore_on_log2_with_no_zeroes
        )

        # check non-null results are correct
        expected_a = (math.log(4.0, 2) - 1.0) / 3.0
        assert round(
            df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_no_zeroes, 8
        ) == round(expected_a, 8)


class TestPercentileSql:
    def test_sql_runs_without_error(self, session_id, stats_conn, matrix_expvals):
        test_id = '_perc'
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', 5.0),
                ('B,B1','B',5.0 ),
                ('C,C','C', 89.3);
            insert into {matrix_expvals} values
                ('{matrix_id}', 'A', 1),
                ('{matrix_id}', 'A', 2),
                ('{matrix_id}', 'A', 3),
                ('{matrix_id}', 'A', 4),
                ('{matrix_id}', 'A', 5),

                ('{matrix_id}', 'B', 1),
                ('{matrix_id}', 'B', 2),
                ('{matrix_id}', 'B', 3),
                ('{matrix_id}', 'B', 6),
                ('{matrix_id}', 'B', 3),

                ('{matrix_id}', 'C', 16.6),
                ('{matrix_id}', 'C', 99.5),
                ('{matrix_id}', 'C', 233.2),
                ('{matrix_id}', 'C', 42.42),
                ('{matrix_id}', 'C', 151);
        """
        )
        results = stats_conn.execute(
            text(
                CALCULATE_PERCENTILES.format(
                    input_expvals=input_expvals, matrix_expvals=matrix_expvals
                )
            ),
            matrix_id=matrix_id,
        ).fetchall()
        assert len(results) == 3
        df = pd.DataFrame(results, columns=results[0].keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'percentile']

        expected_a_perc = percentileofscore([1, 2, 3, 4, 5], 5.0, kind='mean')
        expected_b_perc = percentileofscore([1, 2, 3, 6, 3], 5.0, kind='mean')
        expected_c_perc = percentileofscore([16.6, 99.5, 233.2, 42.42, 151], 89.3, kind='mean')

        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].percentile == expected_a_perc
        assert df[df.unique_mapped_gene_id_pair == 'B,B1'].iloc[0].percentile == expected_b_perc
        assert df[df.unique_mapped_gene_id_pair == 'C,C'].iloc[0].percentile == expected_c_perc


class TestGetAllStats:
    def test_sql_runs_without_error(
        self,
        session_id,
        stats_conn,
        matrix_quartiles,
        matrix_expvals,
        matrix_genefuncs,
        matrix_genestats,
    ):
        test_id = '_all'
        matrix_id = f'test{test_id}_matrix'
        input_expvals = f'test{test_id}_inputs_{session_id}'
        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                input_gene_id text,
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A','A,A','A', 1.0),
                ('B1','B,B1','B', 2.0),
                ('C','C,C','C', 3.0),
                ('D','D,D','D', 3.0),
                ('E','E,E','E', 0.0);
            insert into {matrix_quartiles} values
                ('{matrix_id}', 'A', 1, 2, 3),
                ('{matrix_id}', 'B', 1, 1, 1),
                ('{matrix_id}', 'C', 0, 0, 0);
            insert into {matrix_expvals} values
                ('{matrix_id}', 'A', 1),
                ('{matrix_id}', 'A', 2),
                ('{matrix_id}', 'A', 3),
                ('{matrix_id}', 'A', 4),
                ('{matrix_id}', 'A', 5),
                ('{matrix_id}', 'B', 1),
                ('{matrix_id}', 'B', 2),
                ('{matrix_id}', 'B', 3),
                ('{matrix_id}', 'C', 3),
                ('{matrix_id}', 'C', 2),
                ('{matrix_id}', 'C', 1);
            insert into {matrix_genefuncs} values
                ('{matrix_id}', 'A', 3, 2),
                ('{matrix_id}', 'B', 2, 0),
                ('{matrix_id}', 'D', 4, 5);
            insert into {matrix_genestats} values
                ('{matrix_id}', 'A', 'log2_with_minval_avg', 2),
                ('{matrix_id}', 'A', 'log2_with_minval_stdev_ddof1', 3),
                ('{matrix_id}', 'A', 'log2_with_no_zeroes_avg', 5),
                ('{matrix_id}', 'A', 'log2_with_no_zeroes_stdev_ddof1', 7),
                ('{matrix_id}', 'B', 'log2_with_minval_avg', 3),
                ('{matrix_id}', 'B', 'log2_with_minval_stdev_ddof1', 4),
                ('{matrix_id}', 'B', 'log2_with_no_zeroes_avg', 6),
                ('{matrix_id}', 'B', 'log2_with_no_zeroes_stdev_ddof1', 8),
                ('{matrix_id}', 'D', 'log2_with_minval_avg', 1),
                ('{matrix_id}', 'D', 'log2_with_minval_stdev_ddof1', 0),
                ('{matrix_id}', 'D', 'log2_with_no_zeroes_avg', 5),
                ('{matrix_id}', 'D', 'log2_with_no_zeroes_stdev_ddof1', 0),
                ('{matrix_id}', 'E', 'log2_with_minval_avg', 2),
                ('{matrix_id}', 'E', 'log2_with_minval_stdev_ddof1', 3),
                ('{matrix_id}', 'E', 'log2_with_no_zeroes_avg', 5),
                ('{matrix_id}', 'E', 'log2_with_no_zeroes_stdev_ddof1', 7); """
        )
        df = get_all_stats(
            conn=stats_conn,
            matrix_id=matrix_id,
            input_vals=input_expvals,
            matrix_expvals=matrix_expvals,
            matrix_quartiles=matrix_quartiles,
            matrix_genefuncs=matrix_genefuncs,
            matrix_genestats=matrix_genestats,
        )

        assert df.shape[0] == 5
        expected_columns = [
            'input_gene_id',
            'mapped_gene_id',
            'unique_mapped_gene_id_pair',
            'expression_value',
            'kiqr',
            'percentile',
            'zscore',
            'zscore_on_log2_with_no_zeroes',
            'zscore_on_log2_with_minval',
        ]
        assert [col in expected_columns for col in df.columns]
        assert [col in df.columns for col in expected_columns]

        # check that all values expected to be null, are null
        assert df[df.mapped_gene_id == 'A'].iloc[0].kiqr == -0.5
        assert pd.isnull(df[df.mapped_gene_id == 'B'].iloc[0].kiqr)
        assert pd.isnull(df[df.mapped_gene_id == 'C'].iloc[0].kiqr)
        assert pd.isnull(df[df.mapped_gene_id == 'D'].iloc[0].kiqr)

        assert df[df.mapped_gene_id == 'A'].iloc[0].percentile == 10
        assert df[df.mapped_gene_id == 'B'].iloc[0].percentile == 50
        assert round(df[df.mapped_gene_id == 'C'].iloc[0].percentile, 2) == 83.33
        assert pd.isnull(df[df.mapped_gene_id == 'D'].iloc[0].percentile)

        assert df[df.mapped_gene_id == 'A'].iloc[0].zscore == -1.0
        assert pd.isnull(df[df.mapped_gene_id == 'B'].iloc[0].zscore)
        assert pd.isnull(df[df.mapped_gene_id == 'C'].iloc[0].zscore)
        assert df[df.mapped_gene_id == 'D'].iloc[0].zscore == -0.2

        mv_expected_a = round((math.log(1 + 0.001, 2) - 2) / 3, 8)
        mv_expected_b = round((math.log(2 + 0.001, 2) - 3) / 4, 8)
        mv_expected_e = round((math.log(0 + 0.001, 2) - 2) / 3, 8)
        assert (
            round(df[df.mapped_gene_id == 'A'].iloc[0].zscore_on_log2_with_minval, 8)
            == mv_expected_a
        )
        assert (
            round(df[df.mapped_gene_id == 'B'].iloc[0].zscore_on_log2_with_minval, 8)
            == mv_expected_b
        )
        assert pd.isnull(df[df.mapped_gene_id == 'C'].iloc[0].zscore_on_log2_with_minval)
        assert pd.isnull(df[df.mapped_gene_id == 'D'].iloc[0].zscore_on_log2_with_minval)
        assert (
            round(df[df.mapped_gene_id == 'E'].iloc[0].zscore_on_log2_with_minval, 8)
            == mv_expected_e
        )

        nz_expected_a = round((math.log(1, 2) - 5) / 7, 8)
        nz_expected_b = round((math.log(2, 2) - 6) / 8, 8)
        assert (
            round(df[df.mapped_gene_id == 'A'].iloc[0].zscore_on_log2_with_no_zeroes, 8)
            == nz_expected_a
        )
        assert (
            round(df[df.mapped_gene_id == 'B'].iloc[0].zscore_on_log2_with_no_zeroes, 8)
            == nz_expected_b
        )
        assert pd.isnull(df[df.mapped_gene_id == 'C'].iloc[0].zscore_on_log2_with_no_zeroes)
        assert pd.isnull(df[df.mapped_gene_id == 'D'].iloc[0].zscore_on_log2_with_no_zeroes)
        assert pd.isnull(df[df.mapped_gene_id == 'E'].iloc[0].zscore_on_log2_with_no_zeroes)


# be aware that the spearman correlation tests
# use the order of the elements of these arrays.
# changing the order of the elements will make the tests fail

SPEARMAN_INPUT_EXPVALS = [5.6, 7.5, 4.5, 7.1, 6.1, 6.4, 5.8, 8.0, 7.6, 6.1]

SPEARMAN_ANALYSIS_1_EXPVALS = [6.6, 7.0, 4.0, 6.0, 6.5, 5.6, 5.9, 7.7, 6.7, 6.3, 6.2, 5.2]
SPEARMAN_ANALYSIS_2_EXPVALS = [2, 8, 1, 7, 4.5, 6, 3, 10, 9, 4.5, 11, 12]
SPEARMAN_ANALYSIS_3_EXPVALS = [6.0, 5.6, 7.7, 6.6, 6.3, 7.0, 6.7, 4.0, 5.9, 6.5, 6.2, 5.2]

SPEARMAN_ANALYSIS_DATA = {
    'analysis_1': SPEARMAN_ANALYSIS_1_EXPVALS,
    'analysis_2': SPEARMAN_ANALYSIS_2_EXPVALS,
    'analysis_3': SPEARMAN_ANALYSIS_3_EXPVALS,
}


@pytest.fixture()
def spearman_calcs_df(session_id, stats_conn, matrix_expvals):
    test_id = 'sc'
    input_expvals = f'test_{test_id}_data_{session_id}'
    matrix_id = f'test_{test_id}_matrix'

    stats_conn.execute(
        f"""
        create temp table {input_expvals} (
            unique_mapped_gene_id_pair text,
            mapped_gene_id text,
            expression_value float
            );
            """
    )

    for val in range(0, len(SPEARMAN_INPUT_EXPVALS)):
        stats_conn.execute(
            f"""
        insert into {input_expvals} (unique_mapped_gene_id_pair, mapped_gene_id, expression_value)
            values
            ('gene_{val},gene_{val}','gene_{val}', {SPEARMAN_INPUT_EXPVALS[val]});
        """
        )
    for analysis_id in SPEARMAN_ANALYSIS_DATA.keys():
        analysis = SPEARMAN_ANALYSIS_DATA[analysis_id]
        for val in range(0, len(analysis)):
            stats_conn.execute(
                f"""
            insert into {matrix_expvals} (matrix_id, gene_id, expression_value, analysis_id) values
                ('{matrix_id}', 'gene_{val}', {analysis[val]}, '{analysis_id}');
                """
            )
    results = stats_conn.execute(
        text(
            CALCULATE_SPEARMAN_CORRELATION.format(
                input_expvals=input_expvals, matrix_expvals=matrix_expvals
            )
        ),
        matrix_id=matrix_id,
    )
    df = pd.DataFrame(results.fetchall(), columns=results.keys())
    return df


class TestSpearmanSql:
    def test_sql_runs_without_error(self, spearman_calcs_df):
        assert spearman_calcs_df.shape[0] > 0
        assert [col for col in spearman_calcs_df.columns] == ['analysis_id', 'sc']

    def test_positive_corr(self, spearman_calcs_df):
        """
        for 'analysis_1',
        the calculation is expected to be equivalent to:
        >>> x = [5.6,7.5,4.5,7.1,6.1,6.4,5.8,8.0,7.6,6.1]
        >>> y = [6.6,7.0,4.0,6.0,6.5,5.6,5.9,7.7,6.7,6.3]
        >>> scipy.stats.spearmanr(x,y)
        SpearmanrResult(correlation=0.6686960980480711, pvalue=0.034509541651785346)
        (genes 'K' and 'L' are expected not to be used in the calculation)
        """
        x = SPEARMAN_INPUT_EXPVALS
        y = SPEARMAN_ANALYSIS_1_EXPVALS[0:10]
        # use [0:10] because there are only ten values in SPEARMAN_INPUT_EXPVALS,
        # and we expect the extra values in the analysis to be ignored
        expected = round(spearmanr(x, y).correlation, 2)
        assert expected == 0.67
        df = spearman_calcs_df
        assert round(df[df.analysis_id.str.contains('analysis_1')].iloc[0]['sc'], 2) == expected

    def test_corr_equals_one(self, spearman_calcs_df):
        """
        for 'analysis_2',
        the calculation is expected to be equivalent to:
        >>> x = [5.6,7.5,4.5,7.1,6.1,6.4,5.8,8.0,7.6,6.1]
        >>> y = [2,8,1,7,4.5,6,3,10,9,4.5] # same rank order as x
        >>> scipy.stats.spearmanr(x,y)
        SpearmanrResult(correlation=1.0, pvalue=0.0)
        (genes 'K' and 'L' are expected not to be used in the calculation)
        """
        x = SPEARMAN_INPUT_EXPVALS
        y = SPEARMAN_ANALYSIS_2_EXPVALS[0:10]  # different numbers but same rank order as x
        expected = round(spearmanr(x, y).correlation, 2)
        assert expected == 1
        df = spearman_calcs_df
        assert round(df[df.analysis_id.str.contains('analysis_2')].iloc[0]['sc'], 2) == expected

    def test_negative_corr(self, spearman_calcs_df):
        """
        for 'analysis_3',
        the calculation is expected to be equivalent to:
        >>> x = [5.6,7.5,4.5,7.1,6.1,6.4,5.8,8.0,7.6,6.1]
        >>> y = [6.0,5.6,7.7,6.6,6.3,7.0,6.7,4.0,5.9,6.5] # analysis_1's values with rank inverted
        >>> scipy.stats.spearmanr(x,y)
        SpearmanrResult(correlation=-0.6686960980480711, pvalue=0.034509541651785346)
        (genes 'K' and 'L' are expected not to be used in the calculation)
        """
        x = SPEARMAN_INPUT_EXPVALS
        y = SPEARMAN_ANALYSIS_3_EXPVALS[0:10]  # analysis_1's values with rank inverted
        expected = round(spearmanr(x, y).correlation, 2)
        assert expected == -0.67
        df = spearman_calcs_df
        assert round(df[df.analysis_id.str.contains('analysis_3')].iloc[0]['sc'], 2) == expected
