"""
Handles authentication.
 """
import jwt as pyjwt
from flask import abort, current_app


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
