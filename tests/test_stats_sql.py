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

from vardb_expression_api.routes.matrices import get_session_id
from .conftest import get_schema_for_test, create_schema_for_test_in_db


@pytest.fixture()
def session_id():
    s_id = get_session_id()
    return f'gt_{s_id}'


@pytest.fixture()
def sft(session_id):
    return get_schema_for_test(session_id)


@pytest.fixture()
def stats_conn(test_app, sft):
    """creates a connection to the db with the tables needed for tests in this
    module created as temp tables"""
    with test_app.test_client() as client:
        data = {
            "username": "vardb2_testuser_vardb_only",
            "password": "test",
        }
        # sets up the app context and initializes the db
        _ = client.post('token', json=data)

        with db.Conn() as conn:
            with conn.begin():
                create_schema_for_test_in_db(conn, sft)
            yield conn


def run_kiqr_sql_test(conn, test_schema, q1, q2, q3, input_val):
    test_id = get_session_id()
    input_expvals = f'input_{test_id}'
    matrix_id = f'matrix_{test_id}'
    with conn.begin():
        conn.execute(
            text(
                f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', :input_val);
            insert into {test_schema.matrix_quartiles} (
                matrix_id,
                gene_id,
                expression_value_q1,
                expression_value_q2,
                expression_value_q3
            ) values
                (:matrix_id, 'A', :q1, :q2, :q3);
            """
            ),
            {'q1': q1, 'q2': q2, 'q3': q3, 'input_val': input_val, 'matrix_id': matrix_id},
        )
    with conn.begin():
        results = conn.execute(
            text(
                CALCULATE_KIQRS.format(
                    input_expvals=input_expvals, matrix_quartiles=test_schema.matrix_quartiles
                )
            ),
            {'matrix_id': matrix_id},
        ).fetchall()
    return results


class TestKiqrSql:
    def test_kiqr_sql_runs_without_throwing_error(self, stats_conn, sft):
        output = run_kiqr_sql_test(stats_conn, sft, 1, 2, 3, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'kiqr']
        assert not df.empty

    def test_kiqr_sql_correct_on_no_zeroes_in_qs_or_input(self, stats_conn, sft):
        output = run_kiqr_sql_test(stats_conn, sft, 1, 2, 3, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].kiqr == 0.25

    def test_kiqr_sql_correct_on_two_zeroes_in_qs(self, stats_conn, sft):
        output = run_kiqr_sql_test(stats_conn, sft, 0, 0, 3, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert round(df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].kiqr, 3) == 0.833

    def test_kiqr_sql_correct_on_all_zeroes_in_qs(self, stats_conn, sft):
        output = run_kiqr_sql_test(stats_conn, sft, 0, 0, 0, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert pd.isnull(df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].kiqr)

    def test_kiqr_sql_correct_when_nonzero_q1_equals_q3(self, stats_conn, sft):
        output = run_kiqr_sql_test(stats_conn, sft, 1, 1, 1, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert pd.isnull(df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].kiqr)

    def test_kiqr_sql_correct_when_input_val_equals_q2(self, stats_conn, sft):
        output = run_kiqr_sql_test(stats_conn, sft, 1, 2.5, 3, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].kiqr == 0


def run_zscore_sql_test(conn, test_schema, avg, stdev, input_val):
    test_id = get_session_id()
    input_expvals = f'input_{test_id}'
    matrix_id = f'matrix_{test_id}'
    with conn.begin():
        conn.execute(
            text(
                f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', :input_val);
            insert into {test_schema.matrix_genefuncs} (
                matrix_id, gene_id, expression_value_avg, expression_value_stddev
            ) values
                (:matrix_id, 'A', :avg, :stdev),
                (:matrix_id, 'wrong_gene', :avg + 1, :stdev + 1),
                (:wrong_matrix_id, 'A', :avg, :stdev);
            """
            ),
            {
                'avg': avg,
                'stdev': stdev,
                'input_val': input_val,
                'matrix_id': matrix_id,
                'wrong_matrix_id': f'{matrix_id}_wrong',
            },
        )
    with conn.begin():
        results = conn.execute(
            text(
                CALCULATE_ZSCORES.format(
                    input_expvals=input_expvals, matrix_genefuncs=test_schema.matrix_genefuncs
                )
            ),
            {'matrix_id': matrix_id},
        ).fetchall()
    return results


class TestZScoreSql:
    def test_zscore_sql_runs_without_throwing_error(self, stats_conn, sft):
        output = run_zscore_sql_test(stats_conn, sft, 3, 1, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'zscore']
        assert not df.empty

    def test_zscore_sql_correct_on_no_zeroes_in_genefuncs_or_input(self, stats_conn, sft):
        output = run_zscore_sql_test(stats_conn, sft, 3, 1, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore == -0.5

    def test_zscore_sql_correct_when_avg_is_0(self, stats_conn, sft):
        output = run_zscore_sql_test(stats_conn, sft, 0, 1, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore == 2.5

    def test_zscore_sql_correct_when_input_val_is_0(self, stats_conn, sft):
        output = run_zscore_sql_test(stats_conn, sft, 3, 1, 0)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore == -3.0

    def test_zscore_sql_correct_when_input_val_equals_avg_nonzero(self, stats_conn, sft):
        output = run_zscore_sql_test(stats_conn, sft, 3, 1, 3)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore == 0

    def test_zscore_sql_correct_when_stdev_is_0(self, stats_conn, sft):
        output = run_zscore_sql_test(stats_conn, sft, 1, 0, 2.5)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert pd.isnull(df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore)


def run_zscore_on_log2_with_minvals_sql_test(conn, test_schema, avg, stdev, input_val):
    test_id = get_session_id()
    input_expvals = f'input_{test_id}'
    matrix_id = f'matrix_{test_id}'

    # including the no_zeroes rows means we are also testing to make sure
    # the sql doesn't pick up unintended values
    with conn.begin():
        conn.execute(
            text(
                f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', :input_val);
            insert into {test_schema.matrix_genestats} (
                matrix_id, gene_id, stat_type, stat_value
            ) values
                (:matrix_id, 'A', 'log2_with_minval_avg', :avg),
                (:matrix_id, 'A', 'log2_with_minval_stdev_ddof1', :stdev),
                (:matrix_id, 'A', 'log2_with_no_zeroes_avg', :wrong_avg),
                (:matrix_id, 'A', 'log2_with_no_zeroes_stdev_ddof1', :wrong_stdev),
                (:matrix_id, 'wrong_gene', 'log2_with_minval_avg', :wrong_avg),
                (:matrix_id, 'wrong_gene', 'log2_with_minval_stdev_ddof1', :wrong_stdev),
                (:wrong_matrix_id, 'A', 'log2_with_minval_avg', :wrong_avg),
                (:wrong_matrix_id, 'A', 'log2_with_minval_stdev_ddof1', :wrong_stdev);
        """
            ),
            {
                'avg': avg,
                'stdev': stdev,
                'wrong_avg': avg + 1,
                'wrong_stdev': stdev + 1,
                'matrix_id': matrix_id,
                'wrong_matrix_id': f'{matrix_id}_wrong',
                'input_val': input_val,
            },
        )

    # testing the function that calls the sql here instead of the raw sql, because
    # some sql is added by the function (ie, the expression to get the log of the input value
    # and the values of stat_type to use to get the right avg and stdev)
    df = calculate_normalized_log2_minval_zscores(
        conn,
        input_vals=input_expvals,
        matrix_id=matrix_id,
        matrix_genestats=test_schema.matrix_genestats,
    )
    return df


class TestZScoreOnLog2WithMinvalsSql:
    def test_minvals_zscore_sql_runs_without_throwing_error(self, stats_conn, sft):
        df = run_zscore_on_log2_with_minvals_sql_test(stats_conn, sft, 1, 2, 3)
        assert [col for col in df.columns] == [
            'unique_mapped_gene_id_pair',
            'zscore_on_log2_with_minval',
        ]
        assert not df.empty

    def test_minvals_zscore_sql_correct_on_no_zeroes_in_genefuncs_or_input(self, stats_conn, sft):
        input_val = 3
        avg = 1
        stdev = 2
        expected_output = round((math.log(input_val + 0.001, 2) - avg) / stdev, 6)
        df = run_zscore_on_log2_with_minvals_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert (
            round(df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_minval, 6)
            == expected_output
        )

    def test_minvals_zscore_sql_returns_null_when_stdev_is_0(self, stats_conn, sft):
        input_val = 3
        avg = 1
        stdev = 0
        df = run_zscore_on_log2_with_minvals_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_minval
        )

    def test_minvals_zscore_sql_returns_null_when_input_val_is_0(self, stats_conn, sft):
        input_val = 0
        avg = 1
        stdev = 3
        expected_output = round((math.log(input_val + 0.001, 2) - avg) / stdev, 6)
        df = run_zscore_on_log2_with_minvals_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert (
            round(df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_minval, 6)
            == expected_output
        )

    def test_minvals_zscore_sql_returns_null_when_input_val_is_close_to_0(self, stats_conn, sft):
        input_val = 1**10**-18
        avg = 1
        stdev = 3
        expected_output = round((math.log(input_val + 0.001, 2) - avg) / stdev, 6)
        df = run_zscore_on_log2_with_minvals_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert (
            round(df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_minval, 6)
            == expected_output
        )


def run_zscore_on_log2_with_no_zeroes_sql_test(conn, test_schema, avg, stdev, input_val):
    test_id = get_session_id()
    input_expvals = f'input_{test_id}'
    matrix_id = f'matrix_{test_id}'

    # including the minvals rows means we are also testing to make sure
    # the sql doesn't pick up unintended values
    with conn.begin():
        conn.execute(
            text(
                f"""
        create temp table {input_expvals} (
            unique_mapped_gene_id_pair text,
            mapped_gene_id text,
            expression_value float
            );
        insert into {input_expvals} values
            ('A,A','A', :input_val);
        insert into {test_schema.matrix_genestats} (
            matrix_id, gene_id, stat_type, stat_value
        ) values
            (:matrix_id, 'A', 'log2_with_minval_avg', :wrong_avg),
            (:matrix_id, 'A', 'log2_with_minval_stdev_ddof1', :wrong_stdev),
            (:matrix_id, 'A', 'log2_with_no_zeroes_avg', :avg),
            (:matrix_id, 'A', 'log2_with_no_zeroes_stdev_ddof1', :stdev),
            (:matrix_id, 'wrong_gene', 'log2_with_no_zeroes_avg', :wrong_avg),
            (:matrix_id, 'wrong_gene', 'log2_with_no_zeroes_stdev_ddof1', :wrong_stdev),
            (:wrong_matrix_id, 'A', 'log2_with_no_zeroes_avg', :wrong_avg),
            (:wrong_matrix_id, 'A', 'log2_with_no_zeroes_stdev_ddof1', :wrong_stdev);
    """
            ),
            {
                'avg': avg,
                'stdev': stdev,
                'wrong_avg': avg + 1,
                'wrong_stdev': stdev + 1,
                'matrix_id': matrix_id,
                'wrong_matrix_id': f'{matrix_id}_wrong',
                'input_val': input_val,
            },
        )

    # note - testing the function that calls the sql here instead of the raw sql, because
    # some sql is added by the function (ie, the expression to get the log of the input value
    # and the values of stat_type to use to get the right avg and stdev)
    df = calculate_normalized_log2_no_zeroes_zscores(
        conn,
        input_vals=input_expvals,
        matrix_id=matrix_id,
        matrix_genestats=test_schema.matrix_genestats,
    )
    return df


class TestZScoreOnLog2WithNoZeroesSql:
    def test_nozeroes_zscore_sql_runs_without_throwing_error(self, stats_conn, sft):
        df = run_zscore_on_log2_with_no_zeroes_sql_test(stats_conn, sft, 1, 2, 3)
        assert [col for col in df.columns] == [
            'unique_mapped_gene_id_pair',
            'zscore_on_log2_with_no_zeroes',
        ]
        assert not df.empty

    def test_nozeroes_zscore_sql_correct_on_no_zeroes_in_genefuncs_or_input(self, stats_conn, sft):
        input_val = 3
        avg = 1
        stdev = 2
        expected_output = round((math.log(input_val, 2) - avg) / stdev, 6)
        df = run_zscore_on_log2_with_no_zeroes_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert (
            round(
                df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_no_zeroes, 6
            )
            == expected_output
        )

    def test_nozeroes_zscore_sql_is_null_when_stdev_is_0(self, stats_conn, sft):
        input_val = 3
        avg = 1
        stdev = 0
        df = run_zscore_on_log2_with_no_zeroes_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_no_zeroes
        )

    def test_nozeroes_zscore_sql_is_null_when_input_val_is_0(self, stats_conn, sft):
        input_val = 0
        avg = 1
        stdev = 3
        df = run_zscore_on_log2_with_no_zeroes_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_no_zeroes
        )

    def test_nozeroes_zscore_sql_is_null_when_stdev_and_inputval_are_0(self, stats_conn, sft):
        input_val = 0
        avg = 1
        stdev = 0
        df = run_zscore_on_log2_with_no_zeroes_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_no_zeroes
        )

    @pytest.mark.skip()  # need to implement this behaviour still
    def test_nozeroes_zscore_sql_is_null_when_inputval_is_close_to_0(self, stats_conn, sft):
        input_val = 1 * (10**-18)
        avg = 1
        stdev = 3
        df = run_zscore_on_log2_with_no_zeroes_sql_test(stats_conn, sft, avg, stdev, input_val)
        assert pd.isnull(
            df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].zscore_on_log2_with_no_zeroes
        )


def run_percentile_sql_test(conn, test_schema, matrix_vals, input_val):
    test_id = get_session_id()
    input_expvals = f'input_{test_id}'
    matrix_id = f'matrix_{test_id}'
    with conn.begin():
        conn.execute(
            text(
                f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values
                ('A,A','A', :input_val);
            """
            ),
            {'input_val': input_val},
        )
        for val in matrix_vals:
            conn.execute(
                text(
                    f"""
                insert into {test_schema.matrix_expvals} (matrix_id, gene_id, expression_value) values
                (:matrix_id, 'A', :val);
                insert into {test_schema.matrix_expvals} (matrix_id, gene_id, expression_value) values
                (:matrix_id, 'wrong_gene', :val+1);
                insert into {test_schema.matrix_expvals} (matrix_id, gene_id, expression_value) values
                ('wrong_matrix', 'A', :val+2);
            """
                ),
                {'val': val, 'matrix_id': matrix_id},
            )

    with conn.begin():
        results = conn.execute(
            text(
                CALCULATE_PERCENTILES.format(
                    input_expvals=input_expvals, matrix_expvals=test_schema.matrix_expvals
                )
            ),
            {'matrix_id': matrix_id},
        ).fetchall()
    return results


class TestPercentileSql:
    def test_percentile_sql_runs_without_throwing_error(self, stats_conn, sft):
        input_val = 5
        expvals = [
            1,
            2,
            3,
            4,
            5,
            6,
            7,
            8,
            9,
        ]
        output = run_percentile_sql_test(stats_conn, sft, expvals, input_val)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'percentile']
        assert not df.empty

    def test_percentile_sql_correct_on_no_zeroes_in_genefuncs_or_input(self, stats_conn, sft):
        input_val = 5
        expvals = [
            1,
            2,
            3,
            4,
            5,
            6,
            7,
            8,
            9,
        ]
        expected_output = round(percentileofscore(expvals, input_val, kind='mean'), 8)
        output = run_percentile_sql_test(stats_conn, sft, expvals, input_val)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].percentile == expected_output

    def test_percentile_sql_correct_when_all_vals_are_0(self, stats_conn, sft):
        input_val = 5
        expvals = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        expected_output = round(percentileofscore(expvals, input_val, kind='mean'), 8)
        output = run_percentile_sql_test(stats_conn, sft, expvals, input_val)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].percentile == expected_output

    def test_percentile_sql_correct_when_all_input_val_is_0(self, stats_conn, sft):
        input_val = 0
        expvals = [1, 2, 3, 4, 5, 6, 7]
        expected_output = round(percentileofscore(expvals, input_val, kind='mean'), 8)
        output = run_percentile_sql_test(stats_conn, sft, expvals, input_val)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].percentile == expected_output

    def test_percentile_sql_correct_when_all_input_val_is_0_and_matrix_vals_are_0(
        self, stats_conn, sft
    ):
        input_val = 0
        expvals = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        expected_output = round(percentileofscore(expvals, input_val, kind='mean'), 8)
        output = run_percentile_sql_test(stats_conn, sft, expvals, input_val)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].percentile == expected_output

    def test_percentile_sql_correct_when_input_val_is_0_and_matrix_vals_are_mostly_0(
        self, stats_conn, sft
    ):
        input_val = 5
        expvals = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 2]
        expected_output = round(percentileofscore(expvals, input_val, kind='mean'), 8)
        output = run_percentile_sql_test(stats_conn, sft, expvals, input_val)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].percentile == expected_output

    def test_percentile_sql_correct_when_input_val_equals_matrix_vals(self, stats_conn, sft):
        input_val = 5
        expvals = [5, 5, 5, 5, 5, 5, 5, 1, 1, 2]
        expected_output = round(percentileofscore(expvals, input_val, kind='mean'), 8)
        output = run_percentile_sql_test(stats_conn, sft, expvals, input_val)
        df = pd.DataFrame(output, columns=output[0]._mapping.keys())
        assert df[df.unique_mapped_gene_id_pair == 'A,A'].iloc[0].percentile == expected_output


class TestGetAllStats:
    def test_sql_runs_without_error(self, session_id, stats_conn, sft):
        test_id = '_all'
        matrix_id = f'test{test_id}_matrix'
        input_expvals = f'test{test_id}_inputs_{session_id}'
        with stats_conn.begin():
            stats_conn.execute(
                text(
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
            insert into {sft.matrix_quartiles} (
                matrix_id,
                gene_id,
                expression_value_q1,
                expression_value_q2,
                expression_value_q3
            ) values
                ('{matrix_id}', 'A', 1, 2, 3),
                ('{matrix_id}', 'B', 1, 1, 1),
                ('{matrix_id}', 'C', 0, 0, 0);
            insert into {sft.matrix_expvals} (
                matrix_id, gene_id, expression_value
            ) values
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
            insert into {sft.matrix_genefuncs} (
                matrix_id, gene_id, expression_value_avg, expression_value_stddev
            ) values
                ('{matrix_id}', 'A', 3, 2),
                ('{matrix_id}', 'B', 2, 0),
                ('{matrix_id}', 'D', 4, 5);
            insert into {sft.matrix_genestats} (
                matrix_id, gene_id, stat_type, stat_value
            ) values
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
            )
        df = get_all_stats(
            conn=stats_conn,
            matrix_id=matrix_id,
            input_vals=input_expvals,
            matrix_expvals=sft.matrix_expvals,
            matrix_quartiles=sft.matrix_quartiles,
            matrix_genefuncs=sft.matrix_genefuncs,
            matrix_genestats=sft.matrix_genestats,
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
def spearman_calcs_df(session_id, stats_conn, sft):
    test_id = 'sc'
    input_expvals = f'test_{test_id}_data_{session_id}'
    matrix_id = f'test_{test_id}_matrix'

    with stats_conn.begin():
        stats_conn.execute(
            text(
                f"""
        create temp table {input_expvals} (
            unique_mapped_gene_id_pair text,
            mapped_gene_id text,
            expression_value float
            );
            """
            )
        )

        for val in range(0, len(SPEARMAN_INPUT_EXPVALS)):
            stats_conn.execute(
                text(
                    f"""
            insert into {input_expvals} (unique_mapped_gene_id_pair, mapped_gene_id, expression_value)
                values
                ('gene_{val},gene_{val}','gene_{val}', {SPEARMAN_INPUT_EXPVALS[val]});
            """
                )
            )
        for analysis_id in SPEARMAN_ANALYSIS_DATA.keys():
            analysis = SPEARMAN_ANALYSIS_DATA[analysis_id]
            for val in range(0, len(analysis)):
                stats_conn.execute(
                    text(
                        f"""
                insert into {sft.matrix_expvals} (matrix_id, gene_id, expression_value, analysis_id) values
                    ('{matrix_id}', 'gene_{val}', {analysis[val]}, '{analysis_id}');
                    """
                    )
                )
    with stats_conn.begin():
        results = stats_conn.execute(
            text(
                CALCULATE_SPEARMAN_CORRELATION.format(
                    input_expvals=input_expvals, matrix_expvals=sft.matrix_expvals
                )
            ),
            {'matrix_id': matrix_id},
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
