This script produces the iqrs and percentiles for a list of genes and rpkms, compared to an
expression matrix in vardb.


To use, you will need:
- your gateway login
- pyshop login
- hawq password and username
- the name in vardb of the matrix you want to use
- a csv file with two fields per line: gene_id and rpkm


Steps:

1. SSH into gateway.

2. Set up venv and install dependencies:

> python3 -m venv venv \
> source venv/bin/activate \
> pip install -U setuptools pip \
> pip install --index-url  https://pypi.bcgsc.ca/gsc/packages/ --trusted-host https://pypi.bcgsc.ca vardb-schema

For the most recent updates to vardb-schema, use the url https://devpi.bcgsc.ca/gsc/packages/ instead.


3. Add your hawq password to the environment, with the variable 'HAWQ_PASS':

> export HAWQ_PASS='your_password'


4. Run the script:

> python3 get_iqrs_and_percentiles.py --matrix-id test_coadread_v9 --input-file test_pog_rpkms.csv
