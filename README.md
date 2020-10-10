
# VarDB Expression Microservice


- [Prerequisites](#prerequisites)
- [Querying vardbmicro](#querying-vardbmicro)
- [Running the flask app](#running-the-flask-app)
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


## Running the flask app

If you are running the app in flask for development purposes, ensure you are using the development config file by setting FLASK_ENV='development'.

To run the flask app:

    git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
    cd vardb_expression_microservice

    python3 -m venv venv
    source venv/bin/activate
    pip install -U setuptools pip
    pip install . --index-url https://pypi.bcgsc.ca/gsc/packages/
    export FLASK_ENV='development'
    export API_PASS='your keycloak password'
    export API_USER='your keycloak username'
    export VARDB_DB_PASS = 'the relevant vardb password'

nb exporting VARDB_DB_USER is optional - there is already a default user

    export VARDB_DB_USER = 'the relevant vardb user'

    FLASK_APP=vardb_expression_api/main.py flask run -h 0.0.0.0

then in a browser go to

    http://127.0.0.1:5000/matrices


## Running tests

The setup is the same as for running the app with flask:

    git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
    cd vardb_expression_microservice

    python3 -m venv venv
    source venv/bin/activate
    pip install -U setuptools pip
    pip install . --index-url https://pypi.bcgsc.ca/gsc/packages/
    export FLASK_ENV='development'
    export API_PASS='your keycloak password'
    export API_USER='your keycloak username'
    export VARDB_DB_PASS = 'the relevant vardb password'

nb exporting VARDB_DB_USER is optional - there is already a default user

    export VARDB_DB_USER = 'the relevant vardb user'

    pytest tests


## Running with uwsgi

The vardb expression microservice runs on vardbmicro with uwsgi. The build and deployment plans are stored in bamboo.

To run the microservice with uwsgi locally:

If necessary, kill the existing uwsgi process if any, and dispose of the socket, pid and log:

    uwsgi --stop uwsgi.pid

or

    ps aux | grep uwsgi

and then kill the earliest uwsgi process that isn't 'grep uwsgi'.

To start a new uwsgi process:

    export VARDB_DB_PASS='the relevant vardb pass'
    export FLASK_ENV='development'
    uwsgi --ini config/development.ini --daemonize uwsgi.log --callable app

If you specifically want to use the production config file, don't set the FLASK_ENV, and use config/production.ini instead of config/development.ini in the uwsgi command.
