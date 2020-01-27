
# VarDB Expression Microservice

- [Prerequisites](#prerequisites)
- [Running the flask app](#running-the-flask-app)

This is a microservice that provides an interface with the vardb_schema expression data.



## Prerequisites

To run the flask app, you will need:
- a vardb user name and password


## Running the flask app

To run the flask app:

    git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
    cd vardb_expression_microservice
    python3 -m venv venv
    source venv/bin/activate
    pip install -U setuptools pip
    pip install . --index-url https://pypi.bcgsc.ca/gsc/packages/
    export VDB_PASS='your password'
    export VDB_USER='your username'
    python3 vardb_expression_api.py

then in a browser go to

    http://127.0.0.1:5001/matrices

or, if you are using gateway,

    http://gateway01.hadoop.bcgsc.ca:5001/matrices

Currently the flask app provides only the endpoint matrix_ids, which is a list of matrix_ids present
in vardb.
