
## How to use get_iqrs_and_percentiles.py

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
>ENSG00000128408,1.1928 \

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
> pip install -r requirements.txt --extra-index-url https://pypi.bcgsc.ca/gsc/packages/

3. Add your hawq username and password to the environment, with the variables 'VDB_USER' and 'VDB_PASS':

> export VDB_USER='your_username'
> export VDB_PASS='your_password'

4. Run the script:

> python3 get_iqrs_and_percentiles.py --matrix-id test_coadread_v9 --input-file /home/test_pog_rpkms.csv
