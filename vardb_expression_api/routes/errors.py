"""
Handles Errors.
"""
from flask_smorest import Blueprint
from werkzeug.exceptions import Unauthorized, Forbidden, NotFound
import json

blueprint = Blueprint('error_handler', __name__)


def format_error_response(error):
    """
    Returns a json structure containing an error message for the input http_error.
    """
    description = getattr(error, 'exc', False)
    if not description:
        try:
            description = error.get_description()
        except Exception as e:
            description = f'could not get error description; encountered {str(e)}'

    response = error.get_response()
    response.data = json.dumps(
        {
            "code": error.code,
            "name": error.name,
            "description": description,
        }
    )
    response.content_type = "application/json"
    return response


@blueprint.app_errorhandler(Unauthorized)
def unauthorized_error(error):
    return format_error_response(error)


@blueprint.app_errorhandler(Forbidden)
def forbidden_error(error):
    return format_error_response(error)


@blueprint.app_errorhandler(NotFound)
def notfound_error(error):
    return format_error_response(error)
