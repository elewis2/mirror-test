""" Defines pytest elements used in more than one test file """
import argparse
import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from vardb_schema.tools.connection_tools import get_url

TEST_MATRIX_ID = 'tcga_coadread_t_main_matrices_v9'
