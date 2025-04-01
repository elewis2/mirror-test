from flask import Flask
from celery import Celery, Task, shared_task
from kombu import Queue, Exchange
from .main import application
import os
import config
import configparser

global_config_path = config.__path__._path[0]
print(f"celery.py application.env: {os.environ.get('CELERY_ENV', 'production')}")

if os.environ.get('CELERY_ENV', 'production') == "production":
    current_config_path = os.path.join(global_config_path, "production.ini")
else:
    current_config_path = os.path.join(global_config_path, "development.ini")

current_config = configparser.ConfigParser()
current_config.read(current_config_path)


def celery_init_app(app: Flask) -> Celery:
    class FlaskTask(Task):
        def __call__(self, *args: object, **kwargs: object) -> object:
            with app.app_context():
                return self.run(*args, **kwargs)

    celery_app = Celery(app.name, task_cls=FlaskTask)
    celery_app.config_from_object(current_config["celery"])
    print(celery_app.config)

    production_exchange = Exchange('production', type='direct')
    nonproduction_exchange = Exchange('nonproduction', type='direct')

    celery_app.conf.task_queues = (
        Queue('production', production_exchange, routing_key='production'),
        Queue('nonproduction', nonproduction_exchange, routing_key='nonproduction'),
    )

    celery_app.conf.task_queues = (
        Queue('production', priority=0),  # highest
        Queue('nonproduction', priority=9),  # lowest
    )

    celery_app.conf.task_default_queue = 'nonproduction'

    celery_app.set_default()
    application.extensions["celery"] = celery_app  # this should not be doing anything
    return celery_app


celery_app = celery_init_app(application)
