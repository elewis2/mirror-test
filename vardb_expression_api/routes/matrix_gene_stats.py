"""
Provides the expression endpoints.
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
    calculate_kiqr_for_single_gene,
    calculate_percentile_for_single_gene,
    calculate_zscore_for_single_gene,
    calculate_log2_zscore_with_minvals_for_single_gene,
    calculate_log2_zscore_with_no_zeroes_for_single_gene,
    calculate_percent_zeroes_for_single_gene,
    do_stats_on_input_df,
    do_gene_map_for_single_gene,
    do_stats_on_input_analysis_id,
    do_stats_for_multiple_inputs_on_single_gene,
    CREATE_GENE_MAP,
    GET_GENEMAPPED_INPUT,
    get_expression_for_gene_in_multiple_matrices,
    get_deseq_data_for_cohorts,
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


class MatrixSchema(Schema):
    entry_date = fields.Date(metadata={'example': 'Fri, 21 Feb 2020 15:40:01 GMT'})
    id = fields.String(metadata={'example': 'tcga_brca_h2_t_brca_ms_matrices_v9'})
    name = fields.String(metadata={'example': 'tcga_brca_h2_t_brca_ms_matrices'})
    version = fields.Int(metadata={'example': 9})
    deleted = fields.Bool()
    assembly_id = fields.String()
    external_source_id = fields.String()
    projects = fields.List(fields.String)
    usage_notices = fields.List(fields.String)


class GeneSchema(Schema):
    gene_id = fields.String()


class GeneFunctionsSchema(Schema):
    gene_id = fields.String()
    avg = fields.Float()
    stddev = fields.Float()


class GeneFunctionsListSchema(Schema):
    usage_notices = fields.List(fields.String)
    records = fields.List(fields.Nested(GeneFunctionsSchema()))


class GeneQuartilesSchema(Schema):
    gene_id = fields.String()
    q1 = fields.Float()
    q2 = fields.Float()
    q3 = fields.Float()


class GeneQuartilesListSchema(Schema):
    usage_notices = fields.List(fields.String)
    records = fields.List(fields.Nested(GeneQuartilesSchema()))


class QCCohortSchema(Schema):
    cohort_id = fields.String()


class QCCohortListSchema(Schema):
    usage_notices = fields.List(fields.String())
    records = fields.List(fields.Nested(QCCohortSchema()))


class QCValuesSchema(Schema):
    matrix_gene_id = fields.String()
    cohort_gene_id = fields.String()
    first_quartile_kiqr = fields.Float()
    median_kiqr = fields.Float()
    second_quartile_kiqr = fields.Float()
    first_quartile_percentile = fields.Float()
    median_percentile = fields.Float()
    third_quartile_percentile = fields.Float()
    first_quartile_zscore = fields.Float()
    median_zscore = fields.Float()
    third_quartile_zscore = fields.Float()


class QCValuesListSchema(Schema):
    usage_notices = fields.List(fields.String())
    records = fields.List(fields.Nested(QCValuesSchema()))


class ExpressionValueSchema(Schema):
    analysis_id = fields.String()
    expression_value = fields.Float()


class ExpressionValuesListSchema(Schema):
    usage_notices = fields.List(fields.String)
    records = fields.List(fields.Nested(ExpressionValueSchema()))


class LibrarySchema(Schema):
    library_id = fields.UUID()
    library_name = fields.String()
    analysis_id = fields.String()
    analysis_object_id = fields.String()
    output_data_path = fields.String()


class AsyncRequestSchema(Schema):
    result_id = fields.UUID()


class InputRpkmSchema(Schema):
    expression_value = fields.Float(
        metadata={
            'description': 'The experimental expression_value value for the current gene to compare to the current matrix'
        },
    )


class InputRpkmGeneSchema(InputRpkmSchema):
    gene_id = fields.String(
        required=True,
        metadata={'description': 'The ID of the gene as it appears in the matrix'},
    )


class InputRpkmGeneListSchema(Schema):
    data = fields.List(
        fields.Nested(InputRpkmGeneSchema),
        required=True,
        validate=validate.Length(min=1),
    )


class InputExpvalSchema(Schema):
    expression_value = fields.Float(
        metadata={
            'description': 'The experimental expression_value value for the current gene to compare to the current matrix'
        },
    )
    label = fields.String()


class InputExpvalListSchema(InputExpvalSchema):
    data = fields.List(fields.Nested(InputExpvalSchema))


class InputExpvalGeneSchema(InputExpvalSchema):
    gene_id = fields.String(
        required=True,
        metadata={'description': 'The ID of the gene as it appears in the matrix'},
    )
    expression_values = fields.List(fields.Nested(InputExpvalSchema))


class InputExpvalGeneListSchema(Schema):
    data = fields.List(
        fields.Nested(InputExpvalGeneSchema),
        required=True,
        validate=validate.Length(min=1),
    )


class StatsSchema(Schema):
    percentile = fields.Float(
        metadata={
            'description': 'The percentile of the input expression value as compared to the values in the matrix'
        }
    )
    kiqr = fields.Float(
        metadata={
            'description': 'The kth interquartile range of the input expression value as compared to the distribution in the matrix'
        }
    )
    zscore = fields.Float(
        metadata={
            'description': 'The zscore of the input expression value as compared to the values in the matrix'
        }
    )
    log2_zscore_with_minvals = fields.Float(
        metadata={
            'description': 'the zscore of the input expression value compared to the values in the matrix, where input value and matrix values are all given a minimum value and log2 is applied'
        }
    )
    log2_zscore_with_no_zeroes = fields.Float(
        metadata={
            'description': 'the zscore of the input expression value compared to the values in the matrix, where only matrix values > 0 are included and log2 is applied'
        }
    )
    percent_zeroes = fields.Float(
        metadata={'description': 'the percent of values that are zero for this gene in this matrix'}
    )


class StatsListSchema(Schema):
    usage_notices = fields.List(fields.String)
    records = fields.List(fields.Nested(StatsSchema()))


class StatsVerboseSchema(StatsSchema):
    input_gene_id = fields.String(metadata={'description': 'The input gene ID'})
    matrix_gene_id = fields.String(
        metadata={'description': 'The ID of the gene as it appears in the matrix'}
    )
    expression_value = fields.Float(metadata={'description': 'The input RPKM'})
    percentile = fields.Float(
        metadata={
            'description': 'The percentile of the input RPKM as compared to the values in the matrix'
        }
    )
    kiqr = fields.Float(
        metadata={
            'description': 'The kth interquartile range of the input RPKM as compared to the distribution in the matrix'
        }
    )
    zscore = fields.Float(
        metadata={
            'description': 'The zscore of the input expression value as compared to the values in the matrix'
        }
    )
    log2_zscore_with_minvals = fields.Float(
        metadata={
            'description': 'the zscore of the input expression value compared to the values in the matrix, where input value and matrix values are all given a minimum value and log2 is applied'
        }
    )
    log2_zscore_with_no_zeroes = fields.Float(
        metadata={
            'description': 'the zscore of the input expression value compared to the values in the matrix, where only matrix values > 0 are included and log2 is applied'
        }
    )
    percent_zeroes = fields.Float(
        metadata={'description': 'the percent of values that are zero for this gene in this matrix'}
    )


class StatsVerboseListSchema(Schema):
    usage_notices = fields.List(fields.String)
    records = fields.List(fields.Nested(StatsVerboseSchema()))


class StatsVerboseFromAnalysisSchema(StatsSchema):
    input_gene_id = fields.String(metadata={'description': 'The input gene ID'})
    matrix_gene_id = fields.String(
        metadata={'description': 'The ID of the gene as it appears in the matrix'}
    )
    expression_value = fields.Float(metadata={'description': 'The input RPKM'})
    percentile = fields.Float(
        metadata={
            'description': 'The percentile of the input RPKM as compared to the values in the matrix'
        }
    )
    kiqr = fields.Float(
        metadata={
            'description': 'The kth interquartile range of the input RPKM as compared to the distribution in the matrix'
        }
    )
    zscore = fields.Float(
        metadata={
            'description': 'The zscore of the input expression value as compared to the values in the matrix'
        }
    )
    log2_zscore_with_minvals = fields.Float(
        metadata={
            'description': 'the zscore of the input expression value compared to the values in the matrix, where input value and matrix values are all given a minimum value and log2 is applied'
        }
    )
    log2_zscore_with_no_zeroes = fields.Float(
        metadata={
            'description': 'the zscore of the input expression value compared to the values in the matrix, where only matrix values > 0 are included and log2 is applied'
        }
    )
    percent_zeroes = fields.Float(
        metadata={'description': 'the percent of values that are zero for this gene in this matrix'}
    )


class StatsVerboseFromAnalysisListSchema(Schema):
    usage_notices = fields.List(fields.String)
    records = fields.List(fields.Nested(StatsVerboseFromAnalysisSchema()))


class InputGeneListSchema(Schema):
    gene_list_name = fields.String(
        metadata={'description': 'the name of the gene list to use', 'optional': True}
    )


class InputMatrixListSchema(Schema):
    matrix_ids = fields.List(fields.String)


def result_schema(schema, many=True):
    if many:
        return Schema.from_dict(
            {'result': fields.List(fields.Nested(schema))},
            name=f'{schema.__name__}ResultList',
        )
    return Schema.from_dict({'result': fields.Nested(schema)}, name=f'{schema.__name__}Result')


blueprint = matrices_blueprint


def get_session_id():
    return ''.join(str(uuid.uuid4()).split('-'))


# stats on an input dict of gene:expression value


def do_gene_stats_multiple(body, matrix_id):
    """Defines the work for both async and sync versions of the endpoint."""
    df = pd.DataFrame(body['data'])
    if df.empty:
        return {'result': {'usage_notices': [], 'records': []}}

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')

        output = do_stats_on_input_df(conn, df, matrix_id)

        records = output.to_dict(orient='records')
        usage_notices = get_usage_notices(conn, matrix_id)
        return {'result': {'usage_notices': usage_notices, 'records': records}}


@shared_task(ignore_result=False, name='do_async_gene_stats_multiple')
def do_async_gene_stats_multiple(username, matrix_id, body):
    """This is the func picked up by the celery worker for the sync version
    of the endpoint. Gets the result and compresses it for storage in the result backend.
    """
    response = do_gene_stats_multiple(body, matrix_id)
    response = json.dumps(response)
    response = response.encode('utf-8')
    return lzma.compress(response)


@blueprint.route('/<string:matrix_id>/stats', methods=['POST'])
@blueprint.arguments(InputRpkmGeneListSchema)
@blueprint.response(200, result_schema(StatsVerboseSchema, many=False))
def start_gene_stats_multiple(body, matrix_id):
    """"""
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    result = do_gene_stats_multiple(body, matrix_id)
    return db.jsonify(result)


@blueprint.route('/<string:matrix_id>/stats/async', methods=['POST'])
@blueprint.arguments(InputRpkmGeneListSchema)
def start_async_gene_stats_multiple(body, matrix_id):
    """
    Async version of the above endpoint. Sends the task to a queue.
    """
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    queue = get_queue(request.args, token)
    result = do_async_gene_stats_multiple.apply_async(
        [token['preferred_username'], matrix_id, body], queue=queue
    )
    return {'result_id': result.id}


# stats on an input analysis_id


def do_stats_on_analysis_id(body, matrix_id, analysis_id):
    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')
        with conn.begin():
            analysis_id_found = conn.execute(
                text(
                    """
            select exists (
                select analysis_id from data.rsem_genes
                where analysis_id = :analysis_id
            );
        """
                ),
                {'analysis_id': analysis_id},
            ).fetchall()[0][0]
        if not analysis_id_found:
            abort(HTTPStatus.NOT_FOUND, 'rsem analysis not found')

        output = do_stats_on_input_analysis_id(conn, analysis_id, matrix_id)

        records = output.to_dict(orient='records')
        usage_notices = get_usage_notices(conn, matrix_id)
        return {'result': {'usage_notices': usage_notices, 'records': records}}


@shared_task(ignore_result=False, name='do_async_stats_on_analysis_id')
def do_async_stats_on_analysis_id(username, matrix_id, analysis_id, body):
    """This is the func picked up by the celery worker for the sync version
    of the endpoint. Gets the result and compresses it for storage in the result backend.
    """
    response = do_stats_on_analysis_id(body, matrix_id, analysis_id)
    response = json.dumps(response)
    response = response.encode('utf-8')
    return lzma.compress(response)


@blueprint.route(
    '/<string:matrix_id>/stats-from-rsem-analysis/<string:analysis_id>',
    methods=['POST'],
)
@blueprint.response(200, result_schema(StatsVerboseFromAnalysisSchema, many=False))
def start_stats_on_analysis_id(matrix_id, analysis_id):
    """
    Batch calculate the stats against the current matrix

    Calculate percentile and kIQR for input expression_value values against the current matrix
    """
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    result = do_stats_on_analysis_id(body, matrix_id, analysis_id)
    return db.jsonify(result)


@blueprint.route(
    '/<string:matrix_id>/stats-from-rsem-analysis/<string:analysis_id>/async',
    methods=['POST'],
)
@blueprint.response(200, result_schema(StatsVerboseFromAnalysisSchema, many=False))
def start_async_stats_on_analysis_id(matrix_id, analysis_id):
    """
    Async version of the above endpoint. Sends the task to a queue.
    """
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    queue = get_queue(request.args, token)
    result = do_async_stats_on_analysis_id.apply_async(
        [token['preferred_username'], matrix_id, analysis_id, body],
        queue=queue,
    )

    return {'result_id': result.id}


# can probably sunset this (or the next one)
# stats on a single input gene:expval pair
# there are two other ways to do this now


def do_gene_stats_single(body, matrix_id, gene_id):
    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)

        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')

        percentile = calculate_percentile_for_single_gene(
            conn, matrix_id, gene_id, body['expression_value']
        )
        kiqr = calculate_kiqr_for_single_gene(conn, matrix_id, gene_id, body['expression_value'])
        zscore = calculate_zscore_for_single_gene(
            conn, matrix_id, gene_id, body['expression_value']
        )
        log2_zscore_with_minvals = calculate_log2_zscore_with_minvals_for_single_gene(
            conn, matrix_id, gene_id, body['expression_value']
        )
        log2_zscore_with_no_zeroes = calculate_log2_zscore_with_no_zeroes_for_single_gene(
            conn, matrix_id, gene_id, body['expression_value']
        )
        percent_zeroes = calculate_percent_zeroes_for_single_gene(conn, matrix_id, gene_id)
        records = [
            {
                'percentile': percentile,
                'kiqr': kiqr,
                'zscore': zscore,
                'log2_zscore_with_minvals': log2_zscore_with_minvals,
                'log2_zscore_with_no_zeroes': log2_zscore_with_no_zeroes,
                'percent_zeroes': percent_zeroes,
            }
        ]
        usage_notices = get_usage_notices(conn, matrix_id)
        return {'result': {'usage_notices': usage_notices, 'records': records}}


@shared_task(ignore_result=False, name='do_async_gene_stats_single')
def do_async_gene_stats_single(username, matrix_id, gene_id, body):
    """This is the func picked up by the celery worker for the sync version
    of the endpoint. Gets the result and compresses it for storage in the result backend.
    """
    response = do_gene_stats_single(body, matrix_id, gene_id)
    response = json.dumps(response)
    response = response.encode('utf-8')
    return lzma.compress(response)


@blueprint.route('/<string:matrix_id>/genes/<string:gene_id>/stats', methods=['POST'])
@blueprint.arguments(InputRpkmSchema)
@blueprint.response(200, result_schema(StatsSchema, many=False))
def start_gene_stats_single(body, matrix_id, gene_id):
    """
    Calculate the stats for a given gene against the current matrix

    Gets the percentile and kiqr of an expression_value value for a single gene compared to the current matrix
    """
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    result = do_gene_stats_single(body, matrix_id, gene_id)
    return db.jsonify(result)


@blueprint.route('/<string:matrix_id>/genes/<string:gene_id>/stats/async', methods=['POST'])
@blueprint.arguments(InputRpkmSchema)
def start_async_gene_stats_single(body, matrix_id, gene_id):
    """
    Async version of the above endpoint. Sends the task to a queue.
    """
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    queue = get_queue(request.args, token)
    result = do_async_gene_stats_single.apply_async(
        [token['preferred_username'], matrix_id, gene_id, body],
        queue=queue,
    )
    return {'result_id': result.id}


# can probably sunset this
# stats on multiple values for a single gene


def do_gene_stats_single_gene_multi_input(body, matrix_id, gene_id):
    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)

        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')

        df = pd.DataFrame(body['data'], columns=['label', 'expression_value'])
        output_df = do_stats_for_multiple_inputs_on_single_gene(conn, df, matrix_id, gene_id)

        records = output_df.to_dict(orient='records')
        usage_notices = get_usage_notices(conn, matrix_id)
        return {'result': {'usage_notices': usage_notices, 'records': records}}


@shared_task(ignore_result=False, name='do_async_gene_stats_single_gene_multi_input')
def do_async_gene_stats_single_gene_multi_input(username, matrix_id, analysis_id, body):
    """This is the func picked up by the celery worker for the sync version
    of the endpoint. Gets the result and compresses it for storage in the result backend.
    """
    response = do_gene_stats_single_gene_multi_input(body, matrix_id, gene_id)
    response = json.dumps(response)
    response = response.encode('utf-8')
    return lzma.compress(response)


@blueprint.route('/<string:matrix_id>/genes/<string:gene_id>/stats-multi-input', methods=['POST'])
@blueprint.arguments(InputExpvalListSchema)
@blueprint.response(200, result_schema(StatsSchema, many=True))
def start_gene_stats_single_gene_multi_input(body, matrix_id, gene_id):
    """
    Calculate the stats for multiple values for a given gene against the current matrix

    Gets percentile, kiqr and zscore for multiple labelled input values
    for a single gene compared to the current matrix.
    """
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    result = do_gene_stats_single_gene_multi_input(body, matrix_id, gene_id)
    return db.jsonify(result)


@blueprint.route('/<string:matrix_id>/genes/<string:gene_id>/stats-multi-input', methods=['POST'])
@blueprint.arguments(InputExpvalListSchema)
def start_async_gene_stats_single_gene_multi_input(body, matrix_id, gene_id):
    """
    Async version of the above endpoint. Sends the task to a queue.
    """
    token = validate_token(request)
    with db.Conn() as conn:
        check_matrix_access(conn, token, matrix_id)
    queue = get_queue(request.args, token)
    result = result = do_async_gene_stats_single_gene_multi_input.apply_async(
        [token['preferred_username'], matrix_id, gene_id, body],
        queue=queue,
    )
    return {'result_id': result.id}
