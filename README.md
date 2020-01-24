
# VarDB Schema

- [Prerequisites](#prerequisites)
- [Instructions for Developers](#instructions-for-developers)
- [Instructions for Users](#instructions-for-users)
- [Running the flask app](#running-the-flask-app)

This is a microservice that provides an interface with the vardb_schema expression data.



## Prerequisites

To run the flask app, you will need:
- a vardb user name and password


## Running the flask app

To run the flask app:

    python3 -m venv venv
    source venv/bin/activate
    pip install -U setuptools pip
    pip install -r requirements.txt --extra-index-url https://pypi.bcgsc.ca/gsc/packages/
    export VDB_PASS='your password'
    export VDB_USER='your username'
    export FLASK_APP=vdbem_api
    export FLASK_ENV=development
    flask run \

then in a browser go to

    http://127.0.0.1:5000/matrix_ids

Currently the flask app provides only the endpoint matrix_ids, which is a list of matrix_ids present
in vardb.
