"""
SQL used to get a map between matrix gene ids and input gene ids.
SQL is separated out so that it's easily testable.
 """


"""
Creates a table containing all possible gene_ids that could
correspond to the gene_ids in the matrix.
 """
CREATE_GENE_MAP = """
    CREATE temp TABLE {tablename} AS
        WITH all_possible_matrix_gene_mappings as (
            WITH list_source as (
                SELECT
                    gene_id,
                    to_gene_id,
                    self.external_gene_id AS self_external_gene_id,
                    xreffed_gene.external_gene_id AS xref_external_gene_id
                FROM
                    {matrix_genes} emg
                    LEFT JOIN {gene_model} self ON (self.id = emg.gene_id)
                    LEFT JOIN {gene_xref} xref ON (xref.from_gene_id = gene_id)
                    LEFT JOIN {gene_model} xreffed_gene ON (xreffed_gene.id = to_gene_id)
                WHERE
                    matrix_id = :matrix_id
            )

            /* matrix gene id can be mapped to itself */
            SELECT
                gene_id AS matrix_gene_id,
                gene_id AS input_id
            FROM
                list_source
            WHERE
                gene_id is not null

            UNION

            /* matrix gene id can be mapped to its own external_gene_id */
            SELECT
                gene_id as matrix_gene_id,
                self_external_gene_id as input_id
            FROM
                list_source
            WHERE gene_id is not null and self_external_gene_id is not null

            UNION

            /* matrix gene id can be mapped to any xreffed gene's gene_id */
            SELECT
                gene_id as matrix_gene_id,
                to_gene_id as input_id
            FROM
                list_source
            WHERE gene_id is not null and to_gene_id is not null

            UNION

            /* matrix gene id can be mapped to any xreffed gene's external_gene_id*/
            SELECT
                gene_id as matrix_gene_id,
                xref_external_gene_id as input_id
            FROM
                list_source
            WHERE gene_id is not null and xref_external_gene_id is not null

            UNION

            /* matrix gene id can be mapped to any gene_id where the genes have the same external_gene_id*/
            SELECT
                gene_id as matrix_gene_id,
                gigm.id as input_id
            FROM
                list_source
                LEFT JOIN {gene_model} gigm
                ON (list_source.self_external_gene_id=gigm.external_gene_id)
            WHERE gene_id is not null and gigm.id is not null and list_source.gene_id != gigm.id
        )
    SELECT DISTINCT
        raw_input_table.gene_id AS input_gene_id,
        apmgm.matrix_gene_id AS mapped_gene_id,
        apmgm.matrix_gene_id || ',' || apmgm.input_id AS unique_mapped_gene_id_pair,
        raw_input_table.expression_value
    FROM
        {raw_input_table} raw_input_table
        JOIN all_possible_matrix_gene_mappings apmgm ON (
            raw_input_table.gene_id = apmgm.input_id
        );

    INSERT INTO
        {tablename}
    SELECT
        raw_input_table.gene_id AS input_gene_id,
        'no mapped gene id found' AS mapped_gene_id
    FROM
        {raw_input_table} raw_input_table
    WHERE
        raw_input_table.gene_id NOT IN (
            SELECT
                input_gene_id
            FROM
                {tablename}
        );
    """


"""
Gets the contents of the temp table containing the genemapped input values.
 """
GET_GENEMAPPED_INPUT = """
    SELECT DISTINCT
        input_gene_id,
        mapped_gene_id,
        unique_mapped_gene_id_pair,
        expression_value
    FROM
        {genemapped_input};
        """


