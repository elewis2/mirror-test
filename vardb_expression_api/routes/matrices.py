"""
Provides the expression endpoints.
"""
import uuid
from http import HTTPStatus
import math
import json
import pandas as pd
import numpy as np
from flask import request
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
    CREATE_GENE_MAP,
    GET_GENEMAPPED_INPUT,
    do_spearman_corr_on_input_analysis_id,
    get_expression_for_gene_in_multiple_matrices,
    get_deseq_data_for_cohorts,
    put_labels_and_expression_values_into_db,
    calculate_percentile_for_multiple_values_for_single_gene,
    calculate_kiqr_for_multiple_values_for_single_gene,
    calculate_zscore_for_multiple_values_for_single_gene,
    calculate_log2_zscore_with_minvals_for_multiple_values_for_single_gene,
    calculate_log2_zscore_with_no_zeroes_for_multiple_values_for_single_gene,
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


class InputRpkmSchema(Schema):
    expression_value = fields.Float(
        metadata={
            'description': 'The experimental expression_value value for the current gene to compare to the current matrix'
        },
    )


class InputRpkmGeneSchema(InputRpkmSchema):
    gene_id = fields.String(
        required=True, metadata={'description': 'The ID of the gene as it appears in the matrix'}
    )


class InputRpkmGeneListSchema(Schema):
    data = fields.List(
        fields.Nested(InputRpkmGeneSchema), required=True, validate=validate.Length(min=1)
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
        required=True, metadata={'description': 'The ID of the gene as it appears in the matrix'}
    )
    expression_values = fields.List(fields.Nested(InputExpvalSchema))


class InputExpvalGeneListSchema(Schema):
    data = fields.List(
        fields.Nested(InputExpvalGeneSchema), required=True, validate=validate.Length(min=1)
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


class InputMatrixListSchema(Schema):
    matrix_ids = fields.List(fields.String)


class AllExpressionForGeneSchema(Schema):
    matrix_id = fields.String()
    analysis_id = fields.String()
    expression_value = fields.String()
    expression_type = fields.String()


class AllExpressionForGeneListSchema(Schema):
    usage_notices = fields.List(fields.String)
    records = fields.List(fields.Nested(AllExpressionForGeneSchema()))


class DESeqSchema(Schema):
    cohort_a_id = fields.String()
    cohort_b_id = fields.String()
    cohort_a_gene_id = fields.String()
    cohort_b_gene_id = fields.String()
    base_mean = fields.Float()
    log2_fold_change = fields.Float()
    lfc_se = fields.Float()
    stat = fields.Float()
    pvalue = fields.Float()
    padj = fields.Float()


class DESeqListSchema(Schema):
    records = fields.List(fields.Nested(DESeqSchema()))


def result_schema(schema, many=True):
    if many:
        return Schema.from_dict(
            {"result": fields.List(fields.Nested(schema))}, name=f'{schema.__name__}ResultList'
        )
    return Schema.from_dict({"result": fields.Nested(schema)}, name=f'{schema.__name__}Result')


blueprint = Blueprint('matrices', __name__, url_prefix='/matrices')


def get_session_id():
    return ''.join(str(uuid.uuid4()).split('-'))


@blueprint.route('', methods=['GET'])
@blueprint.response(200, result_schema(MatrixSchema))
def get_matrices():
    """
    Gets the list of matrices currently in the db.
    """
    conn = db.get_conn()
    matrix_names = conn.execute(
        f"""
        select * from {full_name(ExpressionMatrices)};

        """
    ).fetchall()
    return db.jsonify_result(matrix_names)


@blueprint.route('/<string:matrix_id>/libraries', methods=['GET'])
@blueprint.response(200, result_schema(LibrarySchema))
def get_libraries_for_matrix(matrix_id):
    """
    Gets the list of libraries in the matrix with the specified id
    """
    token = validate_token(request)

    conn = db.get_conn()

    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if not matrix_id_found:
        abort(HTTPStatus.NOT_FOUND, 'matrix id not found')

    check_matrix_access(conn, token, matrix_id)

    stmt = text(
        f"""SELECT
        DISTINCT eml.library_id,
        ml.library_name,
        eml.analysis_id,
        mba.analysis_object_id,
        mba.output_data_path
    FROM
        { full_name(ExpressionMatrixLibraries) } eml
        join { full_name(Library) } ml on library_id = ml.id
        join { full_name(BasicAnalysis) } mba on analysis_id = mba.id
    WHERE
        matrix_id = :m_id;
    """
    )
    records = conn.execute(stmt, m_id=matrix_id).fetchall()
    records = [dict(row) for row in records]
    usage_notices = get_usage_notices(conn, matrix_id)
    return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})


@blueprint.route('/<string:matrix_id>/genes', methods=['GET'])
@blueprint.response(200, result_schema(GeneSchema))
def get_genes_for_matrix(matrix_id):
    """
    Gets the list of genes in the matrix with the specified id
    """
    conn = db.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"select gene_id from {full_name(ExpressionMatrixGenes)} where matrix_id = :m_id;"
        )
        records = conn.execute(stmt, m_id=matrix_id).fetchall()
        records = [dict(row) for row in records]
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})

    else:
        abort(HTTPStatus.NOT_FOUND, 'matrix id not found')


@blueprint.route('/<string:matrix_id>/qc-cohorts', methods=['GET'])
@blueprint.response(200, result_schema(QCCohortListSchema))
def get_qc_cohorts_for_matrix(matrix_id):
    """
    Gets the list of cohorts for which there are qc values available for this matrix
    """
    conn = db.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"""select distinct cohort_id
            from expression_matrices.expression_matrix_qc_values
            where matrix_id = :m_id;"""
        )
        records = conn.execute(stmt, m_id=matrix_id).fetchall()
        records = [dict(row) for row in records]
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})

    else:
        abort(HTTPStatus.NOT_FOUND, 'matrix id not found')


@blueprint.route('/<string:matrix_id>/qc-values/<string:cohort_id>', methods=['GET'])
@blueprint.response(200, result_schema(QCValuesListSchema, many=False))
def get_qc_values_for_matrix(matrix_id, cohort_id):
    """
    Gets the list of qc values for this matrix and this cohort
    """
    conn = db.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"""
            select distinct
            matrix_gene_id,
            cohort_gene_id,
            qc_type,
            qc_value
            from {full_name(ExpressionMatrixQCValues)}
            where matrix_id = :m_id
            and cohort_id = :cohort_id;"""
        )

        usage_notices = get_usage_notices(conn, matrix_id)
        records = conn.execute(stmt, m_id=matrix_id, cohort_id=cohort_id).fetchall()
        if records:
            orig_df = pd.DataFrame(records, columns=records[0].keys())
            df = orig_df[['matrix_gene_id', 'cohort_gene_id']].copy()
            df.drop_duplicates(inplace=True)
            for qc_type in [
                'first_quartile_kiqr',
                'median_kiqr',
                'third_quartile_kiqr',
                'first_quartile_percentile',
                'median_percentile',
                'third_quartile_percentile',
                'first_quartile_zscore',
                'median_zscore',
                'third_quartile_zscore',
                'first_quartile_zscore_on_log2_with_minval',
                'median_zscore_on_log2_with_minval',
                'third_quartile_zscore_on_log2_with_minval',
                'first_quartile_zscore_on_log2_with_no_zeroes',
                'median_zscore_on_log2_with_no_zeroes',
                'third_quartile_zscore_on_log2_with_no_zeroes',
                'other',
            ]:
                qc_type_df = orig_df[orig_df['qc_type'] == qc_type]
                if qc_type_df.shape[0] == 0:
                    df[qc_type] = None
                else:
                    qc_type_df = qc_type_df.rename(columns={'qc_value': qc_type})
                    qc_type_df = qc_type_df.drop('qc_type', axis=1)
                    df = df.merge(qc_type_df, how='left', on=['matrix_gene_id', 'cohort_gene_id'])

            records = json.loads(df.to_json(orient='records'))
        else:
            records = []

        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})
    else:
        abort(HTTPStatus.NOT_FOUND, 'matrix id not found')


@blueprint.route('/<string:matrix_id>/gene-functions', methods=['GET'])
@blueprint.response(200, result_schema(GeneFunctionsListSchema, many=False))
def get_gene_averages_for_matrix(matrix_id):
    """
    Gets the list of genes in the matrix with the specified id
    """
    conn = db.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"""
            select gene_id,
            expression_value_avg as avg,
            expression_value_stddev as stddev
            from {full_name(ExpressionMatrixGeneFunctions)}
            where matrix_id = :m_id;"""
        )
        records = conn.execute(stmt, m_id=matrix_id).fetchall()
        records = [dict(row) for row in records]
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})
    else:
        abort(HTTPStatus.NOT_FOUND, 'matrix id not found')


@blueprint.route('/<string:matrix_id>/gene-quartiles', methods=['GET'])
@blueprint.response(200, result_schema(GeneQuartilesListSchema, many=False))
def get_quartiles_for_matrix(matrix_id):
    """
    Gets the list of genes in the matrix with the specified id
    """
    conn = db.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"""
            select gene_id,
            expression_value_q1 as q1,
            expression_value_q2 as q2,
            expression_value_q3 as q3
            from {full_name(ExpressionMatrixQuartiles)}
            where matrix_id = :m_id;"""
        )

        usage_notices = get_usage_notices(conn, matrix_id)
        records = conn.execute(stmt, m_id=matrix_id).fetchall()
        records = [dict(row) for row in records]
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})
    else:
        abort(HTTPStatus.NOT_FOUND, 'matrix id not found')


@blueprint.route('/<string:matrix_id>/genes/<string:gene_id>/expression-values', methods=['GET'])
@blueprint.response(200, result_schema(ExpressionValueSchema, many=False))
def get_all_expression_values_for_gene_in_matrix(matrix_id, gene_id):
    """
    Gets the list of expression values for the given gene in the given matrix.
    """
    conn = db.get_conn()
    matrix_id_found = verify_matrix_id(conn, matrix_id)
    if matrix_id_found:
        stmt = text(
            f"select gene_id from {full_name(ExpressionMatrixGenes)} where matrix_id = :m_id;"
        )
        genes_for_matrix = conn.execute(stmt, m_id=matrix_id).fetchall()
        if gene_id in [item[0] for item in genes_for_matrix]:
            stmt = text(
                f"""
            select analysis_id, expression_value from {full_name(ExpressionMatrixCoverageValues)}
            where matrix_id = :m_id
            and gene_id = :g_id;
            """
            )
            records = conn.execute(stmt, m_id=matrix_id, g_id=gene_id).fetchall()
            records = [dict(row) for row in records]
            usage_notices = get_usage_notices(conn, matrix_id)
            return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})
        else:
            abort(HTTPStatus.NOT_FOUND, 'gene id not found in matrix')
    else:
        abort(HTTPStatus.NOT_FOUND, 'matrix id not found')


@blueprint.route('/<string:matrix_id>/stats', methods=['POST'])
@blueprint.arguments(InputRpkmGeneListSchema)
@blueprint.response(200, result_schema(StatsVerboseSchema, many=False))
def gene_stats_multiple(body, matrix_id):
    """
    Batch calculate the stats against the current matrix

    Calculate percentile and kIQR for input expression_value values against the current matrix
    """
    token = validate_token(request)
    df = pd.DataFrame(body['data'])
    if df.empty:
        return db.jsonify({"result": {"usage_notices": [], "records": []}})

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')
        check_matrix_access(conn, token, matrix_id)

        output = do_stats_on_input_df(conn, df, matrix_id)

        records = output.to_dict(orient='records')
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})


@blueprint.route(
    '/<string:matrix_id>/stats-from-rsem-analysis/<string:analysis_id>', methods=['POST']
)
@blueprint.response(200, result_schema(StatsVerboseFromAnalysisSchema, many=False))
def gene_analysis_stats(matrix_id, analysis_id):
    """
    Batch calculate the stats against the current matrix

    Calculate percentile and kIQR for input expression_value values against the current matrix
    """
    token = validate_token(request)

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)
        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')
        check_matrix_access(conn=conn, token=token, matrix_id=matrix_id)

        analysis_id_found = conn.execute(
            text(
                """
            select exists (
                select analysis_id from data.rsem_genes
                where analysis_id = :analysis_id
            );
        """
            ),
            analysis_id=analysis_id,
        ).fetchall()[0][0]
        if not analysis_id_found:
            abort(HTTPStatus.NOT_FOUND, 'rsem analysis not found')

        output = do_stats_on_input_analysis_id(conn, analysis_id, matrix_id)

        records = output.to_dict(orient='records')
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})


@blueprint.route('/<string:matrix_id>/genes/<string:gene_id>/stats', methods=['POST'])
@blueprint.arguments(InputRpkmSchema)
@blueprint.response(200, result_schema(StatsSchema, many=False))
def gene_stats_single(body, matrix_id, gene_id):
    """
    Calculate the stats for a given gene against the current matrix

    Gets the percentile and kiqr of an expression_value value for a single gene compared to the current matrix
    """
    token = validate_token(request)

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)

        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')

        check_matrix_access(conn, token, matrix_id)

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
                "percentile": percentile,
                "kiqr": kiqr,
                "zscore": zscore,
                "log2_zscore_with_minvals": log2_zscore_with_minvals,
                "log2_zscore_with_no_zeroes": log2_zscore_with_no_zeroes,
                "percent_zeroes": percent_zeroes,
            }
        ]
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})


@blueprint.route(
    '/<string:matrix_id>/genes/<string:gene_id>/stats-multi-input-dev', methods=['POST']
)
@blueprint.arguments(InputExpvalListSchema)
@blueprint.response(200, result_schema(StatsSchema, many=True))
def gene_stats_single_multi_input_dev(body, matrix_id, gene_id):
    """
    Calculate the stats for a given gene against the current matrix

    Gets the percentile and kiqr of an expression_value value for a single gene compared to the current matrix
    """
    token = validate_token(request)

    with db.Conn() as conn:
        matrix_id_found = verify_matrix_id(conn, matrix_id)

        if not matrix_id_found:
            abort(HTTPStatus.NOT_FOUND, 'matrix id not found')

        check_matrix_access(conn, token, matrix_id)

        chunk_size = 100
        orig_df = pd.DataFrame(body['data'], columns=['label', 'expression_value'])
        num_chunks = math.ceil(len(orig_df) / chunk_size)
        chunks = np.array_split(orig_df, num_chunks)

        output_list = []

        for df in chunks:
            raw_input_tablename = put_labels_and_expression_values_into_db(conn, df)

            def get_log2_expval_with_minval(expression_value):
                if expression_value < 0.001:
                    expression_value = 0.001
                return math.log(expression_value, 2)

            df['log2_expression_value_with_minval'] = df['expression_value'].apply(
                get_log2_expval_with_minval
            )
            raw_input_tablename2 = put_labels_and_expression_values_into_db(
                conn,
                df[['label', 'log2_expression_value_with_minval']],
                expression_value_key='log2_expression_value_with_minval',
            )

            def get_log2_expval_no_zeroes(expression_value):
                if expression_value == 0:
                    return None
                return math.log(expression_value, 2)

            df['log2_expression_value_no_zeroes'] = df['expression_value'].apply(
                get_log2_expval_no_zeroes
            )
            prepped_df = df[['label', 'log2_expression_value_no_zeroes']].copy()
            prepped_df = prepped_df[~pd.isnull(prepped_df['log2_expression_value_no_zeroes'])]
            raw_input_tablename3 = put_labels_and_expression_values_into_db(
                conn, prepped_df, expression_value_key='log2_expression_value_no_zeroes'
            )

            percentile = calculate_percentile_for_multiple_values_for_single_gene(
                conn, matrix_id, gene_id, raw_input_tablename
            )

            kiqr = calculate_kiqr_for_multiple_values_for_single_gene(
                conn, matrix_id, gene_id, raw_input_tablename
            )

            zscore = calculate_zscore_for_multiple_values_for_single_gene(
                conn, matrix_id, gene_id, raw_input_tablename
            )
            log2_zscore_with_minvals = (
                calculate_log2_zscore_with_minvals_for_multiple_values_for_single_gene(
                    conn, matrix_id, gene_id, raw_input_tablename2
                )
            )
            log2_zscore_with_no_zeroes = (
                calculate_log2_zscore_with_no_zeroes_for_multiple_values_for_single_gene(
                    conn, matrix_id, gene_id, raw_input_tablename3
                )
            )
            percent_zeroes = calculate_percent_zeroes_for_single_gene(conn, matrix_id, gene_id)

            temp_df = df.merge(percentile, how='outer', on='label')
            df = df.merge(kiqr, how='outer', on='label')
            df = df.merge(zscore, how='outer', on='label')
            df = df.merge(log2_zscore_with_minvals, how='outer', on='label')
            df = df.merge(log2_zscore_with_no_zeroes, how='outer', on='label')
            df['percent_zeroes'] = percent_zeroes
            output_list.append(df)

        output_df = pd.concat(output_list)

        records = output_df.to_dict(orient='records')
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})


@blueprint.route('/<string:matrix_id>/gene-mapping/<string:gene_id>', methods=['GET'])
def find_gene_id(matrix_id, gene_id):
    """
    Map a gene to its equivalent gene in a given matrix

    Gets the id of the gene in the matrix corresponding to the input gene id, if any.
    Checks for the gene id in the list of matrix genes where the external_gene_id
    matches the input gene_id (eg 'ENS001' to 'ENS001.6_hg19'), or where the gene_id
    in the list of matrix genes matches the input gene id via the gene_cross_reference table
    (eg 'ENS001' to 'TGCA|13234_hg19').

    Returns:
        the id of the gene as it appears in the matrix definition.
    """
    token = validate_token(request)

    with db.Conn() as conn:
        verify_matrix_id(conn, matrix_id)
        session_id = get_session_id()
        matching_genes = do_gene_map_for_single_gene(
            conn=conn, session_id=session_id, matrix_id=matrix_id, gene_id=gene_id
        )
        return db.jsonify_result(matching_genes)


@blueprint.route('/<string:matrix_id>/spearman-correlation/<string:analysis_id>', methods=['GET'])
@blueprint.arguments(InputGeneListSchema)
@blueprint.response(200, result_schema(SpearmanListSchema, many=False))
def do_matrix_spearman_correlation(body, matrix_id, analysis_id):
    """ """
    token = validate_token(request)

    gene_list_name = None
    if 'gene_list_name' in body:
        gene_list_name = body['gene_list_name']

    with db.Conn() as conn:
        verify_matrix_id(conn, matrix_id)
        output = do_spearman_corr_on_input_analysis_id(
            conn=conn, matrix_id=matrix_id, analysis_id=analysis_id, gene_list_name=gene_list_name
        )
        records = [dict(row) for row in output['output']]
        gene_list = [dict(row) for row in output['gene_list']]
        gene_list_name = output['gene_list_name']
        usage_notices = get_usage_notices(conn, matrix_id)
        return db.jsonify(
            {
                "result": {
                    "usage_notices": usage_notices,
                    "records": records,
                    "gene_list": gene_list,
                    "gene_list_name": gene_list_name,
                }
            }
        )


@blueprint.route('/<string:gene_id>/expression-values', methods=['GET'])
@blueprint.arguments(InputMatrixListSchema)
@blueprint.response(200, result_schema(AllExpressionForGeneListSchema, many=False))
def get_all_expression_for_gene_in_multiple_matrices(body, gene_id):
    """ """
    token = validate_token(request)

    matrix_list = body['matrix_ids']

    with db.Conn() as conn:
        usage_notices = []

        for matrix_id in matrix_list:
            verify_matrix_id(conn, matrix_id)
            usage_notices.extend(get_usage_notices(conn, matrix_id))

        output = get_expression_for_gene_in_multiple_matrices(conn, gene_id, matrix_list)
        records = [dict(row) for row in output]

        return db.jsonify({"result": {"usage_notices": usage_notices, "records": records}})


@blueprint.route('/deseq/<string:cohort_a_id>/<string:cohort_b_id>', methods=['GET'])
@blueprint.response(200, result_schema(DESeqListSchema, many=False))
def get_deseq_data(cohort_a_id, cohort_b_id):
    """ """
    token = validate_token(request)

    with db.Conn() as conn:
        output = get_deseq_data_for_cohorts(conn, cohort_a_id, cohort_b_id)
        records = [dict(row) for row in output]

        return db.jsonify({"result": {"records": records}})
