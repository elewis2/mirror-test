"""
Handles authentication.
 """

import json
import os

import jwt as pyjwt
import requests
from flask import Blueprint, abort, request

from vardb_expression_api import config

if os.environ.get('VARDBMICRO_ENV', False) == 'DEV':
    keycloak_config = config.DEV_KEYCLOAK
else:
    keycloak_config = config.PROD_KEYCLOAK

keycloak_keyfile = open(keycloak_config['keyfile'], 'r')
keycloak_key = keycloak_keyfile.read()
keycloak_keyfile.close()

bp = Blueprint('auth_endpoints', __name__, url_prefix='/auth')


@bp.route('/get-token', methods=['POST'])
def get_token():
    """
    Gets an authorization token from keycloak.
    """
    url = keycloak_config['url']
    request_data = json.loads(request.data.decode('utf-8'))
    username = request_data['username']
    password = request_data['password']
    response = requests.post(
        url,
        headers={
            'Content-type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
        },
        data={
            'username': username,
            'password': password,
            'client_id': keycloak_config['client_id'],
            'grant_type': 'password',
        },
        verify=True,
    )

    if response.status_code != 200:
        try:
            data = response.json()
        except Exception:
            # cannot decode to json, should still send a message
            data = '{}: {} ({})'.format(response.status_code, response.reason, response.url)
        raise Exception(data)
    data = response.json()

    return data['access_token']


def validate_token(request):
    """
    Confirms that the token passed in the auth field is legitimate and gets the associated
    user data."""
    try:
        # decode the token
        content = pyjwt.decode(
            request.headers.get('Authorization'),
            keycloak_key,
            'utf-8',
            algorithms=['RS256'],
            audience=keycloak_config['aud'],
        )
        return content
    except Exception as e:
        abort(401, description=f'token validation failed: {e}')
