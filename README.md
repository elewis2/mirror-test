# VarDB Expression Microservice

- [Prerequisites](#prerequisites)
- [Getting Started](#getting-started)
- [For developers](#for-developers)
  - [Installing locally](#installing-locally)
  - [Exporting the FLASK_ENV variable](#exporting-the-flask_env-variable)
  - [Running the app with flask](#running-the-app-with-flask)
  - [Setting up the celery worker](#setting-up-the-celery-worker)
  - [Running tests](#running-tests)
  - [Deployment (UWSGI)](#deployment-uwsgi)

## Hello from this test

Hello; hello from this test.

## Prerequisites

The vardb expression microservice should be running at [https://vardbmicro.bcgsc.ca](https://vardbmicro.bcgsc.ca). The open api specfication can be found at the [/docs/spec](https://vardbmicro.bcgsc.ca/docs/spec) route.

To use vardbmicro, you will need VPN access to the BCGSC, and a username and password for BCGSC keycloak.

To run the app locally, either with flask or uwsgi, you will need a username and password for BCGSC keycloak, as well as the appropriate hawq password. The app is expected to be run locally only for development purposes.

## Getting Started

The vardb expression microservice uses token authorization. Your first query will need to be to get a token. This token can then be used in the header for all subsequent requests until it expires. Once the token is expired, a new token will need to be fetched.

The example below demonstrates fetching a token using python and then fetching the list of available matrices using the token

```python
import requests

URL = 'https://vardbmicro.bcgsc.ca'

# Fetch the authentication token (login to the API)
body = requests.post(
    f'{URL}/token', json={'username': '<YOUR USERNAME>', 'password': '<YOUR PASSWORD>'}
).json()
token = body['token']

# now use this token for subsequent requests

# fetch a list of the available matrices
body = requests.get(
    f'{URL}/matrices', headers={'Authorization': token, 'Accept': 'application/json'}
).json()

for matrix in body['result']:
    print(matrix['id'])
```

A complete list of routes available can be found in the [open api specfication](https://vardbmicro.bcgsc.ca/docs/spec).

## Async endpoints

There is a sample script in the scripts directory demonstrating use of the async endpoints.

## For developers

### Installing locally

To run the app locally, using flask or uwsgi, first install:

```bash
git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
cd vardb_expression_microservice

python3 -m venv venv
source venv/bin/activate
pip install -U setuptools pip
pip install -e . --index-url https://pypi.bcgsc.ca/gsc/packages
export API_PASS='your keycloak password'
export API_USER='your keycloak username'
export VARDB_DB_PASS = 'the relevant vardb password'
```

Note - you don't have to export the VARDB_DB_USER, as there is a default vardb user in the app.
But if you want to (if e.g. you don't have the password for the default user but you do have your own password, and you for some reason want to use the microservice to interface with the db instead of your own access), you can:

```bash
export VARDB_DB_USER = 'the relevant vardb user'
```

### Exporting the FLASK_ENV variable

The config used to run the app is based on the env variable FLASK_ENV, which has default value 'production'. This default is determined by flask. To use the development or local configs, as you should for most dev/test purposes, you must

```bash
export FLASK_ENV='development'
```

before running the app for development, or


```bash
export FLASK_ENV='local'
```

for local development or tests. The export statement is included where necessary in all instructions below.

### Running the app with flask

Install the app as above.

If you want to allow certain users to access the production queue, which has a higher priority than the nonproduction queue, set this value in the venv where the flask app is running:

```bash
export VDBMICRO_PRODUCTION_USERS=username1,username2,username3
```

You'll also need to export these celery settings:
```bash
export CELERY_RESULT_BACKEND=redis://localhost:6379/0
export CELERY_BROKER_URL=redis://localhost:6379/0
export CELERY_ACKS_LATE=1
```

Note that these settings are for use with Celery and won't do anything without it.

(Note also that these settings work when redis is running on the server the app is running on.
If it's not, you'll need to adjust the result backend and broker url.)

Then,

```bash
FLASK_ENV='development' FLASK_APP=vardb_expression_api/main.py flask run -h 0.0.0.0
```

To confirm it's running,
use a browser to go to [http://127.0.0.1:5000/matrices](http://127.0.0.1:5000/matrices)


### Setting up the celery worker

The celery worker is used to handle 'async' endpoints.

Export the CELERY_ENV variable to specify which .ini file should be used.
The default is 'production' so if you are not on the production server you will need to specify local or development.
Specify local if you're doing local dev work.
Note that using the development settings locally will mean your celery worker picks up tasks from the queue being used by the development deployment, and its celery worker will pick up your tasks. This is probably not what you want.

```bash
export CELERY_ENV=development
export CELERY_RESULT_BACKEND=redis://localhost:6379/0
export CELERY_BROKER_URL=redis://localhost:6379/0
export CELERY_ACKS_LATE=1
```

(Note that the celery worker does not have access to the FLASK_ENV variable. So, within
the celery worker, the main app's config is production regardless of what the live main app is
actually doing.)

Then,

```bash
celery -A vardb_expression_api worker \
    --loglevel INFO \
    --logfile=celery.log \
    --concurrency 1 \
    --prefetch-multiplier 1 \
    --max-tasks-per-child 1 \
    --queues production,nonproduction
    --detach
```

About these settings:
concurrency: the worker can only do one task at a time; prevents too many simultaneous db tasks
prefetch-multiplier: the worker can only grab one additional task from the redis db at a time
max-tasks-per-child: the worker restarts after each task. This is done to minimize the number of non-deleted temp tables left in the db.
queues: it is important to put 'production' ahead of 'nonproduction' as this instructs the worker to prefer tasks from the production queue if there are any.
detach: the worker runs in the background. This is needed in the bamboo deployment plan but you can omit it if you are running locally and want to see what the worker is doing.

Note that if the user is not in the VDBMICRO_PRODUCTION_USERS list described above their tasks won't be added to the production queue.

If you need two celery workers, create two. If you just want one celery worker to do more at once, increase the value for concurrency. Note that the value for concurrency is the number of db tasks the worker can run at once. You should limit this to 4 simultaneous operations on the db otherwise these can start to slow down due to db limitations.

### Running tests

Install the app as shown above. (You do not need to start it.) Then run

```bash
FLASK_ENV='development' pytest tests
```

There are currently no tests that use the async worker.

### Targeting the mirror db

When the main vardb is down, this microservice will switch to using the mirror db.
The mirror db info is configurable in the ini files. You can test switching to the mirror db by exporting SSH_USER, SSH_PASS and MARKER_FILENAME in the env. Then you can run the app with flask as shown above.

You'll also need to create the markerfile - you can do this in the location the microservice is going to check with, e.g.,

```bash
touch /tmp/test.marker
```

You can also set the MARKER_HOST and MARKER_PORT in the env; if you don't have access to the location in the config where the markerfile appears by default, you may want to change these. Be sure to set the SSH_USER and SSH_PASS variables or else the microservice will not try to find the markerfile.

For local dev, do not use the same markerfile name that the microservice is actually using.
If you do, the production api and microservice will switch to the mirror db.
At this time the mirror db's contents are not identical to the regular db's contents.

Once the MARKER_FILENAME is set and the microservice is running, creating and removing this file should cause the microservice to switch back and forth between the main and mirror dbs.

### Deployment (UWSGI)

The build and deployment plans are stored in bamboo.

To run the microservice with uwsgi locally:

Install the app as shown above.

To start a new uwsgi process:

Export celery-related env vars. Then, start the flask app, the celery worker/s and the worker monitor.

(If you want to allow certain users to access the production queue, which has a higher priority than the nonproduction queue, add them to the production users list:)

Note that flower doesn't have a --detach option. You can use nohup to get around this in bamboo.

Sleeps are used below because flower depends on the celery worker which depends on the app.

```bash
export VDBMICRO_PRODUCTION_USERS=username1,username2,username3
export CELERY_ENV=development
export CELERY_RESULT_BACKEND=redis://localhost:6379/0
export CELERY_BROKER_URL=redis://localhost:6379/0
export CELERY_ACKS_LATE=1

FLASK_ENV='development' pyuwsgi --ini config/development.ini --daemonize uwsgi.log --callable app

sleep(40)

celery -A vardb_expression_api worker \
    --loglevel INFO \
    --logfile celery.log \
    --concurrency 1 \
    --prefetch-multiplier 1 \
    --max-tasks-per-child 1 \
    --queues production,nonproduction \
    --detach

sleep(40)

nohup celery -A vardb_expression_api flower --broker=$CELERY_BROKER_URL --backend=$CELERY_RESULT_BACKEND --logging=info --purge_offline_workers=10 --port=5555 > flower.log 2>&1 &
```

If you need to kill the previous uwsgi process AND YOU ARE NOT ON VARDBMICRO, do the following:

```bash
pyuwsgi --stop uwsgi.pid
```

, or do:

```bash
ps aux | grep uwsgi
```

and then kill the earliest uwsgi process that isn't 'grep uwsgi'.

DO NOT RUN THESE COMMANDS ON VARDBMICRO as you will kill the production deployment.
