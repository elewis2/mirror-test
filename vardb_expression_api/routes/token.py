"""
Handles authentication.
"""

import json

import requests
from flask import Blueprint, abort, current_app, request

blueprint = Blueprint('auth_endpoints', __name__)


@blueprint.route('/token', methods=['POST'])
def get_token():
    """
    Gets an authorization token from keycloak.
    """
    url = current_app.keycloak_config['url']
    try:
        request_data = json.loads(request.data.decode('utf-8'))
        username = request_data['username']
        password = request_data['password']
    except ValueError as e:
        abort(404, description=str(e))

    response = requests.post(
        url,
        headers={
            'Content-type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
        },
        data={
            'username': username,
            'password': password,
            'client_id': current_app.keycloak_config['client_id'],
            'grant_type': 'password',
        },
        verify=True,
    )

    if response.status_code != 200:
        abort(response.status_code, description=response.json())
    data = response.json()

    return data['access_token']
