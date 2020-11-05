# VarDB Expression Microservice Examples

- [How to use the 'stats' endpoint](#how-to-use-the-stats-endpoint)

## How to use the 'stats' endpoint

In the sample code below, the file 'tcga_test_values.csv' should have the same format as the file 'tcga_test_values.csv' in this repo's /tests directory.

```python
import pandas as pd
import request
import json

df = pd.read_csv('../tcga_test_values.csv', names=['gene_id','expression_value'])
input_data = df.to_dict(orient='records')
stats = requests.post(
    'https://vardbmicro.bcgsc.ca/matrices/<matrix-id>/stats',
    headers={"Authorization": token, "Content-Type": "application/json"},
    json={"data": input_data},
)
result_df = pd.DataFrame(json.loads(stats.text)['result'])
```
