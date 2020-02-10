import os
import pytest

import vardb_expression_api
import flask



@pytest.fixture
def client():
    print('test')
    vardb_expression_api.app.config['TESTING'] = True
    with vardb_expression_api.app.test_client() as client:

        # with vardb_expression_api.app.app_context():
        #    vardb_expression_api.init_db()
        yield client

    os.close(db_fd)
    os.unlink(vardb_expression_api.app.config['DATABASE'])


class TestLibraries:
    def test_first_test(self):
        print('hello world')
        return True

    def test_second_test(client):
        import pdb

        pdb.set_trace()
        rv = client.get('/')
        import pdb

        pdb.set_trace()
        assert False

    def test_third_test(client):