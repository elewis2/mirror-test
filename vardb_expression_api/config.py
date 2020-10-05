DEFAULT_HOST = 'hdp-master02.hadoop.bcgsc.ca'
DEFAULT_PORT = 5432
DEFAULT_DATABASE = 'vardb2'
DEFAULT_DRIVERNAME = 'postgresql'
DEFAULT_USERNAME = 'vardbweb'

DEFAULT_HDFS_DIR = 'vardb_transit'


PROD_KEYCLOAK = {
    'url': 'https://keycloak.bcgsc.ca/auth/realms/GSC/protocol/openid-connect/token',
    'keyfile': 'keycloak.key',
    'client_id': 'Vardb',
    'role': 'vardb',
    'aud': 'account',
}


DEV_KEYCLOAK = {
    'url': 'http://keycloakdev01.bcgsc.ca/auth/realms/GSC/protocol/openid-connect/token',
    'keyfile': 'keycloak-dev.key',
    'client_id': 'vardb',
    'role': 'vardb',
    'aud': 'account',
}
