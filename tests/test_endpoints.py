import json
import timeit

import pytest

import vardb_expression_api.vardb_expression_api as vdbe_api
from vardb_expression_api.expression_endpoints import validate_json

from .conftest import TEST_MATRIX_ID
import os


MAX_QUERY_DURATION = 15
MAX_KIQR_CALC_TIME = 15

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

TEST_JSON_INPUT = [
    {"gene_id": SAMPLE_A_INPUT_NAME, "rpkm": SAMPLE_A_INPUT_RPKM},
    {"gene_id": SAMPLE_B_INPUT_NAME, "rpkm": SAMPLE_B_INPUT_RPKM},
    {"gene_id": FAKE_GENE_ID, "rpkm": 0.12},
    {"gene_id": GENE_ID_NOT_EXPECTED_IN_COVERAGE, "rpkm": 0.34},
]

TEST_JSON = json.dumps(TEST_JSON_INPUT)

# GENE_ID_NOT_EXPECTED_IN_COVERAGE is a real gene_id that is expected to be found in
# vardb_schema's gene_models table but is not expected in the gene list for
# 'test_coadread_tumour_v9'(ENSG00000256069 | A2MP1|3)


@pytest.fixture()
def client():
    """ Provides access to the app """
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        client.environ_base['HTTP_USERNAME'] = os.environ['API_USER']
        client.environ_base['HTTP_PASSWORD'] = os.environ['API_PASS']
        client.environ_base['HTTP_AUTHORIZATION'] = client.post('auth/get_token').data.decode(
            'utf-8'
        )

        yield client


@pytest.fixture(scope='session')
def session_client():
    """ Use for queries that take longer to run - run once, do multiple tests """
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        client.environ_base['HTTP_USERNAME'] = os.environ['API_USER']
        client.environ_base['HTTP_PASSWORD'] = os.environ['API_PASS']
        client.environ_base['HTTP_AUTHORIZATION'] = client.post('auth/get_token').data.decode(
            'utf-8'
        )
        yield client


@pytest.fixture(scope='session')
def pak_result(session_client):
    """Takes a relatively long time to run this query, and there are many tests on it,
    so run once, do multiple tests on output."""
    return session_client.post(f'/expression/gene-stats/{TEST_MATRIX_ID}', json=TEST_JSON)


class TestLibraries:
    def test_library_result_status_code_for_success(self, client):
        result = client.get(f'/expression/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == 200

    def test_library_result_count_for_failure(self, client):
        result = client.get(f'/expression/{FAKE_TEST_MATRIX_ID}/libraries')
        assert result.status_code == 404

    def test_library_check_keys(self, client):
        library_json = client.get(f'/expression/{TEST_MATRIX_ID}/libraries').get_json()
        row = library_json['result'][0]
        assert len(row) == 2
        assert 'id' in row
        assert 'library_name' in row

    def test_library_result_count(self, client):
        library_json = client.get(f'/expression/{TEST_MATRIX_ID}/libraries').get_json()
        assert len(library_json['result']) == 386

    def test_library_check_runtime(self, client):
        start = timeit.default_timer()
        result = client.get(f'/expression/{TEST_MATRIX_ID}/libraries')
        stop = timeit.default_timer()
        duration = stop - start
        assert result.status_code == 200
        assert duration < MAX_QUERY_DURATION


class TestGenes:
    def test_gene_result_status_code_for_success(self, client):
        gene_result = client.get(f'/expression/{TEST_MATRIX_ID}/genes')
        assert gene_result.status_code == 200

    def test_gene_result_status_code_for_failure(self, client):
        result = client.get(f'/expression/{FAKE_TEST_MATRIX_ID}/genes')
        assert result.status_code == 404

    def test_gene_result_check_keys(self, client):
        gene_json = client.get(f'/expression/{TEST_MATRIX_ID}/genes').get_json()
        row = gene_json['result'][0]
        assert len(row) == 1
        assert 'gene_id' in row

    def test_gene_result_count(self, client):
        gene_json = client.get(f'/expression/{TEST_MATRIX_ID}/genes').get_json()
        assert len(gene_json['result']) == 19470

    def test_gene_check_runtime(self, client):
        start = timeit.default_timer()
        result = client.get(f'/expression/{TEST_MATRIX_ID}/genes')
        stop = timeit.default_timer()
        duration = stop - start
        assert result.status_code == 200
        assert duration < MAX_QUERY_DURATION


class TestCalculations:
    def test_gene_id_and_rpkm_schema_validator(self, client):
        json_input = """[{"gene_id": "TSPAN6", "rpkm":0.1234}, {"gene_id": "TNMD", "rpkm":0.04}]"""
        json_ok = validate_json(json.loads(json_input))
        assert json_ok

    def test_gene_stats_success_status_code(self, pak_result):
        assert pak_result.status_code == 200

    def test_gene_stats_success_got_num_expected_results(self, pak_result):
        assert len(pak_result.get_json()['result']) == 4

    def test_gene_stats_non_mapped_gene_reported(self, pak_result):
        non_mapped_gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == FAKE_GENE_ID
        ][0]
        assert non_mapped_gene_result['percentile'] is None
        assert non_mapped_gene_result['kiqr'] is None
        assert non_mapped_gene_result['mapped_gene_id'] == 'no mapped gene id found'

    def test_gene_stats_gene_not_in_coverage_reported(self, pak_result):
        not_in_coverage_gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == GENE_ID_NOT_EXPECTED_IN_COVERAGE
        ][0]
        assert not_in_coverage_gene_result['percentile'] is None
        assert not_in_coverage_gene_result['kiqr'] is None
        assert not_in_coverage_gene_result['mapped_gene_id'] == 'no mapped gene id found'

    def test_gene_stats_results_correct_for_genes_in_coverage_sample_a(self, pak_result):
        gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == SAMPLE_A_INPUT_NAME
        ][0]
        assert round(gene_result['percentile'], 2) == SAMPLE_A_PERC
        assert round(gene_result['kiqr'], 2) == SAMPLE_A_KIQR
        assert gene_result['unique_mapped_gene_id_pair'] == SAMPLE_A_ID

    def test_gene_stats_results_correct_for_genes_in_coverage_sample_b(self, pak_result):
        gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == SAMPLE_B_INPUT_NAME
        ][0]
        assert round(gene_result['percentile'], 2) == SAMPLE_B_PERC
        assert round(gene_result['kiqr'], 2) == SAMPLE_B_KIQR
        assert gene_result['unique_mapped_gene_id_pair'] == SAMPLE_B_ID


class TestFindGeneId:
    def test_no_match_runs_ok(self, client):
        result = client.get(f"/expression/find-gene-id/{TEST_MATRIX_ID}/{FAKE_GENE_ID}")
        assert result.get_json()['result'] == []

    def test_matching_external_gene_id(self, client):
        result = client.get(f"/expression/find-gene-id/{TEST_MATRIX_ID}/{SAMPLE_A_INPUT_NAME}")
        assert result.get_json()['result'] == [{'gene_id': SAMPLE_A_ID}]

    def test_matching_cross_referenced_gene_id(self, client):
        result = client.get(f"/expression/find-gene-id/{TEST_MATRIX_ID}/{SAMPLE_A_ENS_ID}")
        assert result.get_json()['result'] == [{'gene_id': SAMPLE_A_ID}]

    def test_find_gene_id_runtime(self, client):
        start = timeit.default_timer()
        result = client.get(f"/expression/find-gene-id/{TEST_MATRIX_ID}/{SAMPLE_A_ENS_ID}")
        stop = timeit.default_timer()
        duration = stop - start
        assert result.status_code == 200
        assert duration < MAX_QUERY_DURATION
