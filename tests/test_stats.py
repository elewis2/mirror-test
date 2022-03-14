"""
Tests the funcs in db/stats.py.
 """


from http import HTTPStatus
import pytest
import pandas as pd
from vardb_expression_api import db
from vardb_expression_api.db.stats import do_stats_on_input_df, do_stats_on_input_analysis_id
from vardb_schema.tools.connection_tools import get_session_id


@pytest.fixture()
def session_id():
    s_id = get_session_id()
    return f'stats_test_{s_id}'


@pytest.fixture()
def matrix_expvals(session_id):
    return f'{session_id}_matrix_expvals'


@pytest.fixture()
def matrix_quartiles(session_id):
    return f'{session_id}_matrix_quartiles'


@pytest.fixture()
def matrix_genes(session_id):
    return f'{session_id}_matrix_genes'


@pytest.fixture()
def matrix_genestats(session_id):
    return f'{session_id}_matrix_genestats'


@pytest.fixture()
def gene_models(session_id):
    return f'{session_id}_gene_models'


@pytest.fixture()
def gene_xref(session_id):
    return f'{session_id}_gene_xref'


@pytest.fixture()
def stored_expvals(session_id):
    return f'{session_id}_stored_expvals'


@pytest.fixture()
def matrix_genefuncs(session_id):
    return f'{session_id}_matrix_genefuncs'


@pytest.fixture()
def stats_conn(
    test_app,
    matrix_genes,
    gene_models,
    gene_xref,
    matrix_expvals,
    matrix_quartiles,
    stored_expvals,
    matrix_genefuncs,
    matrix_genestats,
):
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
                    expression_value float
                );

                create temp table {matrix_quartiles}
                (
                    matrix_id text,
                    gene_id text,
                    expression_value_q1 float,
                    expression_value_q2 float,
                    expression_value_q3 float
                );

                create temp table {matrix_genes}
                (matrix_id text, gene_id text);

                create temp table {gene_models}
                (id text, external_gene_id text);

                create temp table {gene_xref}
                (id text, to_gene_id text, from_gene_id text);

                create temp table {stored_expvals}
                (analysis_id text, gene_id text, tpm float);

                create temp table {matrix_genefuncs}
                (
                    matrix_id text,
                    gene_id text,
                    expression_value_avg float,
                    expression_value_stddev float
                );

                create temp table {matrix_genestats}
                (
                    matrix_id text, gene_id text, stat_type text, stat_value float
                )
            """
            )
            yield conn


@pytest.fixture()
def prep_db(
    stats_conn,
    matrix_quartiles,
    matrix_expvals,
    gene_models,
    gene_xref,
    matrix_genes,
    stored_expvals,
    matrix_genefuncs,
    matrix_genestats,
):

    # prep gene records
    stats_conn.execute(
        f"""
                insert into {gene_xref} values ('C,X', 'C', 'X');
                insert into {gene_models} values
                    ('C.1', 'C'),
                    ('X.2', 'X'),
                    ('A', 'A');
    """
    )

    matrix_id = 'test_matrix1'
    stats_conn.execute(
        f"""
                insert into {matrix_quartiles} values
                    ('{matrix_id}', 'A', 10, 20, 30),
                    ('{matrix_id}', 'B', 10, 20, 30),
                    ('{matrix_id}', 'C', 10, 20, 30);
                insert into {matrix_genefuncs} values
                    ('{matrix_id}', 'A', 20, 10),
                    ('{matrix_id}', 'B', 20, 10),
                    ('{matrix_id}', 'C', 20, 10);
                insert into {matrix_expvals} values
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
                    ('{matrix_id}', 'C', 30);
                insert into {matrix_genes} values
                    ('{matrix_id}', 'A'),
                    ('{matrix_id}', 'B'),
                    ('{matrix_id}', 'C');
            """
    )

    matrix_id = 'test_matrix2'
    stats_conn.execute(
        f"""
                insert into {matrix_quartiles} values
                    ('{matrix_id}', 'X', 1, 2, 3),
                    ('{matrix_id}', 'Y', 1, 2, 3);
                insert into {matrix_genefuncs} values
                    ('{matrix_id}', 'X', 2, 1),
                    ('{matrix_id}', 'Y', 2, 1);
                insert into {matrix_expvals} values
                    ('{matrix_id}', 'X', 1),
                    ('{matrix_id}', 'X', 2),
                    ('{matrix_id}', 'X', 3),
                    ('{matrix_id}', 'X', 4),
                    ('{matrix_id}', 'X', 5),
                    ('{matrix_id}', 'Y', 1),
                    ('{matrix_id}', 'Y', 2),
                    ('{matrix_id}', 'Y', 3);
                insert into {matrix_genes} values ('{matrix_id}', 'X'), ('{matrix_id}', 'Y');
            """
    )

    matrix_id = 'test_(matrix3)'
    analysis_id = 'test_analysis_id'
    stats_conn.execute(
        f"""
                insert into {matrix_quartiles} values
                    ('{matrix_id}', 'A', 10, 20, 30),
                    ('{matrix_id}', 'B', 10, 20, 30),
                    ('{matrix_id}', 'C', 10, 20, 30);
                insert into {matrix_genefuncs} values
                    ('{matrix_id}', 'A', 20, 10),
                    ('{matrix_id}', 'B', 20, 10),
                    ('{matrix_id}', 'C', 20, 10);
                insert into {matrix_expvals} values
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
                    ('{matrix_id}', 'C', 30);
                insert into {matrix_genes} values
                    ('{matrix_id}', 'A'),
                    ('{matrix_id}', 'B'),
                    ('{matrix_id}', 'C');
                insert into {stored_expvals} values
                    ('{analysis_id}', 'A', 10),
                    ('{analysis_id}', 'B', 20),
                    ('{analysis_id}', 'C', 30);
            """
    )


class TestStatsE2E:
    def test_do_stats_on_empty_input_df(
        self,
        stats_conn,
        prep_db,
        matrix_expvals,
        matrix_genes,
        matrix_quartiles,
        matrix_genefuncs,
        gene_models,
        matrix_genestats,
        gene_xref,
    ):
        df = pd.DataFrame(columns=['gene_id', 'expression_value'])
        stats = do_stats_on_input_df(
            df=df,
            conn=stats_conn,
            matrix_id='test_matrix1',
            matrix_expvals=matrix_expvals,
            matrix_genes=matrix_genes,
            matrix_quartiles=matrix_quartiles,
            matrix_genefuncs=matrix_genefuncs,
            gene_xref=gene_xref,
            gene_model=gene_models,
            matrix_genestats=matrix_genestats,
        )
        assert stats.empty

    def test_do_stats_on_input_df_with_data(
        self,
        stats_conn,
        prep_db,
        matrix_expvals,
        matrix_genes,
        matrix_quartiles,
        matrix_genefuncs,
        gene_models,
        matrix_genestats,
        gene_xref,
    ):
        df = pd.DataFrame([['A', 1], ['B', 2], ['C', 3]], columns=['gene_id', 'expression_value'])
        stats = do_stats_on_input_df(
            df=df,
            conn=stats_conn,
            matrix_id='test_matrix1',
            matrix_expvals=matrix_expvals,
            matrix_genes=matrix_genes,
            matrix_quartiles=matrix_quartiles,
            matrix_genefuncs=matrix_genefuncs,
            gene_xref=gene_xref,
            gene_model=gene_models,
            matrix_genestats=matrix_genestats,
        )
        assert stats.percentile.unique().tolist() == [0.0]
        assert stats.unique_mapped_gene_id_pair.tolist() == ['A,A', 'B,B', 'C,C']

    def test_do_stats_on_input_df_with_wrong_matrix_id(
        self,
        stats_conn,
        prep_db,
        matrix_expvals,
        matrix_genes,
        matrix_quartiles,
        matrix_genefuncs,
        matrix_genestats,
        gene_models,
        gene_xref,
    ):
        df = pd.DataFrame([['A', 1], ['B', 2], ['C', 3]], columns=['gene_id', 'expression_value'])
        stats = do_stats_on_input_df(
            df=df,
            conn=stats_conn,
            matrix_id='test_matrix2',
            matrix_expvals=matrix_expvals,
            matrix_genes=matrix_genes,
            matrix_quartiles=matrix_quartiles,
            matrix_genefuncs=matrix_genefuncs,
            gene_xref=gene_xref,
            gene_model=gene_models,
            matrix_genestats=matrix_genestats,
        )

        assert stats.mapped_gene_id.tolist() == [
            'no mapped gene id found',
            'no mapped gene id found',
            'X',
        ]
        assert [str(item) for item in stats.percentile.tolist()] == [
            'nan',
            'nan',
            '50.0',
        ]

    def test_do_stats_on_input_df_with_matrix_id_with_parentheses(
        self,
        stats_conn,
        prep_db,
        matrix_expvals,
        matrix_genes,
        matrix_quartiles,
        matrix_genefuncs,
        gene_models,
        matrix_genestats,
        gene_xref,
    ):
        df = pd.DataFrame([['A', 1], ['B', 2], ['C', 3]], columns=['gene_id', 'expression_value'])
        try:
            stats = do_stats_on_input_df(
                df=df,
                conn=stats_conn,
                matrix_id='test_(matrix3)',
                matrix_expvals=matrix_expvals,
                matrix_genes=matrix_genes,
                matrix_genefuncs=matrix_genefuncs,
                matrix_quartiles=matrix_quartiles,
                gene_xref=gene_xref,
                matrix_genestats=matrix_genestats,
                gene_model=gene_models,
            )
            assert True
        except Exception:
            assert False

    def test_do_stats_on_input_analysis_id(
        self,
        stats_conn,
        prep_db,
        matrix_expvals,
        matrix_genes,
        matrix_quartiles,
        matrix_genefuncs,
        gene_models,
        matrix_genestats,
        gene_xref,
        stored_expvals,
    ):
        stats = do_stats_on_input_analysis_id(
            analysis_id='test_analysis_id',
            conn=stats_conn,
            matrix_id='test_(matrix3)',
            matrix_expvals=matrix_expvals,
            matrix_genes=matrix_genes,
            matrix_quartiles=matrix_quartiles,
            matrix_genefuncs=matrix_genefuncs,
            gene_model=gene_models,
            rsem_data=stored_expvals,
            matrix_genestats=matrix_genestats,
            gene_xref=gene_xref,
        )

        gene_mapping = stats.unique_mapped_gene_id_pair.unique().tolist()
        gene_mapping.sort()
        assert gene_mapping == ['A,A', 'B,B', 'C,C']

        assert stats[stats.input_gene_id == 'A'].iloc[0]['kiqr'] == -0.5
        assert stats[stats.input_gene_id == 'B'].iloc[0]['kiqr'] == 0.0
        assert stats[stats.input_gene_id == 'C'].iloc[0]['kiqr'] == 0.5
        assert stats[stats.input_gene_id == 'A'].iloc[0]['percentile'] == 10
        assert stats[stats.input_gene_id == 'B'].iloc[0]['percentile'] == 50
        assert stats[stats.input_gene_id == 'C'].iloc[0]['percentile'] == 50
        assert stats[stats.input_gene_id == 'A'].iloc[0]['zscore'] == -1
        assert stats[stats.input_gene_id == 'B'].iloc[0]['zscore'] == 0.0
        assert stats[stats.input_gene_id == 'C'].iloc[0]['zscore'] == 1
