"""
Handles Errors.
"""
from flask_smorest import Blueprint
from werkzeug.exceptions import Unauthorized

blueprint = Blueprint('error_handler', __name__)

def format_error_response(HTTPError, exc):
    """
    Returns a json structure containing an error message for the input http_error.
    """
    http_error = HTTPError
    msg = exc.args[0] if exc.args else ""
    response = http_error
    errors = [{'name': response, 'description': str(msg)}]
    response.json_body = {'status': 'error', 'errors': errors}
    return response

@blueprint.app_errorhandler(Unauthorized)
def unauthorized_error(error):
    return format_error_response(Unauthorized(description='Invalid username or password'), error)
