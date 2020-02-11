from flask import Blueprint, abort
from pathlib import Path
import os
import json
import pandas as pd


from jsonschema import validate
from jsonschema.exceptions import ValidationError

from vardb_expression_api import vardb_expression_api as vdb_api


from get_kiqrs_and_percentiles import do_calculations


bp = Blueprint('expression_calculations', __name__, url_prefix='/expression_calculations')


GENE_ID_AND_RPKM_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {"gene_id": {"type": "string"}, "rpkm": {"type": "number"}},
        "required_properties": ['gene_id', 'rpkm'],
        "minProperties": 2,
    },
    "minItems": 1,
}


def validate_json(json_input):
    try:
        validate(json_input, schema=GENE_ID_AND_RPKM_SCHEMA)
        return True
    except ValidationError as e:
        abort(404, f'json validation failed with error {e}')


def put_gene_ids_and_rpkms_into_db(conn, temp_tablename, df):
    conn.execute(f"""create temp table {temp_tablename} (gene_id text, rpkm float);""")

    # TODO use escape
    def insert_row(row):
        conn.execute(
            f"""insert into {temp_tablename} (gene_id, rpkm) values ('{row.gene_id}', {row.rpkm});"""
        )

    df.apply(insert_row, axis=1)


@bp.route('/percentile_and_kiqr/<string:matrix_id>/<string:json_input>', methods=['GET'])
def percentile_and_kiqr(matrix_id, json_input):
    validate_json(json.loads(json_input))
    df = pd.read_json(json_input)
    with vdb_api.Conn() as conn:
        raw_input_tablename = f'raw_input_{matrix_id}'
        vdb_api.verify_matrix_id(conn, matrix_id)
        put_gene_ids_and_rpkms_into_db(conn, raw_input_tablename, df)
        output = do_calculations(
            conn=conn, session_id='1', matrix_id=matrix_id, raw_input_table=raw_input_tablename
        )
        return vdb_api.jsonify_result(output)
