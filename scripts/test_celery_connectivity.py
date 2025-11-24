"""
Originally copied from async demo script.

Intended to be used at deploy time to check whether celery/redis/app are all
working together properly.

Some sections cribbed from ProjectInfo.


"""
import requests
from time import sleep
import os
import pandas as pd
import json


gene_expr_vals = [
    {'gene_id': 'ENSG00000222236', 'expression_value': 0.0},
    {'gene_id': 'ENSG00000178764', 'expression_value': 23.82},
    {'gene_id': 'ENSG00000232198', 'expression_value': 0.0},
    {'gene_id': 'ENSG00000161681', 'expression_value': 0.29},
    {'gene_id': 'ENSG00000251194', 'expression_value': 3.44},
    {'gene_id': 'ENSG00000201532', 'expression_value': 0.0},
    {'gene_id': 'ENSG00000261039', 'expression_value': 0.0},
    {'gene_id': 'ENSG00000148660', 'expression_value': 34.63},
    {'gene_id': 'ENSG00000242086', 'expression_value': 177.29},
    {'gene_id': 'ENSG00000274353', 'expression_value': 0.0},
]

matrix_id = 'tcga_coad_v10_tpm'


def vdb_get_token(username, password, url, max_retry_for_token):
    """
    vardb microservice session access token from username, password.
    """
    print(f"Getting vardb {username} token for {url}")

    response = requests.Response()
    for retry in range(max_retry_for_token):
        response = requests.post(f"{url}/token", json={"username": username, "password": password})
        if response.status_code < 500:
            break
        else:
            print(f"Retrying vdb_get_token {retry} of {max_retry_for_token}")
    try:
        return response.json()["token"]
    except Exception as err:
        print(f"vardb access token error: {err}")
        print(response.text)
        raise err


def vdb_get_async_result(url, result_id, token, max_retry_for_result):
    """
    Retrieve the result.
    """
    for retry in range(max_retry_for_result):
        result_url = f"{url}/result/{result_id}"
        result = requests.get(
            result_url,
            headers={"Authorization": token, "Content-Type": "application/json"},
        )
        if not (200 <= result.status_code <= 299):
            print(f"status_code {result.status_code} from {result_url}")
            if hasattr(result, "text"):
                print(f"vardb resp: {result.text}")
            return []

        if not result.json()["ready"]:
            print(f"Attempt {retry}. Not yet ready: {result.text}")
            sleep(20)

        else:
            break

    if not result.json()["ready"]:
        print(f"ERROR: result not ready after {retry} attempts from {url}")
        return []

    if not result.json()["value"]:
        print("ERROR: no value returned with 'ready' result")
        return []

    return result.json()["value"]


def check_celery_connectivity(url, username, password, max_retry_for_token, max_retry_for_result):
    if not url or not username or not password:
        raise Exception('missing env vars needed for this script')

    token = vdb_get_token(username, password, url, max_retry_for_token)

    print('Submitting async query')
    query_url = f"{url}/matrices/{matrix_id}/stats/async"
    resp = requests.post(
        query_url,
        headers={"Authorization": token, "Content-Type": "application/json"},
        json={"data": gene_expr_vals},
    )

    result_id = resp.json()["result_id"]
    print(f'Async query submitted successfully. Result_id: {result_id}')

    print('Getting result using result_id...')
    result_value = vdb_get_async_result(url, result_id, token, max_retry_for_result)

    usage_notices = result_value['result']['usage_notices']
    print('Result:')
    print(f'usage notices: {usage_notices}')
    df = pd.DataFrame(result_value["result"]["records"])
    print(f'records:')
    print(df)


def main():
    url = os.environ.get("VDBMICRO_URL", False)
    username = os.environ.get("VDBMICRO_USER", False)
    password = os.environ.get("VDBMICRO_PASS", False)

    # Retry getting token this many times.
    # Getting a token should be quick as long as there
    # are processes free to pick up the request.
    max_retry_for_token = os.environ.get("MAX_RETRY_FOR_TOKEN", 3)

    # Retry get async result this many times.
    # Getting a result can take a long time (up to several minutes)
    # depending on how complex the database operations are.
    max_retry_for_result = os.environ.get("MAX_RETRY_FOR_RESULT_RETRIEVAL", 60)

    check_celery_connectivity(url, username, password, max_retry_for_token, max_retry_for_result)


main()
