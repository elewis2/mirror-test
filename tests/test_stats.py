"""
Tests the funcs in db/stats.py.
 """


from http import HTTPStatus
import pytest
import math
import pandas as pd
from scipy.stats import percentileofscore
from sqlalchemy import text
from vardb_expression_api import db
from vardb_expression_api.db.stats import do_stats_on_input_df, do_stats_on_input_analysis_id
from vardb_expression_api.routes.matrices import get_session_id
from .conftest import get_schema_for_test, create_schema_for_test_in_db


@pytest.fixture()
def session_id():
    s_id = get_session_id()
    return f'st_{s_id}'


@pytest.fixture()
def sft(session_id):
    return get_schema_for_test(session_id)


@pytest.fixture()
def stats_conn(test_app, sft):
    """
    Creates the connection to the database and creates the temp tables used for tests
    """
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


@pytest.fixture()
def prep_db(stats_conn, sft):
    """Populates the gene info and matrix tables in preparation for testing"""
    # prep gene records
    with stats_conn.begin():
        stats_conn.execute(
            text(
                f"""
            insert into {sft.gene_models} (id, external_gene_id) values
                ('A', 'A'),
                ('C.1', 'C'),
                ('X.2', 'X');
            insert into {sft.gene_xref} (id, to_gene_id, from_gene_id) values
                ('C,X', 'C', 'X');
    """
            )
        )

    matrix_id = 'test_matrix1'
    with stats_conn.begin():
        stats_conn.execute(
            text(
                f"""
            insert into {sft.matrix_quartiles} (
                matrix_id,
                gene_id,
                expression_value_q1,
                expression_value_q2,
                expression_value_q3
            ) values
                ('{matrix_id}', 'A', 10, 20, 30),
                ('{matrix_id}', 'B', 10, 20, 30),
                ('{matrix_id}', 'C', 10, 20, 30),
                ('{matrix_id}', 'X', 0, 0, 10);

            insert into {sft.matrix_genefuncs} (
                matrix_id, gene_id, expression_value_avg, expression_value_stddev
            ) values
                ('{matrix_id}', 'A', 20, 10),
                ('{matrix_id}', 'B', 20, 10),
                ('{matrix_id}', 'C', 20, 10)
                ;

            insert into {sft.matrix_expvals} (
                matrix_id, gene_id, expression_value
            ) values
                ('{matrix_id}', 'A', 10),
                ('{matrix_id}', 'A', 20),
                ('{matrix_id}', 'A', 30),
                ('{matrix_id}', 'A', 40),
                ('{matrix_id}', 'A', 50),
                ('{matrix_id}', 'B', 10),
                ('{matrix_id}', 'B', 20),
                ('{matrix_id}', 'B', 30),
                ('{matrix_id}', 'C', 30),
                ('{matrix_id}', 'C', 30),
                ('{matrix_id}', 'C', 30)
                ;

            insert into {sft.matrix_genes} (matrix_id, gene_id) values
                ('{matrix_id}', 'A'),
                ('{matrix_id}', 'B'),
                ('{matrix_id}', 'C')

                ;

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
                ('{matrix_id}', 'E', 'log2_with_no_zeroes_stdev_ddof1', 7);
            """
            )
        )
    matrix_id = 'test_matrix2'
    with stats_conn.begin():
        stats_conn.execute(
            text(
                f"""
            insert into {sft.matrix_quartiles} (
                matrix_id,
                gene_id,
                expression_value_q1,
                expression_value_q2,
                expression_value_q3
            ) values
                ('{matrix_id}', 'X', 1, 2, 3),
                ('{matrix_id}', 'Y', 1, 2, 3);
            insert into {sft.matrix_genefuncs} (
                matrix_id, gene_id, expression_value_avg, expression_value_stddev
            ) values
                ('{matrix_id}', 'X', 2, 1),
                ('{matrix_id}', 'Y', 2, 1);
            insert into {sft.matrix_expvals} (
                matrix_id, gene_id, expression_value
            ) values
                ('{matrix_id}', 'X', 1),
                ('{matrix_id}', 'X', 2),
                ('{matrix_id}', 'X', 3),
                ('{matrix_id}', 'X', 4),
                ('{matrix_id}', 'X', 5),
                ('{matrix_id}', 'Y', 1),
                ('{matrix_id}', 'Y', 2),
                ('{matrix_id}', 'Y', 3);

            insert into {sft.matrix_genes} (matrix_id, gene_id) values
                ('{matrix_id}', 'X'),
                ('{matrix_id}', 'Y');

            insert into {sft.matrix_genestats} (
                matrix_id, gene_id, stat_type, stat_value
            ) values
                ('{matrix_id}', 'X', 'log2_with_minval_avg', 2),
                ('{matrix_id}', 'X', 'log2_with_minval_stdev_ddof1', 3),
                ('{matrix_id}', 'X', 'log2_with_no_zeroes_avg', 5),
                ('{matrix_id}', 'X', 'log2_with_no_zeroes_stdev_ddof1', 7),
                ('{matrix_id}', 'Y', 'log2_with_minval_avg', 3),
                ('{matrix_id}', 'Y', 'log2_with_minval_stdev_ddof1', 4),
                ('{matrix_id}', 'Y', 'log2_with_no_zeroes_avg', 6),
                ('{matrix_id}', 'Y', 'log2_with_no_zeroes_stdev_ddof1', 8);
            """
            )
        )
    matrix_id = 'test_(matrix3)'
    with stats_conn.begin():
        stats_conn.execute(
            text(
                f"""
            insert into {sft.matrix_quartiles} (
                matrix_id,
                gene_id,
                expression_value_q1,
                expression_value_q2,
                expression_value_q3
            ) values
                ('{matrix_id}', 'A', 10, 20, 30),
                ('{matrix_id}', 'B', 10, 20, 30),
                ('{matrix_id}', 'C', 10, 20, 30),
                ('{matrix_id}', 'D', 0,0,10),
                ('{matrix_id}', 'E', 0,0,0)

                ;
            insert into {sft.matrix_genefuncs} (
                matrix_id, gene_id, expression_value_avg, expression_value_stddev
            ) values
                ('{matrix_id}', 'A', 20, 10),
                ('{matrix_id}', 'B', 20, 10),
                ('{matrix_id}', 'C', 20, 10),
                ('{matrix_id}', 'D', 20, 10),
                ('{matrix_id}', 'E', 20, 10)

                ;
            insert into {sft.matrix_expvals} (
                matrix_id, gene_id, expression_value
            ) values
                ('{matrix_id}', 'A', 10),
                ('{matrix_id}', 'A', 20),
                ('{matrix_id}', 'A', 30),
                ('{matrix_id}', 'A', 40),
                ('{matrix_id}', 'A', 50),
                ('{matrix_id}', 'B', 10),
                ('{matrix_id}', 'B', 20),
                ('{matrix_id}', 'B', 30),
                ('{matrix_id}', 'C', 30),
                ('{matrix_id}', 'C', 30),
                ('{matrix_id}', 'C', 30),
                ('{matrix_id}', 'D', 0),
                ('{matrix_id}', 'D', 0),
                ('{matrix_id}', 'D', 30),
                ('{matrix_id}', 'E', 0),
                ('{matrix_id}', 'E', 0),
                ('{matrix_id}', 'E', 0)

                ;
            insert into {sft.matrix_genes} (matrix_id, gene_id) values
                ('{matrix_id}', 'A'),
                ('{matrix_id}', 'B'),
                ('{matrix_id}', 'C'),
                ('{matrix_id}', 'D'),
                ('{matrix_id}', 'E')

                ;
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
                ('{matrix_id}', 'E', 'log2_with_no_zeroes_stdev_ddof1', 7);
            """
            )
        )


@pytest.fixture()
def prep_stored_analysis(stats_conn, sft):
    # create a temp table to store the input analysis. this
    # is equivalent (for these tests) to data.rsem_genes
    analysis_id = 'test_analysis_id'
    with stats_conn.begin():
        stats_conn.execute(
            text(
                f"""
        insert into {sft.stored_expvals} (analysis_id, gene_id, tpm) values
            (:analysis_id, 'A', 10),
            (:analysis_id, 'B', 20),
            (:analysis_id, 'C', 30),
            (:analysis_id, 'D', 30),
            (:analysis_id, 'E', 30),
            (:analysis_id, 'unmappable_gene_id', 30);
    """
            ),
            {'analysis_id': analysis_id},
        )


def run_stats_on_input_df(conn, df, matrix_id, schema_for_test):
    output = do_stats_on_input_df(
        df=df,
        conn=conn,
        matrix_id=matrix_id,
        matrix_expvals=schema_for_test.matrix_expvals,
        matrix_genes=schema_for_test.matrix_genes,
        matrix_quartiles=schema_for_test.matrix_quartiles,
        matrix_genefuncs=schema_for_test.matrix_genefuncs,
        gene_xref=schema_for_test.gene_xref,
        gene_model=schema_for_test.gene_models,
        matrix_genestats=schema_for_test.matrix_genestats,
    )
    return output


def run_stats_on_input_analysis_id(conn, analysis_id, matrix_id, schema_for_test):
    output = do_stats_on_input_analysis_id(
        analysis_id=analysis_id,
        conn=conn,
        matrix_id=matrix_id,
        matrix_expvals=schema_for_test.matrix_expvals,
        matrix_genes=schema_for_test.matrix_genes,
        matrix_quartiles=schema_for_test.matrix_quartiles,
        matrix_genefuncs=schema_for_test.matrix_genefuncs,
        gene_xref=schema_for_test.gene_xref,
        gene_model=schema_for_test.gene_models,
        matrix_genestats=schema_for_test.matrix_genestats,
        rsem_data=schema_for_test.stored_expvals,
    )
    return output


# all results returned for multiply mapped genes
class TestStatsE2EOnInputDf:
    def test_get_empty_output_df_on_empty_input_df(self, stats_conn, prep_db, sft):
        df = pd.DataFrame(columns=['gene_id', 'expression_value'])
        stats = run_stats_on_input_df(
            df=df, conn=stats_conn, matrix_id='test_matrix1', schema_for_test=sft
        )
        assert stats.empty

    def test_returns_nan_stat_values_when_gene_unmapped(self, stats_conn, prep_db, sft):
        df = pd.DataFrame(
            [['unmappable_gene', 1], ['A', 2]], columns=['gene_id', 'expression_value']
        )
        stats = run_stats_on_input_df(
            df=df, conn=stats_conn, matrix_id='test_matrix1', schema_for_test=sft
        )

        mapped_gene_list = stats.mapped_gene_id.tolist()
        mapped_gene_list.sort()
        assert mapped_gene_list == ['A', 'no mapped gene id found']

        # can use .iloc[0] because we are only expecting one row, as the above assert
        # statement shows
        unmapped_gene_results = stats[stats.input_gene_id == 'unmappable_gene'].iloc[0]

        # we also want to check the mapped gene results to be sure they are still being processed
        mapped_gene_results = stats[stats.input_gene_id == 'A'].iloc[0]

        assert pd.isnull(unmapped_gene_results.zscore)
        assert pd.isnull(unmapped_gene_results.zscore_on_log2_with_no_zeroes)
        assert pd.isnull(unmapped_gene_results.zscore_on_log2_with_minval)
        assert pd.isnull(unmapped_gene_results.kiqr)
        assert pd.isnull(unmapped_gene_results.percentile)
        assert pd.isnull(unmapped_gene_results.unique_mapped_gene_id_pair)

        assert not pd.isnull(mapped_gene_results.zscore)
        assert not pd.isnull(mapped_gene_results.zscore_on_log2_with_no_zeroes)
        assert not pd.isnull(mapped_gene_results.zscore_on_log2_with_minval)
        assert not pd.isnull(mapped_gene_results.kiqr)
        assert not pd.isnull(mapped_gene_results.percentile)

    def test_runs_without_error_when_matrix_id_not_found(self, stats_conn, prep_db, sft):
        df = pd.DataFrame([['A', 1], ['B', 2], ['C', 3]], columns=['gene_id', 'expression_value'])
        stats = run_stats_on_input_df(
            df=df, conn=stats_conn, matrix_id='not_found_matrix', schema_for_test=sft
        )
        assert stats.mapped_gene_id.tolist() == [
            'no mapped gene id found',
            'no mapped gene id found',
            'no mapped gene id found',
        ]

    def test_runs_without_error_when_matrix_id_contains_parentheses(self, stats_conn, prep_db, sft):
        df = pd.DataFrame([['A', 1], ['B', 2], ['C', 3]], columns=['gene_id', 'expression_value'])
        try:
            stats = run_stats_on_input_df(
                df=df, conn=stats_conn, matrix_id='test_(matrix3)', schema_for_test=sft
            )
            assert not stats.empty
        except Exception:
            assert False

    def test_runs_without_error_on_df_with_data(self, stats_conn, prep_db, sft):
        df = pd.DataFrame(
            [['A', 1], ['B', 2], ['C', 3], ['unmappable_gene', 10]],
            columns=['gene_id', 'expression_value'],
        )
        stats = run_stats_on_input_df(
            df=df, conn=stats_conn, matrix_id='test_matrix1', schema_for_test=sft
        )

        assert stats.unique_mapped_gene_id_pair.tolist() == ['A,A', 'B,B', 'C,C', None]

    def test_gets_all_stat_types_when_genemap_is_found(self, stats_conn, prep_db, sft):
        df = pd.DataFrame([['A', 10]], columns=['gene_id', 'expression_value'])
        stats = run_stats_on_input_df(
            df=df, conn=stats_conn, matrix_id='test_(matrix3)', schema_for_test=sft
        )

        # not a thorough test of stats correctness - just a quick check.
        # more tests in test_stats_sql.py
        # the value for A and the other values in the expected value calculations
        # are from the test_(matrix3) input and input analysis data
        A = 10
        expected_kiqr = (A - 20) / (30 - 10)
        expected_percentile = percentileofscore([10, 20, 30, 40, 50], A, kind='mean')
        expected_zscore = (A - 20) / 10
        expected_zscore_no_zeroes = round((math.log(A, 2) - 5) / 7, 6)
        expected_zscore_with_minval = round((math.log(A + 0.001, 2) - 2) / 3, 6)

        # can use .iloc[0] to get the unique A row because there is only one such row
        assert stats[stats.input_gene_id == 'A'].shape[0] == 1
        a_stats = stats[stats.input_gene_id == 'A'].iloc[0]

        assert a_stats.kiqr == expected_kiqr
        assert a_stats.percentile == expected_percentile
        assert a_stats.zscore == expected_zscore
        assert round(a_stats.zscore_on_log2_with_minval, 6) == expected_zscore_with_minval
        assert round(a_stats.zscore_on_log2_with_no_zeroes, 6) == expected_zscore_no_zeroes


class TestStatsE2EOnInputAnalysisId:
    def test_analysis_id_not_in_db_yields_empty_df(
        self, stats_conn, prep_db, sft, prep_stored_analysis
    ):
        try:
            stats = run_stats_on_input_analysis_id(
                analysis_id='no_id',
                conn=stats_conn,
                matrix_id='test_(matrix3)',
                schema_for_test=sft,
            )
            assert stats.empty
        except Exception:
            assert False

    def test_null_analysis_id_yields_empty_df(self, stats_conn, prep_db, sft, prep_stored_analysis):
        try:
            stats = run_stats_on_input_analysis_id(
                analysis_id=None,
                conn=stats_conn,
                matrix_id='test_(matrix3)',
                schema_for_test=sft,
            )
            assert stats.empty
        except Exception as e:
            assert False

    def test_returns_nan_stat_values_when_gene_unmapped(
        self, stats_conn, prep_db, sft, prep_stored_analysis
    ):
        stats = run_stats_on_input_analysis_id(
            analysis_id='test_analysis_id',
            conn=stats_conn,
            matrix_id='test_(matrix3)',
            schema_for_test=sft,
        )
        mapped_gene_list = stats.mapped_gene_id.tolist()
        mapped_gene_list.sort()

        assert mapped_gene_list == ['A', 'B', 'C', 'D', 'E', 'no mapped gene id found']

        # can use .iloc[0] because we are only expecting one row, as the above assert
        # statement shows
        unmapped_gene_results = stats[stats.input_gene_id == 'unmappable_gene_id'].iloc[0]

        # we also want to check the mapped gene results to be sure they are still being processed
        mapped_gene_results = stats[stats.input_gene_id == 'A'].iloc[0]

        assert pd.isnull(unmapped_gene_results.zscore)
        assert pd.isnull(unmapped_gene_results.zscore_on_log2_with_no_zeroes)
        assert pd.isnull(unmapped_gene_results.zscore_on_log2_with_minval)
        assert pd.isnull(unmapped_gene_results.kiqr)
        assert pd.isnull(unmapped_gene_results.percentile)
        assert pd.isnull(unmapped_gene_results.unique_mapped_gene_id_pair)

        assert not pd.isnull(mapped_gene_results.zscore)
        assert not pd.isnull(mapped_gene_results.zscore_on_log2_with_no_zeroes)
        assert not pd.isnull(mapped_gene_results.zscore_on_log2_with_minval)
        assert not pd.isnull(mapped_gene_results.kiqr)
        assert not pd.isnull(mapped_gene_results.percentile)

    def test_runs_without_error_when_matrix_id_not_found(
        self, stats_conn, prep_db, sft, prep_stored_analysis
    ):
        try:
            stats = run_stats_on_input_analysis_id(
                analysis_id='test_analysis_id',
                conn=stats_conn,
                matrix_id='matrix_id_not_in_db',
                schema_for_test=sft,
            )
            assert not stats.empty
        except Exception:
            assert False

    def test_runs_without_error_when_matrix_id_contains_parentheses(
        self, stats_conn, prep_db, sft, prep_stored_analysis
    ):
        try:
            stats = run_stats_on_input_analysis_id(
                analysis_id='test_analysis_id',
                conn=stats_conn,
                matrix_id='test_(matrix3)',
                schema_for_test=sft,
            )
            assert not stats.empty
        except Exception:
            assert False

    def test_runs_without_error_on_df_with_data(
        self, stats_conn, prep_db, prep_stored_analysis, sft
    ):
        stats = run_stats_on_input_analysis_id(
            analysis_id='test_analysis_id',
            conn=stats_conn,
            matrix_id='test_matrix1',
            schema_for_test=sft,
        )
        assert stats.unique_mapped_gene_id_pair.tolist() == ['A,A', 'B,B', 'C,C', None, None, None]

    def test_gets_all_stat_types_when_genemap_is_found(
        self, stats_conn, prep_db, prep_stored_analysis, sft
    ):
        stats = run_stats_on_input_analysis_id(
            analysis_id='test_analysis_id',
            conn=stats_conn,
            matrix_id='test_(matrix3)',
            schema_for_test=sft,
        )
        # not a thorough test of stats correctness - just a quick check.
        # more tests in test_stats_sql.py
        # the value for A and the other values in the expected value calculations
        # are from the test_(matrix3) input and input analysis data
        A = 10
        expected_kiqr = (A - 20) / (30 - 10)
        expected_percentile = percentileofscore([10, 20, 30, 40, 50], A, kind='mean')
        expected_zscore = (A - 20) / 10
        expected_zscore_no_zeroes = round((math.log(A, 2) - 5) / 7, 6)
        expected_zscore_with_minval = round((math.log(A + 0.001, 2) - 2) / 3, 6)

        # can use .iloc[0] to get the unique A row because there is only one such row
        assert stats[stats.input_gene_id == 'A'].shape[0] == 1
        a_stats = stats[stats.input_gene_id == 'A'].iloc[0]

        assert stats[stats.input_gene_id == 'D'].shape[0] == 1
        d_stats = stats[stats.input_gene_id == 'D'].iloc[0]

        assert stats[stats.input_gene_id == 'E'].shape[0] == 1
        e_stats = stats[stats.input_gene_id == 'E'].iloc[0]

        # two out of three expvals are 0
        assert round(d_stats.percent_zeroes, 3) == 66.667
        # no expvals are 0
        assert a_stats.percent_zeroes == 0
        # all expvals are 0
        assert e_stats.percent_zeroes == 100

        assert a_stats.kiqr == expected_kiqr
        assert a_stats.percentile == expected_percentile
        assert a_stats.zscore == expected_zscore
        assert round(a_stats.zscore_on_log2_with_minval, 6) == expected_zscore_with_minval
        assert round(a_stats.zscore_on_log2_with_no_zeroes, 6) == expected_zscore_no_zeroes
