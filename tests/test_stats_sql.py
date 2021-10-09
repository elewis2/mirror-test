"""
Tests sql from stats_sql.py.
 """
import pytest
import pandas as pd
from scipy.stats import spearmanr
from sqlalchemy import text
from vardb_expression_api import db
from vardb_expression_api.db.stats_sql import (
    CALCULATE_KIQRS,
    CALCULATE_PERCENTILES,
    CALCULATE_ZSCORES,
    CALCULATE_SPEARMAN_CORRELATION,
)
from vardb_expression_api.db.stats import get_all_stats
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
def stats_conn(test_app, matrix_expvals, matrix_quartiles, matrix_genefuncs):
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

            yield conn


class TestKiqrSql:
    def test_sql_runs_without_error(self, session_id, stats_conn, matrix_quartiles):
        test_id = 1
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values ('A,A','A', 1.0), ('B,B1', 'B',2.0 ), ('C,C','C', 3.0);
            insert into {matrix_quartiles} values ('{matrix_id}', 'A', 1, 2, 3),('{matrix_id}', 'B', 1, 2, 3);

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
        assert len(results) > 0
        df = pd.DataFrame(results, columns=results[0].keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'kiqr']


class TestZScoreSql:
    def test_sql_runs_without_error(self, session_id, stats_conn, matrix_genefuncs):
        test_id = 1
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values ('A,A','A', 1.0), ('B,B1', 'B',2.0 ), ('C,C','C', 3.0);
            insert into {matrix_genefuncs} values ('{matrix_id}', 'A', 1, 2),('{matrix_id}', 'B', 2, 3);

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
        import pdb

        pdb.set_trace()
        assert len(results) > 0
        df = pd.DataFrame(results, columns=results[0].keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'zscore']


class TestPercentileSql:
    def test_sql_runs_without_error(self, session_id, stats_conn, matrix_expvals):
        test_id = 1
        input_expvals = f'test{test_id}_data_{session_id}'
        matrix_id = f'test{test_id}_matrix'

        stats_conn.execute(
            f"""
            create temp table {input_expvals} (
                unique_mapped_gene_id_pair text,
                mapped_gene_id text,
                expression_value float
                );
            insert into {input_expvals} values ('A,A','A', 1.0), ('B,B1', 'B',2.0 ), ('C,C','C', 3.0);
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
        assert len(results) > 0
        df = pd.DataFrame(results, columns=results[0].keys())
        assert [col for col in df.columns] == ['unique_mapped_gene_id_pair', 'percentile']


class TestGetAllStats:
    def test_sql_runs_without_error(
        self, session_id, stats_conn, matrix_quartiles, matrix_expvals, matrix_genefuncs
    ):
        test_id = 1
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
                ('B1','B,B1', 'B',2.0 ),
                ('C','C,C','C', 3.0);
            insert into {matrix_quartiles} values
                ('{matrix_id}', 'A', 1, 2, 3),
                ('{matrix_id}', 'B', 1, 2, 3);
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
                ('{matrix_id}', 'B', 2, 1);
        """
        )
        results = get_all_stats(
            conn=stats_conn,
            matrix_id=matrix_id,
            input_vals=input_expvals,
            matrix_expvals=matrix_expvals,
            matrix_quartiles=matrix_quartiles,
            matrix_genefuncs=matrix_genefuncs,
        )
        assert not results.empty
        assert [col for col in results.columns] == [
            'input_gene_id',
            'mapped_gene_id',
            'unique_mapped_gene_id_pair',
            'expression_value',
            'kiqr',
            'percentile',
            'zscore',
        ]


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
        insert into {input_expvals} (unique_mapped_gene_id_pair, mapped_gene_id, expression_value)
            values
            ('A,A', 'A', 5.6),
            ('B,B', 'B', 7.5),
            ('C,C', 'C', 4.5),
            ('D,D', 'D', 7.1),
            ('E,E', 'E', 6.1),
            ('F,F', 'F', 6.4),
            ('G,G', 'G', 5.8),
            ('H,H', 'H', 8.0),
            ('I,I', 'I', 7.6),
            ('J,J', 'J', 6.1);
        insert into {matrix_expvals} (matrix_id, gene_id, expression_value, analysis_id) values
            ('{matrix_id}', 'A', 6.6, 'analysis_1'),
            ('{matrix_id}', 'B', 7.0, 'analysis_1'),
            ('{matrix_id}', 'C', 4.0, 'analysis_1'),
            ('{matrix_id}', 'D', 6.0, 'analysis_1'),
            ('{matrix_id}', 'E', 6.5, 'analysis_1'),
            ('{matrix_id}', 'F', 5.6, 'analysis_1'),
            ('{matrix_id}', 'G', 5.9, 'analysis_1'),
            ('{matrix_id}', 'H', 7.7, 'analysis_1'),
            ('{matrix_id}', 'I', 6.7, 'analysis_1'),
            ('{matrix_id}', 'J', 6.3, 'analysis_1'),
            ('{matrix_id}', 'K', 6.2, 'analysis_1'),
            ('{matrix_id}', 'L', 5.2, 'analysis_1'),
            ('{matrix_id}', 'A', 2, 'analysis_2'),
            ('{matrix_id}', 'B', 8, 'analysis_2'),
            ('{matrix_id}', 'C', 1, 'analysis_2'),
            ('{matrix_id}', 'D', 7, 'analysis_2'),
            ('{matrix_id}', 'E', 4.5, 'analysis_2'),
            ('{matrix_id}', 'F', 6, 'analysis_2'),
            ('{matrix_id}', 'G', 3, 'analysis_2'),
            ('{matrix_id}', 'H', 10, 'analysis_2'),
            ('{matrix_id}', 'I', 9, 'analysis_2'),
            ('{matrix_id}', 'J', 4.5, 'analysis_2'),
            ('{matrix_id}', 'K', 11, 'analysis_2'),
            ('{matrix_id}', 'L', 12, 'analysis_2'),
            ('{matrix_id}', 'A', 6.0, 'analysis_3'),
            ('{matrix_id}', 'B', 5.6, 'analysis_3'),
            ('{matrix_id}', 'C', 7.7, 'analysis_3'),
            ('{matrix_id}', 'D', 6.6, 'analysis_3'),
            ('{matrix_id}', 'E', 6.3, 'analysis_3'),
            ('{matrix_id}', 'F', 7.0, 'analysis_3'),
            ('{matrix_id}', 'G', 6.7, 'analysis_3'),
            ('{matrix_id}', 'H', 4.0, 'analysis_3'),
            ('{matrix_id}', 'I', 5.9, 'analysis_3'),
            ('{matrix_id}', 'J', 6.5, 'analysis_3'),
            ('{matrix_id}', 'K', 6.2, 'analysis_3'),
            ('{matrix_id}', 'L', 5.2, 'analysis_3');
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
        x = [5.6, 7.5, 4.5, 7.1, 6.1, 6.4, 5.8, 8.0, 7.6, 6.1]
        y = [6.6, 7.0, 4.0, 6.0, 6.5, 5.6, 5.9, 7.7, 6.7, 6.3]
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
        x = [5.6, 7.5, 4.5, 7.1, 6.1, 6.4, 5.8, 8.0, 7.6, 6.1]
        y = [2, 8, 1, 7, 4.5, 6, 3, 10, 9, 4.5]  # same rank order as x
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
        x = [5.6, 7.5, 4.5, 7.1, 6.1, 6.4, 5.8, 8.0, 7.6, 6.1]
        y = [
            6.0,
            5.6,
            7.7,
            6.6,
            6.3,
            7.0,
            6.7,
            4.0,
            5.9,
            6.5,
        ]  # analysis_1's values with rank inverted
        expected = round(spearmanr(x, y).correlation, 2)
        assert expected == -0.67
        df = spearman_calcs_df
        assert round(df[df.analysis_id.str.contains('analysis_3')].iloc[0]['sc'], 2) == expected
