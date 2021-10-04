# VarDB Expression Microservice Examples

- [How to get an authorization token](#how-to-get-an-authorization-token)
- [How to use the 'stats' endpoint](#how-to-use-the-stats-endpoint)
- [How to use the spearman correlation endpoint](#how-to-use-the-spearman-correlation-endpoint)

## How to get an authorization token

Before executing the sample code below, set up a python venv and export your username and password to the environment:

```bash
python3 -m venv venv
source venv/bin/activate
pip install pandas
pip install request
export API_USER=<your username>
export API_PASS=<your password for the api; the same as your password for vardb>
```


```python
import pandas as pd
import request
import json

DEV_VARDBMICRO_URL = 'https://vardbmicrodev.bcgsc.ca'
PROD_VARDBMICRO_URL = 'https://vardbmicro.bcgsc.ca'

VARDBMICRO_URL=PROD_VARDBMICRO_URL

def get_token():
    token_url = f'{VARDBMICRO_URL}/token'
    data = {"username": os.environ['API_USER'], "password": os.environ['API_PASS']}
    token = requests.post(token_url, json=data).json()['token']

```


## How to use the 'stats' endpoint

In the sample code below, the file 'tcga_test_values.csv' should have the same format as the file 'tcga_test_values.csv' in this repo's /tests directory.

```python
df = pd.read_csv('../tcga_test_values.csv', names=['gene_id','expression_value'])
input_data = df.to_dict(orient='records')
stats = requests.post(
    'https://vardbmicro.bcgsc.ca/matrices/<matrix-id>/stats',
    headers={"Authorization": token, "Content-Type": "application/json"},
    json={"data": input_data},
)
result_df = pd.DataFrame(json.loads(stats.text)['result'])
```


## How to use the spearman correlation endpoint

The sample script below may take a minute or two to run. It gets the spearman correlations for an input patient id and the matrix 'tcga_average_v10_tpm'.

To run it, export your username and password as above.

Then, export the patient name of the patient of interest:

```bash
export POG_ID=<pog_id>
```

```python

import pandas as pd
import request
import json

DEV_VARDBMICRO_URL = 'https://vardbmicrodev.bcgsc.ca'
PROD_VARDBMICRO_URL = 'https://vardbmicro.bcgsc.ca'

VARDBMICRO_URL=PROD_VARDBMICRO_URL

def get_token(url):
  token_url = f'{url}/token'
  data = {"username": os.environ['API_USER'], "password": os.environ['API_PASS']}
  token = requests.post(token_url, json=data).json()['token']

def get_analysis_id(token):

    # get the list of expression analyses associated with a project, eg pog
    query_url = f'{VARDBMICRO_URL}/expression-data/projects/pog'
    output = requests.get(
        query_url,
        headers={"Authorization": token, "Content-Type": "application/json"},
    )

    pog_id = os.environ['POG_ID']

    # search the df for the vardb id of a particular analysis;
    # data in this df includes eg bioapps analysis id (called analysis_object_id),
    # pog_id (called participant_project_identifier), and library_name
    df = pd.DataFrame(output.json()['result'])
    analysis = df[df.participant_project_identifier.str.contains(pog_id)]
    assert analysis.shape[0] == 1
    analysis_id = analysis.iloc[0]['analysis_id']

    return analysis_id


def main():

    token = get_token(VARDBMICRO_URL)

    # get the vardb id of the analysis
    analysis_id = get_analysis_id(token)
    matrix_id = 'tcga_average_v10_tpm'

    query_url = f'{VARDBMICRO_URL}/matrices/{matrix_id}/spearman-correlation/{analysis_id}'

    output = requests.get(
        query_url,
        headers={"Authorization": token, "Content-Type": "application/json"},
        json={"gene_list_name": "adult_differentially_expressed_genes"},
    )

    # the output from this endpoint currently contains:
    #   records - the correlation values
    #   usage notices - eg, 'data should only be used for pediatric cases'; can be empty
    #   gene_list_name - eg, adult_differentially_expressed_genes
    #   gene_list - details whether or not all the genes in the gene list were found in
    # the matrix. if not found, they weren't used in the correlation.

    all_result_data = output.json()['result']

    df = pd.DataFrame(all_result_data['records'])

    print(df)

    print('exiting')


main()
```
