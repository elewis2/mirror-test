
# VarDB Expression Microservice

- [Prerequisites](#prerequisites)
- [Running the flask app](#running-the-flask-app)
- [Running tests](#running-tests)
- [How to use get_kiqrs_and_percentiles.py](#how-to-use-get_kiqrs_and_percentilespy)
- [Running test_kiqrs_and_percentiles.py](#running-test_kiqrs_and_percentilespy)
- [Running with uwsgi](#running-with-uwsgi)
- [Querying vardbmicro](#querying-vardbmicro)

## Prerequisites

To run the flask app, you will need:
- a vardb user name and password


## Running the flask app

To run the flask app:

    git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
    cd vardb_expression_microservice

You will need to be on origin branch 'develop'.

    python3 -m venv venv
    source venv/bin/activate
    pip install -U setuptools pip
    pip install . --index-url https://pypi.bcgsc.ca/gsc/packages/
    export VDB_PASS='your password'
    export VDB_USER='your username'
    export FLASK_APP=vardb_expression_api/vardb_expression_api
    flask run

then in a browser go to

    http://127.0.0.1:5001/expression/matrices

or, if you are using gateway,

    http://gateway01.hadoop.bcgsc.ca:5001/expression/matrices

Currently the flask app provides only the endpoint matrix_ids, which is a list of matrix_ids present
in vardb.


## Running tests

Get the flask app:

    git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
    cd vardb_expression_microservice

You will need to be on origin branch 'develop'.

    python3 -m venv venv
    source venv/bin/activate
    pip install -U setuptools pip
    pip install .[test] --index-url https://pypi.bcgsc.ca/gsc/packages/
    export VDB_PASS='your password'
    export VDB_USER='your username'

    pytest tests


## How to use get_kiqrs_and_percentiles.py

This script produces the iqrs and percentiles for a list of genes and rpkms, compared to an
expression matrix in vardb.


To use, you will need:
- gateway login
- pyshop login
- hawq password and username
- the id in vardb of the matrix you want to use. eg:
    test_coadread_v9\
    test_coadread_normal_v9
- a csv file with two fields per line: gene_id and rpkm

The input file should be an arbitrary number of lines starting with the header 'gene_id,rpkm', like the following:

>gene_id,rpkm \
>ENSG00000130540,0 \
>ENSG00000130538,0 \
>ENSG00000130489,57.1774 \
>ENSG00000130487,2.0327 \
>ENSG00000128408,1.1928

The input file should be comma-delimited.

At the moment the script expects ens69 gene names, and converts them to the gene naming system used
the TCGA expression data.


Steps:

1. SSH into gateway.

2. Set up venv, clone the repo and install dependencies:

> python3 -m venv venv \
> source venv/bin/activate \
> pip install -U setuptools pip \
> git clone https://elewis@svn.bcgsc.ca/bitbucket/scm/dat/vardb_expression_microservice.git
> cd vardb_expression_microservice
> pip install -r requirements.txt --index-url https://pypi.bcgsc.ca/gsc/packages/

3. Add your hawq username and password to the environment, with the variables 'VDB_USER' and 'VDB_PASS':

> export VDB_USER='your_username'
> export VDB_PASS='your_password'

4. Run the script:

> python3 get_kiqrs_and_percentiles.py --matrix-id test_coadread_v9 --input-file /home/test_pog_rpkms.csv


## Running test_kiqrs_and_percentiles.py

You must be connected to gateway to run this script, and you must cd into the tests directory.

The script generates two files, both in the tests directory:
- an output file from running get_kiqrs_and_percentiles.py
- an output file from comparing the above output file with the target results stored in target_results.tsv

The script reports what the average discrepancy is between the actual and expected results and the number of genes for which there are major deviations from the expected results. More detailed information can be found by loading test_output.csv into pandas for direct inspection.


## Running with uwsgi

To kill the existing uwsgi process if any, and dispose of the socket, pid and log:

> kill `cat uwsgi.pid`; rm uwsgi.*

To start a new uwsgi process:

> uwsgi --ini config/development.ini --daemonize uwsgi.log --callable app

If you are running this app locally, and you have a vardb2 username and password,
you can then submit queries using eg Postman or a VS extension such as REST Client, as shown in the examples below:

GET http://yourname.phage.bcgsc.ca:8080/expression/matrices
content-type: application/json
username: your_username
password: your_password

GET http://yourname.phage.bcgsc.ca:8080/expression/matrices/libraries/tcga_brca_er_negative_n_brca_er_matrices_v9
content-type: application/json
username: your_username
password: your_password


The query below shows the expected format for the body of a percentile and kiqr query:

POST http://yourname.phage.bcgsc.ca:8080/expression/percentile_and_kiqr/tcga_brca_er_negative_n_brca_er_matrices_v9
content-type: application/json
username: your_username
password: your_password

[{"gene_id":"TNMD|64102", "rpkm":0.5},{"gene_id":"TSPAN6|7105", "rpkm":1.2}]


## Querying vardbmicro

This microservice should be available at vardbmicro.bcgsc.ca. To query:

POST http://vardbmicro.bcgsc.ca:8080/expression/percentile_and_kiqr/tcga_brca_er_negative_n_brca_er_matrices_v9
content-type: application/json
username: your_username
password: your_password

[{"gene_id":"TNMD|64102", "rpkm":0.5},{"gene_id":"TSPAN6|7105", "rpkm":1.2}]
