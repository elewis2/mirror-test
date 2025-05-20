"""
Provides the spearman correlation endpoints.
"""

import uuid
from http import HTTPStatus
import math
import json
import lzma
import datetime
import pandas as pd
import numpy as np
from celery import shared_task
from flask import request, current_app
from flask_smorest import Blueprint, abort
from marshmallow import Schema, fields, validate
from sqlalchemy import text
from vardb_expression_api import db
from vardb_expression_api.auth import validate_token
from vardb_expression_api.db.expression import (
    check_matrix_access,
    put_gene_ids_and_expression_values_into_db,
    put_rsem_analysis_into_own_table,
    verify_matrix_id,
    get_usage_notices,
)
from vardb_expression_api.db.stats import (
    do_gene_map_for_single_gene,
    CREATE_GENE_MAP,
    GET_GENEMAPPED_INPUT,
    do_spearman_corr_on_input_analysis_id,
)

from vardb_schema.tables.expression_matrix_tables import (
    ExpressionMatrices,
    ExpressionMatrixGenes,
    ExpressionMatrixLibraries,
    ExpressionMatrixCoverageValues,
    ExpressionMatrixGeneFunctions,
    ExpressionMatrixQuartiles,
    ExpressionMatrixQCValues,
)
from vardb_schema.tables.metadata import Library, BasicAnalysis
from vardb_schema.tools.load_tools import full_name

from .matrices import matrices_blueprint, get_queue


class GeneSchema(Schema):
    gene_id = fields.String()


class AsyncRequestSchema(Schema):
    result_id = fields.UUID()


class InputGeneListSchema(Schema):
    gene_list_name = fields.String(
        metadata={'description': 'the name of the gene list to use', 'optional': True}
    )


class SpearmanSchema(Schema):
    analysis_id = fields.String(
        metadata={'description': 'the id of the analysis that the input analysis is compared to'}
    )
    sc = fields.Float(metadata={'description': 'the spearman correlation'})


class SpearmanGeneListSchema(Schema):
    list_gene_id = fields.String(
        metadata={'description': 'the id of the gene as it appears in the gene list'}
    )
    gene_used = fields.Bool(
        metadata={'description': 'true if the gene was used in the calculations'}
    )


class SpearmanListSchema(Schema):
    usage_notices = fields.List(fields.String)
    gene_list_name = fields.String(metadata={'description': 'the name of the gene list used'})
    records = fields.List(fields.Nested(SpearmanSchema()))
    gene_list = fields.List(fields.Nested(SpearmanGeneListSchema()))


blueprint = matrices_blueprint


def result_schema(schema, many=True):
    if many:
        return Schema.from_dict(
            {'result': fields.List(fields.Nested(schema))},
            name=f'{schema.__name__}ResultList',
        )
    return Schema.from_dict({'result': fields.Nested(schema)}, name=f'{schema.__name__}Result')


def get_session_id():
    return ''.join(str(uuid.uuid4()).split('-'))


def do_matrix_spearman_correlation(body, matrix_id, analysis_id):
    gene_list_name = None
    if 'gene_list_name' in body:
        gene_list_name = body['gene_list_name']

    with db.Conn() as conn:
        verify_matrix_id(conn, matrix_id)
        output = do_spearman_corr_on_input_analysis_id(
            conn=conn,
            matrix_id=matrix_id,
            analysis_id=analysis_id,
            gene_list_name=gene_list_name,
        )
        records = [row._asdict() for row in output['output']]
        gene_list = [row._asdict() for row in output['gene_list']]
        gene_list_name = output['gene_list_name']
        usage_notices = get_usage_notices(conn, matrix_id)

        # timenow is included for test purposes - it lets us check whether
        # requests are being prioritized correctly
        response = {
            'result': {
                'usage_notices': usage_notices,
                'records': records,
                'gene_list': gene_list,
                'gene_list_name': gene_list_name,
                'timenow': datetime.datetime.now().timestamp(),
            }
        }

        return response


# specify the name here or else flask assumes this is in the matrices.py file
@shared_task(ignore_result=False, name='do_async_matrix_spearman_correlation')
def do_async_matrix_spearman_correlation(body, matrix_id, analysis_id, username):
    response = do_matrix_spearman_correlation(body, matrix_id, analysis_id)
    response = json.dumps(response)
    response = response.encode('utf-8')
    return lzma.compress(response)


@blueprint.route('/<string:matrix_id>/spearman-correlation/<string:analysis_id>', methods=['GET'])
@blueprint.arguments(InputGeneListSchema)
@blueprint.response(200, result_schema(SpearmanListSchema, many=False))
def start_matrix_spearman_correlation(body, matrix_id, analysis_id):
    """
    Does spearman calculations for one analysis against a specified matrix.
    """
    token = validate_token(request)
    result = do_matrix_spearman_correlation(body, matrix_id, analysis_id)
    return db.jsonify(result)


@blueprint.route(
    '/<string:matrix_id>/spearman-correlation/<string:analysis_id>/async',
    methods=['GET'],
)
@blueprint.arguments(InputGeneListSchema)
def start_async_matrix_spearman_correlation(body, matrix_id, analysis_id):
    """
    Async version of the above endpoint. Sends the task to a queue.
    """
    token = validate_token(request)
    queue = get_queue(request.args, token)
    result = do_async_matrix_spearman_correlation.apply_async(
        [body, matrix_id, analysis_id, token['preferred_username']], queue=queue
    )
    return {'result_id': result.id}
