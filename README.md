
# VarDB Expression Microservice


- [Prerequisites](#prerequisites)
- [Querying vardbmicro](#querying-vardbmicro)
- [For developers](#for-developers)
  - [Installing locally](#installing-locally)
  - [Exporting the FLASK_ENV variable](#exporting-the-flask_env-variable)
  - [Running the app with flask](#running-the-app-with-flask)
  - [Running tests](#running-tests)
  - [Running with uwsgi](#running-with-uwsgi)

## Prerequisites

The vardb expression microservice should be running at https://vardbmicro.bcgsc.ca.


To use vardbmicro, you will need VPN access to the BCGSC, and a username and password for BCGSC keycloak.


To run the app locally, either with flask or uwsgi, you will need a username and password for BCGSC keycloak, as well as the appropriate hawq password. The app is expected to be run locally only for development purposes. If you do not have the hawq password, you should use https://vardbmicro.bcgsc.ca.


## Querying vardbmicro

The vardb expression microservice uses token authorization. Your first query will need to be to get a token. Put your username and password in the body of the request:

    POST https://vardbmicro.bcgsc.ca/token
    content-type: application/json

    {"username":"<your-keycloak-username>", "password":"<your-keycloak-password>"}


The result of this query will be a token that you will need to add to the headers for all subsequent queries:


    POST https://vardbmicro.bcgsc.ca/matrices/tcga_brca_er_negative_n_brca_er_matrices_v9/genes/TSPAN6|7105_hg19/stats
    content-type: application/json
    Authorization: <token>

    {"rpkm":1.2}


A complete list of routes can be found at https://vardbmicro.bcgsc.ca/docs/spec.


## For developers

### Installing locally

To run the app locally, using flask or uwsgi, first install:

    git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
    cd vardb_expression_microservice

    python3 -m venv venv
    source venv/bin/activate
    pip install -U setuptools pip
    pip install . --index-url https://pypi.bcgsc.ca/gsc/packages/
    export API_PASS='your keycloak password'
    export API_USER='your keycloak username'
    export VARDB_DB_PASS = 'the relevant vardb password'

Note - you don't have to export the VARDB_DB_USER, as there is a default vardb user in the app.
But if you want to (if e.g. you don't have the password for the default user but you do have your own
password, and you for some reason want to use the microservice to interface with the db instead of
your own access), you can:

    export VARDB_DB_USER = 'the relevant vardb user'


### Exporting the FLASK_ENV variable

The config used to run the app is based on the env variable FLASK_ENV, which has default value 'production'. This may seem like a strange choice of default, but it is determined by flask. To use the development config, as you should for most dev/test purposes, you must

    export FLASK_ENV='development'

before running the app or tests. The export statement is included in all instructions below.


### Running the app with flask

Install the app as above. Then,

    export FLASK_ENV='development' FLASK_APP=vardb_expression_api/main.py flask run -h 0.0.0.0

Then in a browser go to

    http://127.0.0.1:5000/matrices


### Running tests

Install the app as shown above. Then run

    export FLASK_ENV='development' pytest tests


### Running with uwsgi

The vardb expression microservice runs on vardbmicro with uwsgi. The build and deployment plans are stored in bamboo.

To run the microservice with uwsgi locally:

Install the app as shown above.

To start a new uwsgi process:

    export FLASK_ENV='development' uwsgi --ini config/development.ini --daemonize uwsgi.log --callable app

If you need to kill the previous uwsgi process AND YOU ARE NOT ON VARDBMICRO, do the following:

    uwsgi --stop uwsgi.pid

or

    ps aux | grep uwsgi

and then kill the earliest uwsgi process that isn't 'grep uwsgi'.  DO NOT RUN THESE COMMANDS ON VARDBMICRO as you will kill the production deployment.
