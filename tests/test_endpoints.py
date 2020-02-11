import os
import pytest
import timeit
import vardb_expression_api.vardb_expression_api as vdbe_api

# from vardb_expression_api import get_test_app
import flask

MAX_DURATION = 5
TEST_MATRIX_ID = 'test_coadread_tumour_v9'
FAKE_TEST_MATRIX_ID = 'not_real_matrix_id'


@pytest.fixture
def client():
    """ Provides access to the app """
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        yield client


class TestLibraries:
    def test_library_result_status_code_for_success(self, client):
        result = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries')
        assert result.status_code == 200

    def test_library_result_count_for_failure(self, client):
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
    def test_gene_result_status_code_for_success(self, client):
        gene_result = client.get(f'/matrices/{TEST_MATRIX_ID}/genes')
        assert gene_result.status_code == 200

    def test_gene_result_status_code_for_failure(self, client):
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
