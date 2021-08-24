"""
Tests the funcs in db/stats.py.
 """

# TODO: add tests for analysis_id


from http import HTTPStatus
import pytest
import pandas as pd
from vardb_expression_api import db
from vardb_expression_api.db.stats import do_stats_on_input_df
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
def gene_models(session_id):
    return f'{session_id}_gene_models'


@pytest.fixture()
def gene_xref(session_id):
    return f'{session_id}_gene_xref'


@pytest.fixture()
def stats_conn(test_app, matrix_genes, gene_models, gene_xref, matrix_expvals, matrix_quartiles):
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
            """
            )
            yield conn


@pytest.fixture()
def prep_db(stats_conn, matrix_quartiles, matrix_expvals, gene_models, gene_xref, matrix_genes):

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
    stats_conn.execute(
        f"""
                insert into {matrix_quartiles} values
                    ('{matrix_id}', 'X', 1, 2, 3),
                    ('{matrix_id}', 'Y', 1, 2, 3);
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


class TestStatsE2E:
    def test_do_stats_on_empty_input_df(
        self,
        stats_conn,
        prep_db,
        matrix_expvals,
        matrix_genes,
        matrix_quartiles,
        gene_models,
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
            gene_xref=gene_xref,
            gene_model=gene_models,
        )
        assert stats.empty

    def test_do_stats_on_input_df_with_data(
        self,
        stats_conn,
        prep_db,
        matrix_expvals,
        matrix_genes,
        matrix_quartiles,
        gene_models,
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
            gene_xref=gene_xref,
            gene_model=gene_models,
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
            gene_xref=gene_xref,
            gene_model=gene_models,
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
        gene_models,
        gene_xref,
    ):
        df = pd.DataFrame([['A', 1], ['B', 2], ['C', 3]], columns=['gene_id', 'expression_value'])
        stats = do_stats_on_input_df(
            df=df,
            conn=stats_conn,
            matrix_id='test_(matrix3)',
            matrix_expvals=matrix_expvals,
            matrix_genes=matrix_genes,
            matrix_quartiles=matrix_quartiles,
            gene_xref=gene_xref,
            gene_model=gene_models,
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
