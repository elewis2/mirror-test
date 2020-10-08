"""
Handles authentication.
 """

import json
import os
import jwt as pyjwt
import requests
from flask import Blueprint, abort, request, current_app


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


def validate_token(request):
    """
    Confirms that the token passed in the auth field is legitimate and gets the associated
    user data."""
    try:
        # decode the token
        content = pyjwt.decode(
            request.headers.get('Authorization'),
            current_app.keycloak_key,
            'utf-8',
            algorithms=['RS256'],
            audience=current_app.keycloak_config['aud'],
        )
        return content
    except Exception as e:
        abort(401, description=f'token validation failed: {e}')
