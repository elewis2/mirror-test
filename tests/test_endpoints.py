import datetime
import os
import timeit
from http import HTTPStatus

import pandas as pd
import pytest
import vardb_expression_api.main as vdbe_api
import tests

MAX_QUERY_DURATION = 30
MAX_KIQR_CALC_TIME = 30

TEST_MATRIX_ID = 'tcga_coadread_t_main_matrices_v9'
FAKE_TEST_MATRIX_ID = 'not_real_matrix_id'

SAMPLE_A_INPUT_NAME = 'TSPAN6|7105'
SAMPLE_A_INPUT_RPKM = 8.2072
SAMPLE_A_ID = 'TSPAN6|7105_hg19'
SAMPLE_A_PERC = 1.30
SAMPLE_A_KIQR = -1.00
SAMPLE_A_ENS_ID = 'ENSG00000000003'

SAMPLE_B_INPUT_NAME = 'TNMD|64102'
SAMPLE_B_INPUT_RPKM = 0.0233
SAMPLE_B_ID = 'TNMD|64102_hg19'
SAMPLE_B_PERC = 20.47
SAMPLE_B_KIQR = -0.33

GENE_ID_NOT_EXPECTED_IN_COVERAGE = 'ENSG00000256069'
FAKE_GENE_ID = 'fake_gene_id'

INVALID_USERNAME = 'not_a_username'
INVALID_PASSWORD = 'not_a_password'

BAD_TOKEN = 'BAD_TOKEN'

TEST_JSON_INPUT = {
    'data': [
        {"gene_id": SAMPLE_A_INPUT_NAME, "expression_value": SAMPLE_A_INPUT_RPKM},
        {"gene_id": SAMPLE_B_INPUT_NAME, "expression_value": SAMPLE_B_INPUT_RPKM},
        {"gene_id": FAKE_GENE_ID, "expression_value": 0.12},
        {"gene_id": GENE_ID_NOT_EXPECTED_IN_COVERAGE, "expression_value": 0.34},
    ]
}


# GENE_ID_NOT_EXPECTED_IN_COVERAGE is a real gene_id that is expected to be found in
# vardb_schema's gene_models table but is not expected in the gene list for


@pytest.fixture()
def client():
    """Provides access to the app"""
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        data = {'username': os.environ['API_USER'], 'password': os.environ['API_PASS']}
        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.OK
        client.environ_base['HTTP_AUTHORIZATION'] = result.json['token']
        yield client


@pytest.fixture(scope='session')
def session_client():
    """Use for queries that take longer to run - run once, do multiple tests"""
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        data = {'username': os.environ['API_USER'], 'password': os.environ['API_PASS']}
        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.OK
        client.environ_base['HTTP_AUTHORIZATION'] = result.json['token']
        yield client


@pytest.fixture(scope='session')
def pak_result_multiple_inputs(session_client):
    """Takes a relatively long time to run this query, and there are many tests on it,
    so run once, do multiple tests on output."""

    result = session_client.post(f'/matrices/{TEST_MATRIX_ID}/stats', json=TEST_JSON_INPUT)

    assert result.status_code == HTTPStatus.OK
    return result


@pytest.fixture(scope='session')
def pak_result_single_input(session_client):
    """Takes a relatively long time to run this query, and there are many tests on it,
    so run once, do multiple tests on output."""
    result = session_client.post(
        f'/matrices/{TEST_MATRIX_ID}/genes/{SAMPLE_A_ID}/stats',
        json={"expression_value": SAMPLE_A_INPUT_RPKM},
    )
    assert result.status_code == HTTPStatus.OK
    return result


class TestLibraries:
    def test_library_result_status_code_for_success(self, client):
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == HTTPStatus.OK

    def test_library_result_count_for_failure(self, client):
        result = client.get(f'/matrices/{FAKE_TEST_MATRIX_ID}/libraries')
        assert result.status_code == HTTPStatus.NOT_FOUND

    def test_library_check_keys(self, client):
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == HTTPStatus.OK
        library_json = result.get_json()
        row = library_json['result']['records'][0]
        assert len(row) == 2
        assert 'id' in row
        assert 'library_name' in row

    def test_library_result_count(self, client):
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == HTTPStatus.OK
        library_json = result.get_json()
        assert len(library_json['result']['records']) == 386

    def test_library_check_runtime(self, client):
        start = timeit.default_timer()
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        stop = timeit.default_timer()
        duration = stop - start
        assert result.status_code == HTTPStatus.OK
        assert duration < MAX_QUERY_DURATION


class TestGenes:
    def test_gene_result_status_code_for_success(self, client):
        gene_result = client.get(f'/matrices/{TEST_MATRIX_ID}/genes')
        assert gene_result.status_code == HTTPStatus.OK

    def test_gene_result_status_code_for_failure(self, client):
        result = client.get(f'/matrices/{FAKE_TEST_MATRIX_ID}/genes')
        assert result.status_code == HTTPStatus.NOT_FOUND

    def test_gene_result_check_keys(self, client):
        gene_json = client.get(f'/matrices/{TEST_MATRIX_ID}/genes').get_json()
        row = gene_json['result']['records'][0]
        assert len(row) == 1
        assert 'gene_id' in row

    def test_gene_result_count(self, client):
        gene_json = client.get(f'/matrices/{TEST_MATRIX_ID}/genes').get_json()
        assert len(gene_json['result']['records']) == 19470

    def test_gene_check_runtime(self, client):
        start = timeit.default_timer()
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/genes')
        stop = timeit.default_timer()
        duration = stop - start
        assert result.status_code == HTTPStatus.OK
        assert duration < MAX_QUERY_DURATION


class TestCalculationsOnMultipleInputs:
    def test_gene_stats_success_status_code(self, pak_result_multiple_inputs):
        assert pak_result_multiple_inputs.status_code == HTTPStatus.OK

    def test_gene_stats_success_got_num_expected_results(self, pak_result_multiple_inputs):
        assert len(pak_result_multiple_inputs.get_json()['result']['records']) == 4

    def test_gene_stats_non_mapped_gene_reported(self, pak_result_multiple_inputs):
        non_mapped_gene_result = [
            item
            for item in pak_result_multiple_inputs.get_json()['result']['records']
            if item['input_gene_id'] == FAKE_GENE_ID
        ][0]
        assert str(non_mapped_gene_result['percentile']) == 'nan'
        assert str(non_mapped_gene_result['kiqr']) == 'nan'
        assert non_mapped_gene_result['mapped_gene_id'] == 'no mapped gene id found'

    def test_gene_stats_gene_not_in_coverage_reported(self, pak_result_multiple_inputs):
        not_in_coverage_gene_result = [
            item
            for item in pak_result_multiple_inputs.get_json()['result']['records']
            if item['input_gene_id'] == GENE_ID_NOT_EXPECTED_IN_COVERAGE
        ][0]
        assert str(not_in_coverage_gene_result['percentile']) == 'nan'
        assert str(not_in_coverage_gene_result['kiqr']) == 'nan'
        assert not_in_coverage_gene_result['mapped_gene_id'] == 'no mapped gene id found'

    def test_gene_stats_results_correct_for_genes_in_coverage_sample_a(
        self, pak_result_multiple_inputs
    ):
        gene_result = [
            item
            for item in pak_result_multiple_inputs.get_json()['result']['records']
            if item['input_gene_id'] == SAMPLE_A_INPUT_NAME
        ][0]
        assert round(gene_result['percentile'], 2) == SAMPLE_A_PERC
        assert round(gene_result['kiqr'], 2) == SAMPLE_A_KIQR
        assert gene_result['mapped_gene_id'] == SAMPLE_A_ID

    def test_gene_stats_results_correct_for_genes_in_coverage_sample_b(
        self, pak_result_multiple_inputs
    ):
        gene_result = [
            item
            for item in pak_result_multiple_inputs.get_json()['result']['records']
            if item['input_gene_id'] == SAMPLE_B_INPUT_NAME
        ][0]

        assert round(gene_result['percentile'], 2) == SAMPLE_B_PERC
        assert round(gene_result['kiqr'], 2) == SAMPLE_B_KIQR
        assert gene_result['mapped_gene_id'] == SAMPLE_B_ID

    def test_gene_stats_results_runtime(self, client):

        test_values_path = os.path.join(tests.__path__[0], 'tcga_test_values.csv')

        df = pd.read_csv(test_values_path, names=['gene_id', 'expression_value'])
        input_data = df.to_dict(orient='records')

        start = datetime.datetime.now()
        stats = client.post(
            f'/matrices/{TEST_MATRIX_ID}/stats',
            json={"data": input_data},
        )
        assert stats.status_code == HTTPStatus.OK
        total = datetime.datetime.now() - start

        result_df = pd.DataFrame(stats.json['result']['records'])

        # check that the external gene ids have all been mapped successfully
        # to the gene ids used in the matrix

        external_gene_ids_df = result_df[result_df['input_gene_id'].str.find('_hg19') == -1]

        assert 'no mapped gene id found' not in external_gene_ids_df.mapped_gene_id.to_list()

        # check that the cross referenced gene ids have all been mapped successfully to
        # the gene ids used in the matrix

        assert 'no mapped gene id found' not in external_gene_ids_df.mapped_gene_id.to_list()

        assert result_df.shape[0] == 300
        assert total.total_seconds() < 25


class TestCalculationsOnSingleInput:
    def test_single_input_gene_stats_success_status_code(self, client):
        result = client.post(
            f'/matrices/{TEST_MATRIX_ID}/genes/{SAMPLE_A_ID}/stats',
            json={"expression_value": SAMPLE_A_INPUT_RPKM},
        )

        assert result.status_code == HTTPStatus.OK

    def test_single_input_gene_stats_success_got_num_expected_results(self, client):
        result = client.post(
            f'/matrices/{TEST_MATRIX_ID}/genes/{SAMPLE_A_ID}/stats',
            json={"expression_value": SAMPLE_A_INPUT_RPKM},
        )
        assert result.status_code == HTTPStatus.OK
        assert len(result.get_json()['result']['records']) == 1

    def test_single_input_gene_stats_sample_a_percentile_ok(self, client):
        result = client.post(
            f'/matrices/{TEST_MATRIX_ID}/genes/{SAMPLE_A_ID}/stats',
            json={"expression_value": SAMPLE_A_INPUT_RPKM},
        )
        print(result)
        assert result.status_code == HTTPStatus.OK
        assert round(result.get_json()['result']['records'][0]['percentile'], 2) == SAMPLE_A_PERC

    def test_single_input_gene_stats_sample_a_kiqr_ok(self, client):
        result = client.post(
            f'/matrices/{TEST_MATRIX_ID}/genes/{SAMPLE_A_ID}/stats',
            json={"expression_value": SAMPLE_A_INPUT_RPKM},
        )
        assert result.status_code == HTTPStatus.OK
        assert round(result.get_json()['result']['records'][0]['kiqr'], 2) == SAMPLE_A_KIQR

    def test_single_input_gene_stats_sample_b_percentile_ok(self, client):
        result = client.post(
            f'/matrices/{TEST_MATRIX_ID}/genes/{SAMPLE_B_ID}/stats',
            json={"expression_value": SAMPLE_B_INPUT_RPKM},
        )
        assert result.status_code == HTTPStatus.OK
        assert round(result.get_json()['result']['records'][0]['percentile'], 2) == SAMPLE_B_PERC

    def test_single_input_gene_stats_sample_b_kiqr_ok(self, client):
        result = client.post(
            f'/matrices/{TEST_MATRIX_ID}/genes/{SAMPLE_B_ID}/stats',
            json={"expression_value": SAMPLE_B_INPUT_RPKM},
        )
        assert result.status_code == HTTPStatus.OK
        assert round(result.get_json()['result']['records'][0]['kiqr'], 2) == SAMPLE_B_KIQR


class TestFindGeneId:
    def test_no_match_runs_ok(self, client):
        result = client.get(f"/matrices/{TEST_MATRIX_ID}/gene-mapping/{FAKE_GENE_ID}")
        assert result.status_code == HTTPStatus.OK
        assert result.get_json()['result'] == []

    def test_matching_external_gene_id(self, client):
        result = client.get(f"/matrices/{TEST_MATRIX_ID}/gene-mapping/{SAMPLE_A_INPUT_NAME}")
        assert result.status_code == HTTPStatus.OK
        assert result.get_json()['result'] == [{'gene_id': SAMPLE_A_ID}]

    def test_matching_cross_referenced_gene_id(self, client):
        result = client.get(f"/matrices/{TEST_MATRIX_ID}/gene-mapping/{SAMPLE_A_ENS_ID}")
        assert result.status_code == HTTPStatus.OK
        assert result.get_json()['result'] == [{'gene_id': SAMPLE_A_ID}]

    def test_find_gene_id_runtime(self, client):
        start = timeit.default_timer()
        result = client.get(f"/matrices/{TEST_MATRIX_ID}/gene-mapping/{SAMPLE_A_ENS_ID}")
        stop = timeit.default_timer()
        duration = stop - start
        assert result.status_code == HTTPStatus.OK
        assert duration < MAX_QUERY_DURATION


class TestToken:
    def test_bad_token(self, client):
        client.environ_base['HTTP_AUTHORIZATION'] = BAD_TOKEN
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == HTTPStatus.UNAUTHORIZED

    def test_invalid_credentials(self, client):
        data = {'username': INVALID_USERNAME, 'password': INVALID_PASSWORD}
        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.UNAUTHORIZED

    def test_token_successful(self, client):
        data = {'username': os.environ['API_USER'], 'password': os.environ['API_PASS']}
        token_result = client.post('token', json=data)
        assert token_result.status_code == HTTPStatus.OK
        client.environ_base['HTTP_AUTHORIZATION'] = token_result.json['token']
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == HTTPStatus.OK

    def test_valid_credentials(self, client):
        data = {'username': os.environ['API_USER'], 'password': os.environ['API_PASS']}
        result = client.post('token', json=data)
        assert result.status_code == HTTPStatus.OK
