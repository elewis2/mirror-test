"""
Provides the expression endpoints.
"""
import uuid
from http import HTTPStatus

import pandas as pd
from flask import request
from flask_smorest import Blueprint, abort
from marshmallow import Schema, fields, validate
from sqlalchemy import text
from vardb_expression_api import db
from vardb_expression_api.auth import validate_token
from vardb_schema.tables.gene_expression import (
    RSEMGenes,
    GTExRSEM,
    GSCRNACoverageAnalysis,
    TCGAExpression,
)
from vardb_schema.tables.gene_models import GeneModel
from vardb_schema.tables.metadata import BasicAnalysis, Library
from vardb_schema.tools.load_tools import full_name


EXPRESSION_PIPELINES = ['gtex_rsem', 'MapsliceRSEM', 'rsem_genes', 'rna.genome_coverage']

PIPELINE_EXPVALS = {
    'gtex_rsem': ['tpm'],
    'rsem_genes': ['tpm', 'fpkm'],
    'rna.genome_coverage': ['tpm', 'rpkm'],
    'MapsliceRSEM': ['tpm', 'rpkm'],
}

PIPELINE_TABLENAMES = {
    'rna.genome_coverage': 'gscrna_coverage_analysis',
    'MapsliceRSEM': 'tcga_expression',
    'rsem_genes': 'rsem_genes',
    'gtex_rsem': 'gtex_rsem',
}


class AnalysisDataSchema(Schema):
    gene_id = fields.String()
    gene_version = fields.Int()
    hgnc_symbol = fields.String()
    assembly_id = fields.String()
    expression_value = fields.Float()


class ProjectListSchema(Schema):
    project_name = fields.String()
    project_id = fields.String()


class ProjectSchema(Schema):
    project_name = fields.String()
    project_id = fields.String()
    participant_project_identifier = fields.String()
    sex = fields.String()
    sample_name = fields.String()
    library_name = fields.String()
    analysis_date = fields.String()
    analysis_id = fields.String()
    anatomic_site = fields.String()
    sequencing_protocol = fields.String()
    library_construction_protocol = fields.String()
    library_strategy = fields.String()
    tumour_content = fields.Float()
    sequenced_tumour_content = fields.Float()
    is_cancer = fields.Bool()
    gene_model = fields.String()
    assembly = fields.String()
    strandedness = fields.Bool()
    aligner = fields.String()
    bioapps_analysis_id = fields.Int()
    bioapps_analysis_object_type = fields.String()
    pipeline = fields.String()
    biopsy_type = fields.String()
    biopsy_notes = fields.String()
    ped_pog_id = fields.String()
    cancer_diagnosis = fields.String()
    disease_comparator_for_analysis = fields.String()
    disease_comparator_1 = fields.String()
    disease_comparator_2 = fields.String()
    disease_comparator_3 = fields.String()
    oncotree_tumour_type = fields.String()
    normal_comparator_biopsy_site = fields.String()
    normal_comparator_primary_site = fields.String()
    gtex_comparator_biopsy_site = fields.String()
    gtex_comparator_primary_site = fields.String()
    tumour_type_match_for_knowledgebase = fields.String()
    tumour_type_for_report = fields.String()
    three_letter_code = fields.String()


def result_schema(schema, many=True):
    if many:
        return Schema.from_dict(
            {"result": fields.List(fields.Nested(schema))}, name=f'{schema.__name__}ResultList'
        )
    return Schema.from_dict({"result": fields.Nested(schema)}, name=f'{schema.__name__}Result')


blueprint = Blueprint('expression-data', __name__, url_prefix='/expression-data')


def get_permitted_projects(conn, token):
    """
    Gets the user's roles from the token and compares them with the {keycloak_role: project_id}
    mapping in the db.

    Returns a list of project_ids for projects the user may access data from.
    """
    user_roles = token['realm_access']['roles']
    all_roles = conn.execute(
        f"""
    SELECT
        keycloak_role,
        array_agg(project_id) AS project_ids
    FROM
        metadata.keycloak_role
    GROUP BY
        keycloak_role;

    """
    ).fetchall()
    roles_dict = {
        item['keycloak_role']: item['project_ids']
        for item in all_roles
        if item['keycloak_role'] in user_roles
    }
    permitted_projects = []
    _ = [permitted_projects.extend(item) for item in roles_dict.values()]
    return permitted_projects


@blueprint.route('/analysis/<string:analysis_id>/expval/<string:expression_value>', methods=['GET'])
@blueprint.response(result_schema(AnalysisDataSchema))
def get_data_from_one_analysis(analysis_id, expression_value):
    """
    Get all expression values (ie all rpkms, or all tpms) in a single analysis.

    Returns:
        The gene_id and expression value for all genes in a single analysis.
    """
    token = validate_token(request)

    with db.Conn() as conn:

        permitted_projects = get_permitted_projects(conn, token)

        analysis = conn.execute(
            text(
                """
        SELECT
            DISTINCT pipeline,
            project_id
        FROM
            metadata.basic_analysis
        WHERE
            id = :analysis_id
            AND project_id IN :permitted_projects;

        """
            ),
            analysis_id=analysis_id,
            permitted_projects=tuple(permitted_projects),
        ).fetchall()

        if len(analysis) != 1:
            abort(
                404,
                description='analysis_id not found with a permitted project id, or more than one record found',
            )

        pipeline = analysis[0]['pipeline']

        if pipeline not in PIPELINE_EXPVALS.keys():
            abort(404, description=f'unknown pipeline. may not be expression: {pipeline}')

        possible_expvals = PIPELINE_EXPVALS[pipeline]
        if expression_value not in possible_expvals:
            abort(
                404,
                description=f"""expression value type not available for pipeline {pipeline}.
        use one of {','.join(possible_expvals)}""",
            )

        tablename = PIPELINE_TABLENAMES[pipeline]

        results = conn.execute(
            text(
                f"""
        SELECT
            external_gene_id AS gene_id,
            external_gene_id_version AS gene_version,
            hgnc_symbol,
            gigm.assembly_id,
            { expression_value }
        FROM
            metadata.basic_analysis mba
            JOIN data.{ tablename } dt ON (dt.analysis_id = mba.id)
            JOIN gene_info.gene_model gigm ON (
                dt.gene_id = gigm.id
                AND mba.external_source_id = gigm.external_source_id
            )
        WHERE
            mba.id = :analysis_id;
        """
            ),
            analysis_id=analysis_id,
        ).fetchall()

        return db.jsonify_result(results)


@blueprint.route('/projects', methods=['GET'])
@blueprint.response(result_schema(ProjectListSchema))
def get_project_list():
    """
    Get a list of names and ids of all projects that have expression data."""
    token = validate_token(request)
    with db.Conn() as conn:
        project_list = conn.execute(
            text(
                f"""
        SELECT
            DISTINCT project_id,
            name AS project_name
        FROM
            metadata.basic_analysis
            JOIN metadata.project ON (project_id = project.id)
        WHERE
            pipeline IN :pipelines;
        """
            ),
            pipelines=tuple(EXPRESSION_PIPELINES),
        ).fetchall()

        return db.jsonify_result(project_list)


@blueprint.route('/projects/<string:project_id>', methods=['GET'])
def get_project_expression_metadata(project_id):
    """
    Get a list of all libraries with expression analyses for one project.

    """
    token = validate_token(request)

    with db.Conn() as conn:

        permitted_projects = get_permitted_projects(conn, token)

        if project_id not in permitted_projects:
            abort(403, description='you do not have permission to access data from this project.')

        project_metadata = conn.execute(
            text(
                """
        SELECT
            DISTINCT proj.name AS project_name,
            mba.project_id,
            mp.participant_project_identifier,
            mp.gender,
            mb.sample_name,
            ml.library_name,
            mba.analysis_date,
            mba.id AS analysis_id,
            anatomic_site,
            sequencing_protocol,
            library_construction_protocol,
            library_strategy,
            tumour_content,
            seq_tumour_content AS sequenced_tumour_content,
            mb.cancer AS is_cancer,
            mba.external_source_id AS gene_model,
            mba.assembly_id AS assembly,
            mba.auxiliary_analysis AS strandedness,
            aligner,
            mba.analysis_object_id AS bioapps_analysis_id,
            mba.analysis_object_type AS bioapps_analysis_object_type,
            pipeline,
            biopsy_type,
            biopsy_notes,
            ped_pog_id,
            cancer_diagnosis,
            disease_comparator_for_analysis,
            disease_comparator_1,
            disease_comparator_2,
            disease_comparator_3,
            oncotree_tumour_type,
            cc.normal_comparatory_biopsy_site AS normal_comparator_biopsy_site,
            cc.normal_comparatory_primary_site AS normal_comparator_primary_site,
            gtex_comparator_biopsy_site,
            gtex_comparator_primary_site,
            tumour_type_match_for_knowledgebase,
            tumour_type_for_report,
            three_letter_code
        FROM
            metadata.basic_analysis mba
            JOIN metadata.library ml ON (mba.library_id = ml.id)
            JOIN metadata.biopsy mb ON (ml.biopsy_id = mb.id)
            JOIN metadata.patient mp ON (mb.patient_id = mp.id)
            JOIN metadata.project proj ON (mba.project_id = proj.id)
            LEFT JOIN clinical.comparator cc ON (ml.biopsy_id = cc.biopsy_id)
        WHERE
            mba.project_id = :project_id
            AND mba.pipeline IN :pipelines;

        """
            ),
            project_id=project_id,
            pipelines=tuple(EXPRESSION_PIPELINES),
        ).fetchall()

        if not project_metadata:
            abort(404, description='no data found for this project id')

        return db.jsonify_result(project_metadata)
