""" Defines pytest elements used in more than one test file """
from unittest import mock
import argparse
import sys
import subprocess
import os

import datetime


import pytest
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import create_engine
from vardb_schema import config
from vardb_schema.tools.connection_tools import get_url


TEST_MATRIX_ID = 'tcga_coadread_t_main_matrices_v9'


def pytest_addoption(parser):

    """
    Defines possible command line arguments
    """
    parser.addoption("--username", default=os.environ.get('VDB_USER'), help="gateway username")
    parser.addoption(
        "--password", default=os.environ.get('VDB_PASS'), help="password for gateway user"
    )
    parser.addoption("--echo", default=False, help="echo param for create_engine")
    parser.addoption(
        "--host", default=config.DEFAULT_HAWQ_HOST, help="non-default host to use, if any"
    )
    parser.addoption(
        "--port", default=config.DEFAULT_HAWQ_PORT, help="non-default port to use, if any"
    )
    parser.addoption(
        "--database",
        default=config.DEFAULT_HAWQ_DATABASE,
        help="non-default database to use, if any",
    )
    parser.addoption(
        "--drivername",
        default=config.DEFAULT_HAWQ_DRIVERNAME,
        help="non-default drivername to use, if any",
    )
    parser.addoption(
        "--hdfs_dir", default=config.HDFS_DIR, help="hdfs_dir to use, if hdfs tests should be run"
    )
    parser.addoption(
        "--scratch_dir",
        default=config.SCRATCH_DIR,
        help="hdfs_dir to use, if hdfs tests should be run",
    )


@pytest.fixture(scope='session')
def id_str(request):
    return ''.join(str(datetime.datetime.now().timestamp()).split('.'))


@pytest.fixture(scope='session')
def hdfs_dir(request, id_str):
    hdfs_dir = request.config.getoption("hdfs_dir")
    if hdfs_dir is None:
        pytest.skip()
    dirname = os.path.join('/', hdfs_dir)
    try:
        proc = subprocess.run(args=['hdfs', 'dfs', '-test', '-d', dirname])
        if proc.returncode == 0:
            test_dirname = os.path.join('/', dirname, 'test_dir_{}'.format(id_str))
            mkdir = subprocess.run(args=['hdfs', 'dfs', '-mkdir', test_dirname])
            if mkdir.returncode == 0:
                yield test_dirname
                subprocess.run(args=['hdfs', 'dfs', '-rm', '-r', '-f', test_dirname])
            else:
                print("Unable to create test directory in given hdfs dir. Skipping hdfs tests.")
                pytest.skip()
        else:
            print("Invalid hdfs directory given. Skipping hdfs tests.")
            pytest.skip()
    except FileNotFoundError as fe:
        if fe.strerror == "No such file or directory: 'hdfs'":
            print("Not connected to hdfs. Skipping hdfs tests.")
            pytest.skip()
        else:
            print("Unknown problem connecting to hdfs. Skipping hdfs tests.")
            pytest.skip()


@pytest.fixture(scope='session')
def scratch_dir(request, id_str):
    scratch_dir = request.config.getoption("scratch_dir")
    if scratch_dir is None:
        pytest.skip()
    dirname = os.path.join('/', scratch_dir)
    if os.path.isdir(dirname):
        test_dirname = os.path.join(dirname, 'test_dir_{}'.format(id_str))
        mkdir = subprocess.run(args=['mkdir', test_dirname])
        if mkdir.returncode == 0:
            yield test_dirname
            subprocess.run(args=['rm', '-rf', test_dirname])
        else:
            print(
                "Unable to create test directory in given scratch dir. Skipping tests that use scratch dir."
            )
            pytest.skip()
    else:
        print(
            "Invalid directory given as scratch directory. Skipping tests that use a scratch dir."
        )
        pytest.skip()


@pytest.fixture(scope='session')
def engine(request):
    """
    Uses the create_connection func in create_vardb to generate
    a connection to the db to use for tests.
    """
    username = request.config.getoption("--username")
    password = request.config.getoption("--password")
    if username is None or password is None:
        pytest.skip()
    namespace = argparse.Namespace()
    namespace.vdb_user = username
    namespace.vdb_pass = password
    namespace.echo = request.config.getoption("--echo")
    namespace.vdb_host = request.config.getoption("--host")
    namespace.vdb_port = request.config.getoption("--port")
    namespace.vdb_drivername = request.config.getoption("--drivername")
    namespace.vdb_database = request.config.getoption("--database")

    url = get_url(namespace, test_refactor=True)
    engine = create_engine(url, echo=namespace.echo)
    return engine


@pytest.fixture(scope='session')
def test_matrix_id(request):
    return TEST_MATRIX_ID
