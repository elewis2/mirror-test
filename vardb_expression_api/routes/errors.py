"""
Handles Errors.
"""
from flask_smorest import Blueprint
from werkzeug.exceptions import Unauthorized

blueprint = Blueprint('error_handler', __name__)

@blueprint.app_errorhandler(Unauthorized)
def unauthorized_error(error):
    return 'Unauthorized test', 401
