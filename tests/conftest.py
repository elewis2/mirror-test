""" Defines pytest elements used in more than one test file """
import argparse
import datetime
import os
import subprocess
import sys
from unittest import mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base

from vardb_schema.tools.connection_tools import get_url
from vardb_expression_api import config

TEST_MATRIX_ID = 'tcga_coadread_t_main_matrices_v9'


@pytest.fixture(scope='session')
def id_str(request):
    return ''.join(str(datetime.datetime.now().timestamp()).split('.'))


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

    url = get_url(namespace)
    engine = create_engine(url, echo=namespace.echo)
    return engine
