
# VarDB Expression Microservice

- [Prerequisites](#prerequisites)
- [Getting Started](#getting-started)
- [For developers](#for-developers)
  - [Installing locally](#installing-locally)
  - [Exporting the FLASK_ENV variable](#exporting-the-flask_env-variable)
  - [Running the app with flask](#running-the-app-with-flask)
  - [Running tests](#running-tests)
  - [Deployment (UWSGI)](#deployment-uwsgi)

## Prerequisites

The vardb expression microservice should be running at [https://vardbmicro.bcgsc.ca](https://vardbmicro.bcgsc.ca). The open api specfication can be found at the [/docs/spec](https://vardbmicro.bcgsc.ca/docs/spec) route.

To use vardbmicro, you will need VPN access to the BCGSC, and a username and password for BCGSC keycloak.

To run the app locally, either with flask or uwsgi, you will need a username and password for BCGSC keycloak, as well as the appropriate hawq password. The app is expected to be run locally only for development purposes.

## Getting Started

The vardb expression microservice uses token authorization. Your first query will need to be to get a token. This token can then be used in the header for all subsequent requests until it expires. Once the token as expired, a new token will need to be fetched.

The example below demonstrates fetching a token using python and then fetching the list
of available matrices using the token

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
But if you want to (if e.g. you don't have the password for the default user but you do have your own
password, and you for some reason want to use the microservice to interface with the db instead of
your own access), you can:

```bash
export VARDB_DB_USER = 'the relevant vardb user'
```

### Exporting the FLASK_ENV variable

The config used to run the app is based on the env variable FLASK_ENV, which has default value 'production'. This may seem like a strange choice of default, but it is determined by flask. To use the development config, as you should for most dev/test purposes, you must

```bash
export FLASK_ENV='development'
```

before running the app for development, or


```bash
export FLASK_ENV='test'
```

for tests. The export statement is included where necessary in all instructions below.

### Running the app with flask

Install the app as above. Then,

```bash
FLASK_ENV='development' FLASK_APP=vardb_expression_api/main.py flask run -h 0.0.0.0
```

Then in a browser go to [http://127.0.0.1:5000/matrices](http://127.0.0.1:5000/matrices)

### Running tests

Install the app as shown above. (You do not need to start it.) Then run

```bash
FLASK_ENV='development' pytest tests
```

### Targeting the mirror db

When the main vardb is down, this microservice will switch to using the mirror db.
The mirror db info is configurable in the ini files. You can test switching to the
mirror db by exporting SSH_USER, SSH_PASS and MARKER_FILENAME in the env. Then you can
run the app with flask as shown above.

You'll also need to create the markerfile - you can do this in the location the
microservice is going to check with, e.g.,

```bash
touch /tmp/test.marker
```

You can also set the MARKER_HOST and MARKER_PORT in the env; if you don't have access to
the location in the config where the markerfile appears by default, you may want to change
these. Be sure to set the SSH_USER and SSH_PASS variables or else the microservice will not
try to find the markerfile.

Do not use the same markerfile name that the microservice is actually using.
If you do, the production api and microservice will switch to the mirror db.
At this time the mirror db's contents are not identical to the regular db's
contents.

Once the MARKER_FILENAME is set and the microservice is running, creating and removing this file
should cause the microservice to switch back and forth between the main and mirror dbs.

### Deployment (UWSGI)

The vardb expression microservice runs on vardbmicro with uwsgi. The build and deployment plans are stored in bamboo.

To run the microservice with uwsgi locally:

Install the app as shown above.

To start a new uwsgi process:

```bash
FLASK_ENV='development' uwsgi --ini config/development.ini --daemonize uwsgi.log --callable app
```

If you need to kill the previous uwsgi process AND YOU ARE NOT ON VARDBMICRO, do the following:

```bash
uwsgi --stop uwsgi.pid
```

or

```bash
ps aux | grep uwsgi
```

and then kill the earliest uwsgi process that isn't 'grep uwsgi'.  DO NOT RUN THESE COMMANDS ON VARDBMICRO as you will kill the production deployment.
