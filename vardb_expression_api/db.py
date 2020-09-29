."""Provides an interface with vardb."""
import os
import json


from argparse_env import Action
from flask import Flask, jsonify, abort, g, current_app, request
from sqlalchemy import create_engine
from sqlalchemy.engine.url import URL
from vardb_schema.tools.connection_tools import get_url
from vardb_schema.tools.parsers import get_parser, add_args


def jsonify_result(result_list):
    """
    JSON-formats query results.

    Args:
        result_list (list of rows): sql query results

    Returns:
        (json): jsonified sql query results.
     """
    return jsonify({'result': [dict(row) for row in result_list]})


def set_conn():
    """
    Creates a connection to the database and adds it to persistent object storage.
     """
    host = 'hdp-master02.hadoop.bcgsc.ca'
    port = 5432
    database = 'vardb2'
    drivername = 'postgresql'
    username = request.headers['username']
    password = request.headers['password']

    tr_url = URL(
        host=host,
        port=port,
        database=database,
        drivername=drivername,
        username=username,
        password=password,
    )

    # tr_url = get_url(request.username, request.password)
    tr_engine = create_engine(tr_url)
    g.conn = tr_engine.connect()

    current_app.logger.info(
        f"""
        connected to database: {g.conn.engine.url.database},
        host: {g.conn.engine.url.host},
        port: {g.conn.engine.url.port}"""
    )
    return g.conn


def get_conn():
    """
    Gets an existing database connection, or creates one.

    Returns:
        conn (sqlalchemy.engine.Connection): the connection to vardb
     """
    if 'conn' not in g or not g.conn:
        set_conn()
    else:
        current_app.logger.info(f"already connected to {g.conn.engine.url.database}")
    return g.conn


def close_conn(conn):
    """
    Closes the supplied connection and removes it from the context. This forces the deletion
    of any temp tables.
    """
    conn.close()
    g.conn = None


class Conn:
    """
    Wrapper for connections ensuring that the connection is closed and any exceptions are raised.
    Intended for use when a query creates temp tables.
     """

    def __init__(self):
        self.conn = get_conn()

    def __enter__(self):
        return self.conn

    def __exit__(self, type, value, traceback):
        close_conn(self.conn)
        if type is not None or value is not None or traceback is not None:
            raise Exception(type, value, traceback)
