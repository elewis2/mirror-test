"""
Handles authentication.
"""
from http import HTTPStatus

import requests
from flask import current_app
from flask_smorest import Blueprint, abort
from marshmallow import Schema, fields
from werkzeug.exceptions import Unauthorized

blueprint = Blueprint('authorization', __name__)


class LoginSchema(Schema):
    username = fields.String(required=True)
    password = fields.String(required=True)


class TokenSchema(Schema):
    token = fields.String(format='token', description='The token to pass to subsequent requests')


@blueprint.route('/token', methods=['POST'])
@blueprint.doc(description='Get a token to be used for subsequent requests')
@blueprint.arguments(LoginSchema)
@blueprint.response(TokenSchema())
def get_token(body):
    """
    Gets an authorization token from keycloak.
    """
    url = current_app.config.keycloak['url']

    response = requests.post(
        url,
        headers={
            'Content-type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
        },
        data={
            'username': body['username'],
            'password': body['password'],
            'client_id': current_app.config.keycloak['client_id'],
            'grant_type': 'password',
        },
        verify=True,
    )

    if response.status_code == HTTPStatus.UNAUTHORIZED:
        abort(Unauthorized(description='Invalid username or password'))
    if response.status_code != HTTPStatus.OK:
        abort(response.status_code, response.json())
    data = response.json()

    return {'token': data['access_token']}
