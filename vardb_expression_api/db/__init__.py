"""Provides an interface with vardb."""
import os
import paramiko
from typing import Dict, List

from flask import current_app, g, jsonify
from sqlalchemy import create_engine
from sqlalchemy.engine.url import URL


def check_for_maintenance_marker(username, password):
    """
    https://www.bcgsc.ca/jira/browse/SYS-73214

    There is also a marker file created and removed in /tmp
    on hdp-master02.hadoop each time a systems/gpadmin cron is running
    to signal a maintenance cron is in progress

    [gpadmin@hdp-master02 vardb_backups]$ ll /tmp/ |grep marker
    -rw-r--r--  1 gpadmin   gpadmin    11 Nov  3 06:00 gpadmin.marker
    """
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    marker_host = os.environ.get('MARKER_HOST', current_app.config.marker['host'])
    marker_filename = os.environ.get('MARKER_FILENAME', current_app.config.marker['filename'])
    marker_port = os.environ.get('MARKER_PORT', current_app.config.marker['port'])

    try:
        # force password auth instead of keys with allow_agent=False
        client.connect(
            marker_host, port=marker_port, username=username, password=password, allow_agent=False
        )
        sftp = client.open_sftp()
        try:
            sftp.open(marker_filename, 'r')
            return True
        except FileNotFoundError:
            return False
        finally:
            sftp.close()

    except Exception as e:
        current_app.logger.info(f"Error checking file existence: {e}")
        return False
    finally:
        client.close()


def jsonify_result(result_list: List) -> Dict:
    """
    JSON-formats query results.

    Args:
        result_list (list of rows): sql query results

    Returns:
        (json): jsonified sql query results.
    """

    return jsonify({'result': [row._asdict() for row in result_list]})


def set_conn():
    """
    Creates a connection to the database and adds it to persistent object storage.
    """
    vdb_username = os.environ.get('VARDB_DB_USER', current_app.config.db['username'])
    vdb_password = os.environ['VARDB_DB_PASS']

    ssh_username = os.environ.get('SSH_USER', False)
    ssh_password = os.environ.get('SSH_PASS', False)

    if ssh_username and ssh_password and check_for_maintenance_marker(ssh_username, ssh_password):
        database = current_app.config.db['alt_database']
    else:
        database = current_app.config.db['database']

    tr_url = URL.create(
        host=current_app.config.db['host'],
        port=current_app.config.db['port'],
        database=database,
        drivername=current_app.config.db['drivername'],
        username=vdb_username,
        password=vdb_password,
    )

    application_name = current_app.config.db['application_name']

    tr_engine = create_engine(tr_url, connect_args={'application_name': application_name})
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


def close_conn():
    """
    Closes the supplied connection and removes it from the context. This forces the deletion
    of any temp tables.
    """
    g.conn.close()

    # see VDB-1216; conn.close() does not appear to kill the connection,
    # but conn.engine.dispose() does. this can be confirmed by checking
    # connection counts in pg_stat_database where datname = 'vardb2'
    g.conn.engine.dispose()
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
        close_conn()
        if type is not None or value is not None or traceback is not None:
            raise Exception(type, value, traceback)
