import pytest
import timeit
import json
import vardb_expression_api.vardb_expression_api as vdbe_api
from vardb_expression_api.expression_calculations import validate_json

MAX_DURATION = 5
MAX_KIQR_CALC_TIME = 15

TEST_MATRIX_ID = 'test_coadread_tumour_v9'
FAKE_TEST_MATRIX_ID = 'not_real_matrix_id'

GENE_ID_NOT_EXPECTED_IN_COVERAGE = 'ENSG00000256069'
FAKE_GENE_ID = 'fake_gene_id'

TEST_JSON_INPUT = (
    """[{"gene_id": "ENSG00000000003", "rpkm":8.2072},
{"gene_id": """
    + f'"{FAKE_GENE_ID}"'
    + """, "rpkm":8.2072},
{"gene_id": "ENSG00000000005", "rpkm":0.0233},
{"gene_id": """
    + f'"{GENE_ID_NOT_EXPECTED_IN_COVERAGE}"'
    + """, "rpkm":0.0233}]"""
)


# the last gene id is real but not expected in the gene list for 'test_coadread_tumour_v9':
# ENSG00000256069 | A2MP1|3


@pytest.fixture()
def client():
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        yield client


@pytest.fixture(scope='session')
def session_client():
    """ Use for queries that take longer to run - run once, do multiple tests """
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        yield client


@pytest.fixture(scope='session')
def pak_result(session_client):
    """ Takes a relatively long time to run this query, and there are many tests on it,
    so run once, do multiple tests on output. """
    return session_client.get(
        f"""/expression_calculations/percentile_and_kiqr/{TEST_MATRIX_ID}/{TEST_JSON_INPUT}"""
    )


class TestLibraries:
    def test_library_result_status_code(self, client):
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == 200

    def test_library_result_count_for_fake_id(self, client):
        result = client.get(f'/matrices/{FAKE_TEST_MATRIX_ID}/libraries')
        assert result.status_code == 404

    def test_library_check_keys(self, client):
        library_json = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries').get_json()
        keys = library_json['result'][0].keys()
        assert keys.__len__() == 2
        assert keys.__contains__('id')
        assert keys.__contains__('library_name')

    def test_library_result_count(self, client):
        library_json = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries').get_json()
        assert len(library_json['result']) == 386

    def test_library_check_runtime(self, client):
        start = timeit.default_timer()
        library_json = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries').get_json()
        stop = timeit.default_timer()
        duration = stop - start
        assert duration < MAX_DURATION


class TestGenes:
    def test_gene_result_status_code(self, client):
        gene_result = client.get(f'/matrices/{TEST_MATRIX_ID}/genes')
        assert gene_result.status_code == 200

    def test_gene_result_status_code_for_fake_id(self, client):
        result = client.get(f'/matrices/{FAKE_TEST_MATRIX_ID}/genes')
        assert result.status_code == 404

    def test_gene_result_check_keys(self, client):
        gene_json = client.get(f'/matrices/{TEST_MATRIX_ID}/genes').get_json()
        keys = gene_json['result'][0].keys()
        assert keys.__len__() == 1
        assert keys.__contains__('gene_id')

    def test_gene_result_count(self, client):
        gene_json = client.get(f'/matrices/{TEST_MATRIX_ID}/genes').get_json()
        assert len(gene_json['result']) == 18373

    def test_gene_check_runtime(self, client):
        start = timeit.default_timer()
        gene_json = client.get(f'/matrices/{TEST_MATRIX_ID}/genes').get_json()
        stop = timeit.default_timer()
        duration = stop - start
        assert duration < MAX_DURATION


class TestCalculations:
    def test_gene_id_and_rpkm_schema_validator(self, client):
        json_input = """[{"gene_id": "TSPAN6", "rpkm":0.1234}, {"gene_id": "TNMD", "rpkm":0.04}]"""
        json_ok = validate_json(json.loads(json_input))
        assert json_ok

    def test_percentile_and_kiqr_success_status_code(self, pak_result):
        assert pak_result.status_code == 200

    def test_percentile_and_kiqr_success_got_num_expected_results(self, pak_result):
        assert len(pak_result.get_json()['result']) == 4

    def test_percentile_and_kiqr_non_mapped_gene_reported(self, pak_result):
        non_mapped_gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == FAKE_GENE_ID
        ][0]
        assert non_mapped_gene_result['percentile'] is None
        assert non_mapped_gene_result['kiqr'] is None
        assert non_mapped_gene_result['mapped_gene_id'] == 'no mapped gene id found'

    def test_percentile_and_kiqr_gene_not_in_coverage_reported(self, pak_result):
        not_in_coverage_gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == GENE_ID_NOT_EXPECTED_IN_COVERAGE
        ][0]
        assert not_in_coverage_gene_result['percentile'] is None
        assert not_in_coverage_gene_result['kiqr'] is None
        assert (
            not_in_coverage_gene_result['unique_mapped_gene_id_pair']
            == 'no coverage data in this matrix'
        )

    def test_percentile_and_kiqr_results_correct_for_genes_in_coverage(self, pak_result):
        gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == 'ENSG00000000003'
        ][0]
        assert round(gene_result['percentile'], 2) == 1.30
        assert round(gene_result['kiqr'], 2) == -1.05
        assert gene_result['unique_mapped_gene_id_pair'] == 'ENSG00000000003_TSPAN6|7105'

    def test_percentile_and_kiqr_results_correct_for_genes_in_coverage_second_sample(
        self, pak_result
    ):
        gene_result = [
            item
            for item in pak_result.get_json()['result']
            if item['input_gene_id'] == 'ENSG00000000005'
        ][0]
        assert round(gene_result['percentile'], 2) == 20.47
        assert round(gene_result['kiqr'], 2) == -0.48
        assert gene_result['unique_mapped_gene_id_pair'] == 'ENSG00000000005_TNMD|64102'

    def test_percentile_and_kiqr_runtime(self, client):
        start = timeit.default_timer()
        client.get(
            f"""/expression_calculations/percentile_and_kiqr/{TEST_MATRIX_ID}/{TEST_JSON_INPUT}"""
        )
        stop = timeit.default_timer()
        duration = stop - start
        assert duration < MAX_KIQR_CALC_TIME
