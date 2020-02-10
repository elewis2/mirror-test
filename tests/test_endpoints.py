import os
import pytest

import vardb_expression_api.vardb_expression_api as vdbe_api

# from vardb_expression_api import get_test_app
import flask

TEST_MATRIX_ID = 'test_coadread_tumour_v9'


@pytest.fixture
def client():
    vdbe_api.app.config['TESTING'] = True
    with vdbe_api.app.test_client() as client:
        yield client


class TestLibraries:
    def test_library_result_count(self, client):
        library_json = client.get(f'/matrices/{TEST_MATRIX_ID}/libraries').get_json()
        assert len(library_json['result']) == 386


class TestGenes:
    def test_gene_result_count(self, client):
        gene_json = client.get(f'/matrices/{TEST_MATRIX_ID}/genes').get_json()
        assert len(gene_json['result']) == 18373
