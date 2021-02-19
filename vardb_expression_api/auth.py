"""
Handles authentication.
"""
from http import HTTPStatus

import jwt
from flask import current_app
from flask_smorest import abort


def validate_token(request):
    """
    Confirms that the token passed in the auth field is legitimate and gets the associated
    user data."""
    try:
        # decode the token
        content = jwt.decode(
            jwt=request.headers.get('Authorization'),
            key=current_app.config.keycloak['key'],
            algorithms=['RS256'],
            audience=current_app.config.keycloak['aud'],
        )
        return content
    except Exception as e:
        abort(HTTPStatus.UNAUTHORIZED, exc=f'token validation failed: {e}')
