"""
Provides the expression endpoints.
"""

from http import HTTPStatus

from flask import request
from flask_smorest import Blueprint, abort
from marshmallow import Schema, fields
from sqlalchemy import text
from vardb_expression_api import db
from vardb_expression_api.auth import validate_token
from vardb_expression_api.db.expression import (
    get_permitted_projects,
    get_usage_notices,
    get_all_projects,
    get_project_ids_for_alternate_project_references,
)

EXPRESSION_PIPELINES = [
    'UCSC TOIL RNA-seq recompute (log2(TPM+0.001))',
    'gtex_rsem',
    'MapsliceRSEM',
    'rsem_genes',
    'rna.genome_coverage',
]

PIPELINE_EXPVALS = {
    'gtex_rsem': ['tpm'],
    'rsem_genes': ['tpm', 'fpkm'],
    'rna.genome_coverage': ['tpm', 'rpkm'],
    'MapsliceRSEM': ['tpm', 'rpkm'],
    'UCSC TOIL RNA-seq recompute (log2(TPM+0.001))': ['tpm'],
}

PIPELINE_TABLENAMES = {
    'rna.genome_coverage': 'gscrna_coverage_analysis',
    'MapsliceRSEM': 'tcga_expression',
    'rsem_genes': 'rsem_genes',
    'gtex_rsem': 'gtex_rsem',
    'UCSC TOIL RNA-seq recompute (log2(TPM+0.001))': 'external_rsem',
}


class AnalysisDataSchema(Schema):
    gene_id = fields.String()
    gene_version = fields.Int()
    hgnc_symbol = fields.String()
    assembly_id = fields.String()
    expression_value = fields.Float()
    expression_unit = fields.String()
    usage_notices = fields.String()


class ProjectListSchema(Schema):
    project_name = fields.String()
    project_id = fields.String()
    usage_notices = fields.String()
    alternate_project_references = fields.String()


class ProjectSchema(Schema):
    project_name = fields.String()
    project_id = fields.String()
    usage_notices = fields.String()
    participant_project_identifier = fields.String()
    sex = fields.String()
    sample_name = fields.String()
    library_name = fields.String()
    analysis_date = fields.String()
    analysis_id = fields.String()
    output_data_path = fields.String()
    anatomic_site = fields.String()
    pathology_alias = fields.String()
    cancer_subtype = fields.String()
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
    is_tumour_char = fields.Bool()
    bioapps_production_status = fields.String()


def result_schema(schema, many=True):
    if many:
        return Schema.from_dict(
            {"result": fields.List(fields.Nested(schema))}, name=f'{schema.__name__}ResultList'
        )
    return Schema.from_dict({"result": fields.Nested(schema)}, name=f'{schema.__name__}Result')


blueprint = Blueprint('expression-data', __name__, url_prefix='/expression-data')


@blueprint.route('/analysis/<string:analysis_id>/expval/<string:expression_value>', methods=['GET'])
@blueprint.response(200, result_schema(AnalysisDataSchema))
def get_data_from_one_analysis(analysis_id, expression_value):
    """
    Get all expression values (ie all rpkms, or all tpms) in a single analysis.

    Returns:
        The gene_id and expression value for all genes in a single analysis.
    """
    token = validate_token(request)

    conn = db.get_conn()

    permitted_projects = get_permitted_projects(conn, token)

    import pdb; pdb.set_trace()
    with conn.begin():
        analysis = conn.execute(
            text(
                """
    SELECT
        DISTINCT pipeline,
        mba.project_id
    FROM
        metadata.basic_analysis mba

    WHERE
        mba.id = :analysis_id
        AND mba.project_id IN :permitted_projects;

    """
            ),
            {'analysis_id': analysis_id, 'permitted_projects': tuple(permitted_projects)},
        ).fetchall()
    import pdb; pdb.set_trace()

    if len(analysis) != 1:
        abort(
            HTTPStatus.NOT_FOUND,
            exc='analysis_id not found with a permitted project id, or more than one record found',
        )

    pipeline = analysis[0][0]

    if pipeline not in PIPELINE_EXPVALS.keys():
        abort(HTTPStatus.NOT_FOUND, exc=f'unknown pipeline. may not be expression: {pipeline}')

    possible_expvals = PIPELINE_EXPVALS[pipeline]
    if expression_value not in possible_expvals:
        abort(
            HTTPStatus.NOT_FOUND,
            exc=f"""expression value type not available for pipeline {pipeline}.
    use one of {','.join(possible_expvals)}""",
        )

    tablename = PIPELINE_TABLENAMES[pipeline]

    if tablename == 'external_rsem':
        with conn.begin():
            results = conn.execute(
                text(
                    f"""
        SELECT DISTINCT
            external_gene_id AS gene_id,
            external_gene_id_version AS gene_version,
            case when hgn.symbol is null then 'none'
            else hgn.symbol end AS hgnc_symbol,
            gigm.assembly_id,
            expression_value,
            expression_unit,
            usage_notice
        FROM
            metadata.basic_analysis mba
            JOIN data.{ tablename } dt ON (dt.analysis_id = mba.id)
            JOIN gene_info.gene_model gigm ON (
                dt.gene_id = gigm.id
                AND mba.external_source_id = gigm.external_source_id
            )
            LEFT JOIN gene_info.hgnc_gene_names hgn ON (
                gigm.external_gene_id = hgn.ensembl_gene_id
            )
            JOIN metadata.keycloak_role using (project_id)
        WHERE
            mba.id = :analysis_id
            and expression_unit ilike '%%{expression_value}%%';

        """
                ),
                {'analysis_id': analysis_id},
            ).fetchall()
    else:
        with conn.begin():
            results = conn.execute(
                text(
                    f"""
        SELECT DISTINCT
            external_gene_id AS gene_id,
            external_gene_id_version AS gene_version,
            case when hgn.symbol is null then 'none'
            else hgn.symbol end AS hgnc_symbol,
            gigm.assembly_id,
            { expression_value },
            '{ expression_value }',
            usage_notice
        FROM
            metadata.basic_analysis mba
            JOIN data.{ tablename } dt ON (dt.analysis_id = mba.id)
            JOIN gene_info.gene_model gigm ON (
                dt.gene_id = gigm.id
                AND mba.external_source_id = gigm.external_source_id
            )
            LEFT JOIN gene_info.hgnc_gene_names hgn ON (
                gigm.external_gene_id = hgn.ensembl_gene_id
            )
            JOIN metadata.keycloak_role using (project_id)
        WHERE
            mba.id = :analysis_id;

        """
                ),
                {'analysis_id': analysis_id},
            ).fetchall()

    return db.jsonify_result(results)


@blueprint.route('/projects', methods=['GET'])
@blueprint.response(200, result_schema(ProjectListSchema))
def get_project_list():
    """
    Get a list of names and ids of all projects that have expression data."""
    conn = db.get_conn()
    with conn.begin():
        project_list = conn.execute(
            text(
                """
    SELECT DISTINCT
        project_id,
        project_name,
        usage_notice
        string_agg(altname, ',') as alternate_project_reference
    FROM (
        SELECT DISTINCT project_id,
            name AS project_name,
            usage_notice,
            altname
        FROM
            metadata.basic_analysis
            JOIN metadata.project ON (project_id = project.id)
            JOIN metadata.keycloak_role using (project_id)
            LEFT JOIN metadata.alternate_project_name using (project_id)
        WHERE
            pipeline IN :pipelines
        ) t
    GROUP BY 1, 2, 3;
    """
            ),
            {'pipelines': tuple(EXPRESSION_PIPELINES)},
        ).fetchall()

    return db.jsonify_result(project_list)


@blueprint.route('/projects/<string:project_id>', methods=['GET'])
@blueprint.response(200, result_schema(ProjectSchema))
def get_project_expression_metadata(project_id):
    """
    Get a list of all libraries with expression analyses for one project.

    """
    token = validate_token(request)

    conn = db.get_conn()

    permitted_projects = get_permitted_projects(conn, token)
    all_projects = get_all_projects(conn)
    alternate_project_references = get_project_ids_for_alternate_project_references(conn, token)

    actual_project_id = project_id

    # check project_id is in the db - either main project id or alternate reference
    if project_id not in all_projects:
        if alternate_project_references.get(project_id, None) is not None:
            actual_project_id = alternate_project_references[project_id]
        else:
            abort(
                HTTPStatus.NOT_FOUND,
                exc='This project does not exist.',
            )
    if actual_project_id not in permitted_projects:
        abort(
            HTTPStatus.FORBIDDEN,
            exc='You do not have permission to access data from this project.',
        )
    with conn.begin():
        if False:
            actual_project_id = project_id
            # check whether the input id is an alternate id
            check_for_alternate_project = conn.execute(
                text(
                    f"""
                SELECT DISTINCT
                project_id,
                altname
                from metadata.alternate_project_name
                where altname = :input_project_id;
                """
                ),
                {'input_project_id': project_id},
            ).fetchall()

            # make sure the alternate id is not also a regular id
            check_for_main_project = conn.execute(
                text(
                    f"""
                SELECT
                id as project_id
                from metadata.project
                where id = :input_project_id;
                """
                ),
                {'input_project_id': project_id},
            ).fetchall()

            if len(check_for_alternate_project) > 1:
                raise Exception(
                    "data exception: multiple alternate project names pointing to different project ids"
                )
            if len(check_for_alternate_project) == 1:
                if len(check_for_main_project) > 1:
                    raise Exception(
                        "data exception: alternate project name and main project id are the same"
                    )
                else:
                    actual_project_id = check_for_alternate_project[0][0]

        project_metadata = conn.execute(
            text(
                """
    SELECT
        DISTINCT
        proj.name AS project_name,
        mba.project_id,
        mkr.usage_notice,
        mp.participant_project_identifier,
        mp.gender,
        mb.sample_name,
        ml.library_name,
        mba.analysis_date,
        mba.id AS analysis_id,
        mba.output_data_path,
        anatomic_site,
        pathology_alias,
        cancer_subtype,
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
        three_letter_code,
        case
        	when tumour_char_bam_data_path is not null then true
            else false
        end as is_tumour_char,
        baps.bioapps_production_status
    FROM
        metadata.basic_analysis mba
        JOIN metadata.library ml ON (mba.library_id = ml.id)
        JOIN metadata.biopsy mb ON (ml.biopsy_id = mb.id)
        JOIN metadata.patient mp ON (mb.patient_id = mp.id)
        JOIN metadata.project proj ON (mba.project_id = proj.id)
        JOIN metadata.keycloak_role mkr ON (mba.project_id = mkr.project_id)
        LEFT JOIN clinical.comparator cc ON (ml.biopsy_id = cc.biopsy_id)
        JOIN metadata.basic_analysis_production_status baps ON (mba.id = baps.analysis_id)
        LEFT JOIN (
            select mba.analysis_object_id,
            sld.analysis_path as tumour_char_bam_data_path,
            sld.seq_tumour_content
            from metadata.basic_analysis mba
            join metadata.supplemental_library_data sld
            on sld.library_id = mba.library_id
            where pipeline = 'rsem_genes' and input_data_path like '%%' || analysis_path || '%%'
        ) is_tcb using (analysis_object_id)
    WHERE
        mba.project_id = :project_id
        AND mba.pipeline IN :pipelines
        order by is_tumour_char desc;
            """
            ),
            {'project_id': actual_project_id, 'pipelines': tuple(EXPRESSION_PIPELINES)},
        ).fetchall()

    if not project_metadata:
        abort(HTTPStatus.NOT_FOUND, exc='no data found for this project id')

    return db.jsonify_result(project_metadata)
