"""Provides main app entrypoint."""
import configparser
import os

from importlib import metadata
from argparse_env import Action
from flask import Flask, g, current_app
from flask_smorest import Api
from celery import Celery, Task, shared_task
from celery.result import AsyncResult
import lzma
import json
from vardb_schema.tools.parsers import get_parser

import config
from vardb_expression_api.routes import (
    matrices,
    matrix_corrs,
    matrix_gene_stats,
    expression_data,
    token,
    errors,
)

APP_NAME = 'vardb_expression_api'


class OpenApiConfig:
    API_TITLE = APP_NAME
    API_VERSION = metadata.distribution(APP_NAME).version
    OPENAPI_VERSION = '3.0'
    OPENAPI_URL_PREFIX = '/docs'
    OPENAPI_JSON_PATH = '/spec.json'
    OPENAPI_REDOC_PATH = '/spec'
    OPENAPI_REDOC_URL = 'https://cdn.jsdelivr.net/npm/redoc@next/bundles/redoc.standalone.js'


application = Flask(__name__)
application.config.from_object(OpenApiConfig)


@application.get("/result/<id>")
def task_result(id: str) -> dict[str, object]:
    result = AsyncResult(id)
    ready = result.ready()
    successful = result.successful()
    returned_result = result.result if ready else None
    if returned_result:
        returned_result = lzma.decompress(returned_result)
        returned_result = returned_result.decode('utf-8')
        returned_result = json.loads(returned_result)
    if ready:
        result.forget()
    return {"ready": ready, "successful": successful, "value": returned_result}


api = Api(
    application,
    spec_kwargs={
        'info': {
            'description': '''
This microservice provides access to the RNA expression matrices. All Requests should
start with the `/token` endpoint to retrieve the authentication token. This is passed to
all subsequent requests using the Authorization header.
        '''.strip()
        }
    },
)
api.register_blueprint(token.blueprint)
api.register_blueprint(matrices.blueprint)
api.register_blueprint(expression_data.blueprint)
api.register_blueprint(errors.blueprint)

global_config_path = config.__path__._path[0]
print(f'main.py application.env: {application.env}')
if application.env == 'production':
    current_config_path = os.path.join(global_config_path, 'production.ini')
elif application.env == 'development':
    current_config_path = os.path.join(global_config_path, 'development.ini')
elif application.env == 'local':
    current_config_path = os.path.join(global_config_path, 'local.ini')
else:
    current_config_path = os.path.join(global_config_path, 'test.ini')

current_config = configparser.ConfigParser()
current_config.read(current_config_path)

application.config.from_mapping(
    CELERY=dict(
        broker_url=os.environ.get('CELERY_BROKER_URL', current_config['celery']['broker_url']),
        result_backend=os.environ.get(
            'CELERY_RESULT_BACKEND', current_config['celery']['result_backend']
        ),
        worker_prefetch_multiplier=os.environ.get(
            'CELERY_WORKER_PREFETCH_MULTIPLIER',
            current_config['celery']['worker_prefetch_multiplier'],
        ),
        result_expires=os.environ.get(
            'CELERY_RESULT_EXPIRES', current_config['celery']['result_expires']
        ),
        task_acks_late=os.environ.get(
            'CELERY_TASK_ACKS_LATE', current_config['celery']['task_acks_late']
        ),
        task_ignore_result=False,
    ),
)
print(application.config)
application.config.keycloak = current_config['keycloak']
application.config.db = current_config['db']
application.config.marker = current_config['marker']

with open(application.config.keycloak['keyfile'], 'r') as keycloak_keyfile:
    application.config.keycloak['key'] = keycloak_keyfile.read()

application.config.production_users = os.environ.get("VDBMICRO_PRODUCTION_USERS", '').split(',')

print('__name__: ', __name__)

if __name__ == '__main__':
    flask_arg_parser = get_parser('parser for flask args')
    flask_arg_parser.add_argument('--flask-port', help='The port for flask', default='5001')
    flask_arg_parser.add_argument(
        '--hostname', help='The host for flask', env=True, required=True, action=Action
    )
    flask_arg_parser.add_argument(
        '--flask-env', help='The set of env vars to run flask', default='production'
    )
    flask_args, unknown = flask_arg_parser.parse_known_args()

    application.config.from_mapping(
        SECRET_KEY='dev', FLASK_ENV=flask_args.flask_env, FLASK_APP=APP_NAME
    )

    application.run(host=flask_args.hostname, port=flask_args.flask_port)
else:
    app = application
