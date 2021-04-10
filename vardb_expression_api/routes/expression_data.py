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


class ExpressionValueSchema(Schema):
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
    user_roles = token['realm_access']['roles']
    all_roles = conn.execute(
        f"""
        select keycloak_role, array_agg(project_id) as project_ids
        from metadata.keycloak_role
        group by keycloak_role;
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
def get_data_from_one_analysis(analysis_id, expression_value):  # analysis_id, expression_value):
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
            select distinct pipeline, project_id from metadata.basic_analysis
            where id = :analysis_id and project_id in :permitted_projects;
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

        expval_type_dict = {
            'gtex_rsem': ['tpm'],
            'rsem_genes': ['tpm', 'fpkm'],
            'rna.genome_coverage': ['tpm', 'rpkm'],
            'MapsliceRSEM': ['tpm', 'rpkm'],
        }

        pipeline = analysis[0]['pipeline']

        if pipeline not in expval_type_dict.keys():
            abort(404, description=f'unknown pipeline. may not be expression: {pipeline}')

        if expression_value not in expval_type_dict[pipeline]:
            abort(
                404,
                description=f"""expression value type not available for pipeline: {pipeline}, {expression_value}.
        try {','.join(expval_type_dict[pipeline])}""",
            )

        if pipeline == 'rna.genome_coverage':
            tablename = 'gscrna_coverage_analysis'
        elif pipeline == 'MapsliceRSEM':
            tablename = 'tcga_expression'
        else:
            tablename = pipeline

        results = conn.execute(
            text(
                f"""
            select
            external_gene_id as gene_id,
            external_gene_id_version as gene_version,
            hgnc_symbol,
            gigm.assembly_id,
            {expression_value}
            from metadata.basic_analysis mba
            join data.{tablename} dt on (dt.analysis_id = mba.id)
            join gene_info.gene_model gigm on (
                dt.gene_id = gigm.id and mba.external_source_id = gigm.external_source_id
                )
            where mba.id = :analysis_id;
        """
            ),
            analysis_id=analysis_id,
        ).fetchall()

        return db.jsonify_result(results)


@blueprint.route('/projects', methods=['GET'])
def get_project_list():
    token = validate_token(request)
    with db.Conn() as conn:
        project_list = conn.execute(
            text(
                f"""
            select distinct project_id, name as project_name
            from metadata.basic_analysis
            join metadata.project on (project_id = project.id)
            where pipeline in :pipelines;
        """
            ),
            pipelines=tuple(EXPRESSION_PIPELINES),
        ).fetchall()

        return db.jsonify_result(project_list)


@blueprint.route('/metadata/<string:project_id>/', methods=['GET'])
def get_project_expression_metadata(project_id):  # analysis_id, expression_value):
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
            select distinct

            proj.name as project_name,
            mba.project_id,
            mp.participant_project_identifier,
            mp.gender,
            mb.sample_name,
            ml.library_name,
            mba.id as analysis_id,
            anatomic_site,
            sequencing_protocol,
            library_construction_protocol,
            library_strategy,
            tumour_content,
            seq_tumour_content as sequenced_tumour_content,
            mb.cancer as is_cancer,
            mba.external_source_id as gene_model,
            mba.assembly_id as assembly,
            mba.auxiliary_analysis as strandedness,
            aligner,
            mba.analysis_object_id as bioapps_analysis_id,
            mba.analysis_object_type as bioapps_analysis_object_type,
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
            cc.normal_comparatory_biopsy_site as normal_comparator_biopsy_site,
            cc.normal_comparatory_primary_site as normal_comparator_primary_site,
            gtex_comparator_biopsy_site,
            gtex_comparator_primary_site,
            tumour_type_match_for_knowledgebase,
            tumour_type_for_report,
            three_letter_code
        from metadata.basic_analysis mba
        join metadata.library ml on (mba.library_id = ml.id)
        join metadata.biopsy mb on (ml.biopsy_id = mb.id)
        join metadata.patient mp on (mb.patient_id = mp.id)
        join metadata.project proj on (mba.project_id = proj.id)
        left join clinical.comparator cc on (ml.biopsy_id = cc.biopsy_id)

            where mba.project_id = :project_id
            and mba.pipeline in :pipelines;
        """
            ),
            project_id=project_id,
            pipelines=tuple(EXPRESSION_PIPELINES),
        ).fetchall()

        if not project_metadata:
            abort(404, description='no data found for this project id')

        return db.jsonify_result(project_metadata)
