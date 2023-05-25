"""
Tests the sql in gene_mapping_sql.py.
 """
import pytest
from vardb_expression_api import db
from sqlalchemy import text
from vardb_expression_api.db.gene_mapping_sql import CREATE_GENE_MAP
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
def genemap_conn(test_app, sft):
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


def run_genemapping(conn, sft, matrix_id, test_input, test_output):
    conn.execute(
        text(
            CREATE_GENE_MAP.format(
                tablename=test_output,
                matrix_genes=sft.matrix_genes,
                gene_model=sft.gene_models,
                gene_xref=sft.gene_xref,
                raw_input_table=test_input,
            ),
        ),
        {'matrix_id': matrix_id},
    )

    output = conn.execute(text(f'select * from {test_output};')).fetchall()
    return output


class TestGeneMapping:
    def test_nonempty_output_has_expected_columns(self, genemap_conn, sft):
        test_id = get_session_id()
        test_input = f'input_{test_id}'
        test_output = f'output_{test_id}'
        matrix_id = f'matrix_{test_id}'

        with genemap_conn.begin():
            genemap_conn.execute(
                text(
                    f"""
                create temp table {test_input} (gene_id text, expression_value float);
                insert into {test_input} values ('A', 1.0);
                insert into {sft.matrix_genes} (matrix_id, gene_id) values ('{matrix_id}', 'A');
            """
                )
            )
        with genemap_conn.begin():
            output = run_genemapping(genemap_conn, sft, matrix_id, test_input, test_output)
        assert len(output) > 0

    def test_match_found_on_gene_id(self, genemap_conn, sft):
        test_id = get_session_id()
        test_input = f'input_{test_id}'
        test_output = f'output_{test_id}'
        matrix_id = f'matrix_{test_id}'

        with genemap_conn.begin():
            genemap_conn.execute(
                text(
                    f"""
                create temp table {test_input} (gene_id text, expression_value float);
                insert into {test_input} values ('A', 1.0);
                insert into {sft.matrix_genes} (matrix_id, gene_id) values ('{matrix_id}', 'A');
            """
                )
            )
        with genemap_conn.begin():
            output = run_genemapping(genemap_conn, sft, matrix_id, test_input, test_output)
        assert len(output) == 1
        matches = {
            item._mapping['input_gene_id']: item._mapping['mapped_gene_id'] for item in output
        }
        assert matches['A'] == 'A'

    def test_unmatched_gene_has_no_match(self, session_id, genemap_conn, sft):
        test_id = get_session_id()
        test_input = f'input_{test_id}'
        test_output = f'output_{test_id}'
        matrix_id = f'matrix_{test_id}'

        with genemap_conn.begin():
            genemap_conn.execute(
                text(
                    f"""
                create temp table {test_input} (gene_id text, expression_value float);
                insert into {test_input} values ('unmatchable_gene', 1.0);
                insert into {sft.matrix_genes} (matrix_id, gene_id) values ('{matrix_id}', 'A');
            """
                )
            )
        with genemap_conn.begin():
            output = run_genemapping(genemap_conn, sft, matrix_id, test_input, test_output)
        assert len(output) == 1
        matches = {
            item._mapping['input_gene_id']: item._mapping['mapped_gene_id'] for item in output
        }
        assert matches['unmatchable_gene'] == 'no mapped gene id found'

    def test_finds_a_match_in_cross_reference(self, session_id, genemap_conn, sft):
        test_id = get_session_id()
        test_input = f'input_{test_id}'
        test_output = f'output_{test_id}'
        matrix_id = f'matrix_{test_id}'

        with genemap_conn.begin():
            genemap_conn.execute(
                text(
                    f"""
            create temp table {test_input} (gene_id text, expression_value float);
            insert into {test_input} values ('Y', 3.0);
            insert into {sft.matrix_genes} (matrix_id, gene_id) values ('{matrix_id}', 'X');
            insert into {sft.gene_xref} (id, to_gene_id, from_gene_id) values ('Y,X', 'Y', 'X');
        """
                )
            )
        with genemap_conn.begin():
            output = run_genemapping(genemap_conn, sft, matrix_id, test_input, test_output)
        assert len(output) == 1
        matches = {
            item._mapping['input_gene_id']: item._mapping['mapped_gene_id'] for item in output
        }
        assert matches['Y'] == 'X'

    def test_finds_an_exact_match_to_an_external_gene_id(self, session_id, genemap_conn, sft):
        test_id = get_session_id()
        test_input = f'input_{test_id}'
        test_output = f'output_{test_id}'
        matrix_id = f'matrix_{test_id}'
        with genemap_conn.begin():
            genemap_conn.execute(
                text(
                    f"""
            create temp table {test_input} (gene_id text, expression_value float);
            insert into {test_input} values ('B', 3.0);
            insert into {sft.matrix_genes} (matrix_id, gene_id) values ('{matrix_id}', 'B.1');
            insert into {sft.gene_models} (id, external_gene_id) values ('B.1', 'B'), ('B.2', 'B');
        """
                )
            )
        with genemap_conn.begin():
            output = run_genemapping(genemap_conn, sft, matrix_id, test_input, test_output)
        assert len(output) == 1
        matches = {
            item._mapping['input_gene_id']: item._mapping['mapped_gene_id'] for item in output
        }
        assert matches['B'] == 'B.1'

    def test_finds_a_match_on_shared_external_gene_id(self, session_id, genemap_conn, sft):
        test_id = get_session_id()
        test_input = f'input_{test_id}'
        test_output = f'output_{test_id}'
        matrix_id = f'matrix_{test_id}'
        with genemap_conn.begin():
            genemap_conn.execute(
                text(
                    f"""
            create temp table {test_input} (gene_id text, expression_value float);
            insert into {test_input} values ('C.1', 3.0);
            insert into {sft.matrix_genes} (matrix_id, gene_id) values ('{matrix_id}', 'C.2');
            insert into {sft.gene_models} (id, external_gene_id) values ('C.2', 'C'), ('C.1', 'C');
        """
                )
            )
        with genemap_conn.begin():
            output = run_genemapping(genemap_conn, sft, matrix_id, test_input, test_output)
        assert len(output) == 1
        matches = {
            item._mapping['input_gene_id']: item._mapping['mapped_gene_id'] for item in output
        }
        assert matches['C.1'] == 'C.2'

    def test_finds_all_matches(self, session_id, genemap_conn, sft):
        test_id = get_session_id()
        test_input = f'input_{test_id}'
        test_output = f'output_{test_id}'
        matrix_id = f'matrix_{test_id}'
        with genemap_conn.begin():
            genemap_conn.execute(
                text(
                    f"""
            create temp table {test_input} (gene_id text, expression_value float);
            insert into {test_input} values ('D.1', 3.0);
            insert into {sft.matrix_genes} (matrix_id, gene_id) values
                ('{matrix_id}', 'D.1'),
                ('{matrix_id}', 'D.2'),
                ('{matrix_id}', 'D.3'),
                ('{matrix_id}', 'D_to_gene_id');
            insert into {sft.gene_models} (id, external_gene_id) values
                ('D.1', 'D_ext_id'),
                ('D.2', 'D_ext_id'),
                ('D.3', 'D.1'),
                ('D_to_gene_id', 'C');
            insert into {sft.gene_xref} (id, to_gene_id, from_gene_id) values
                ('D.1,D_to_gene_id', 'D.1', 'D_to_gene_id');
        """
                )
            )
        with genemap_conn.begin():
            output = run_genemapping(genemap_conn, sft, matrix_id, test_input, test_output)
        matches = [item.unique_mapped_gene_id_pair for item in output]
        matches.sort()
        assert matches == ['D.1,D.1', 'D.2,D.1', 'D.3,D.1', 'D_to_gene_id,D.1']
