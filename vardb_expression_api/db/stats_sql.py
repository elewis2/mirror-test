"""
SQL used in the calculate_percentile and calculate_kiqr functions in stats.py.
SQL is separated out so that it's easily testable.

 """

CALCULATE_ZSCORES = """
    SELECT
        {input_expvals}.unique_mapped_gene_id_pair,
        CASE WHEN genefuncs.expression_value_stddev != 0 THEN (
            (
                {input_expvals}.expression_value :: float - genefuncs.expression_value_avg
            ) / genefuncs.expression_value_stddev
        ) ELSE NULL END AS zscore
    FROM
        {input_expvals},
        (SELECT
            gene_id,
            expression_value_avg_new_colname,
            expression_value_stddev
        FROM
            {matrix_genefuncs}
        WHERE
            matrix_id = :matrix_id
        ) as genefuncs
    WHERE
        {input_expvals}.mapped_gene_id = genefuncs.gene_id;

    """

CALCULATE_NORMALIZED_ZSCORES = """
    SELECT
        logged_input_expvals.unique_mapped_gene_id_pair,
        CASE WHEN genefuncs.expression_value_stddev is not null
            AND genefuncs.expression_value_stddev::float != 0.0
            AND logged_input_expvals.expression_value is not null THEN
            (
            (
                logged_input_expvals.expression_value :: float - genefuncs.expression_value_avg
            ) / genefuncs.expression_value_stddev::float
        ) ELSE NULL END AS zscore
    FROM
        (
            select mapped_gene_id,
            unique_mapped_gene_id_pair,
            {processed_expression_value} as expression_value
            from
            {input_expvals}
        ) as logged_input_expvals
        join
        (
            SELECT distinct
                gene_id,
                avgs.stat_value as expression_value_avg,
                stddevs.stat_value as expression_value_stddev
            FROM
                {matrix_genestats} avgs
                join {matrix_genestats} stddevs using (matrix_id, gene_id)
            WHERE
                matrix_id = :matrix_id
                and avgs.stat_type = :avg
                and stddevs.stat_type = :stdev
        ) as genefuncs on genefuncs.gene_id = logged_input_expvals.mapped_gene_id;

    """


CALCULATE_KIQRS = """
    SELECT
        {input_expvals}.unique_mapped_gene_id_pair,
        CASE WHEN iqr != 0 THEN (
            (
                {input_expvals}.expression_value :: float - quartiles.median
            ) / quartiles.iqr
        ) ELSE NULL END AS kiqr
    FROM
        {input_expvals},
        (SELECT
            gene_id,
            expression_value_q2 AS median,
            expression_value_q3 - expression_value_q1 AS iqr
        FROM
            {matrix_quartiles}
        WHERE
            matrix_id = :matrix_id
        ) as quartiles
    WHERE
        {input_expvals}.mapped_gene_id = quartiles.gene_id;

    """


CALCULATE_PERCENTILES = """
    SELECT
        unique_mapped_gene_id_pair,
        (
            (num_lower :: float * 2 + num_equal :: float) / (num_records :: float * 2)
        ) * 100 AS percentile
    FROM
        (
        SELECT
            unique_mapped_gene_id_pair,
            count(unique_mapped_gene_id_pair) AS num_records,
            sum(matrix_val_is_equal :: int) AS num_equal,
            sum(matrix_val_is_lower :: int) AS num_lower
        FROM
            (
            SELECT
                {input_expvals}.unique_mapped_gene_id_pair,
                {input_expvals}.expression_value :: float = round({matrix_expvals}.expression_value::numeric,6) AS matrix_val_is_equal,
                {input_expvals}.expression_value :: float > round({matrix_expvals}.expression_value::numeric,6) AS matrix_val_is_lower
            FROM
                {input_expvals},
                {matrix_expvals}
            WHERE
                {input_expvals}.mapped_gene_id = {matrix_expvals}.gene_id
                AND {matrix_expvals}.matrix_id = :matrix_id
            ) AS comparisons
        GROUP BY
            unique_mapped_gene_id_pair
        ) AS comparison_counts;
        """

CALCULATE_PERCENT_ZEROES_FOR_ALL_GENES = """
    WITH counts AS (
        SELECT
            gene_id,
            round(expression_value :: numeric, 6)::float = 0::float AS is_zero,
            count(*)
        FROM {matrix_expvals}
        WHERE matrix_id = :matrix_id
        GROUP BY 1, 2
    ),
    totals AS (
        SELECT gene_id, sum(count) FROM counts
        GROUP BY 1
    ),
    zero_counts AS (
        SELECT * FROM counts WHERE is_zero
    )
    SELECT
        gene_id AS mapped_gene_id,
        is_zero,
        count,
        sum,
        CASE
            WHEN count IS NULL THEN 0
            ELSE count
        END AS zero_count,
        CASE
            WHEN count IS NULL THEN 0
            ELSE (count :: float / sum :: float) * 100.0
        END AS percent_zeroes
    FROM
        totals
        LEFT JOIN zero_counts USING (gene_id)
    ;
    """

CALCULATE_ZSCORE_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE = """
    SELECT
        label,
        CASE
            WHEN expression_value_stddev = 0 THEN NULL
            ELSE (input_expression_value - expression_value_avg) /expression_value_stddev
        END AS zscore
    FROM
        {matrix_genefuncs}
    CROSS JOIN {input_expvals}
    WHERE
        matrix_id = :matrix_id
        AND gene_id = :gene_id;
"""


CALCULATE_ZSCORE_FOR_SINGLE_GENE = """
        SELECT
            CASE
                WHEN expression_value_stddev = 0 THEN NULL
                ELSE (:input_expression_value - expression_value_avg) /expression_value_stddev
            END AS zscore
        FROM
            {matrix_genefuncs}
        WHERE
            matrix_id = :matrix_id
            AND gene_id = :gene_id;
"""

CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE = """
    SELECT
        label,
        CASE
            WHEN round(stdevs_stat_value::numeric, 4) = 0 THEN NULL
            ELSE (input_expression_value - avgs_stat_value )/stdevs_stat_value
        END AS zscore
    FROM
        (
        SELECT
            stdevs.stat_value as stdevs_stat_value,
            avgs.stat_value as avgs_stat_value
        FROM
            {matrix_genestats} stdevs
            join {matrix_genestats} avgs using (matrix_id, gene_id)
        WHERE
            stdevs.stat_type = :stdev_stat_type
            and avgs.stat_type = :avg_stat_type
            and matrix_id = :matrix_id
            AND gene_id = :gene_id
        ) t
    CROSS JOIN {input_expvals};
"""


CALCULATE_ZSCORE_WITH_VALS_FROM_GENESTATS_FOR_SINGLE_GENE = """
    SELECT
        CASE
            WHEN round(stdevs.stat_value::numeric, 4) = 0 THEN NULL
            ELSE (:input_expression_value - avgs.stat_value )/stdevs.stat_value
        END AS zscore
    FROM
        {matrix_genestats} stdevs
        join {matrix_genestats} avgs using (matrix_id, gene_id)
    WHERE
        stdevs.stat_type = :stdev_stat_type
        and avgs.stat_type = :avg_stat_type
        and matrix_id = :matrix_id
        AND gene_id = :gene_id;
"""


CALCULATE_KIQR_FOR_MULTIPLE_VALUES_FOR_SINGLE_GENE = """
    SELECT
        label,
            CASE
                WHEN expression_value_q3 = expression_value_q1 THEN NULL
                ELSE (input_expression_value - expression_value_q2) /(expression_value_q3 - expression_value_q1)
            END AS kiqr
        FROM
            {matrix_quartiles}
        CROSS JOIN {input_expvals}
        WHERE
            matrix_id = :matrix_id
            AND gene_id = :gene_id;
    """

CALCULATE_KIQR_FOR_SINGLE_GENE = """
        SELECT
            CASE
                WHEN expression_value_q3 = expression_value_q1 THEN NULL
                ELSE (:input_expression_value - expression_value_q2) /(expression_value_q3 - expression_value_q1)
            END AS kiqr
        FROM
            {matrix_quartiles}
        WHERE
            matrix_id = :matrix_id
            AND gene_id = :gene_id;
    """

CALCULATE_PERCENTILE_FOR_SINGLE_GENE = """
            SELECT
            CASE
                WHEN round(expression_value::numeric, 6) = :input_expression_value THEN 'equal'
                WHEN round(expression_value::numeric, 6) > :input_expression_value THEN 'greater'
                WHEN round(expression_value::numeric, 6) < :input_expression_value THEN 'lower'
                ELSE NULL
                END AS expression_value_comparison
            FROM
                {matrix_expvals}
            WHERE
                matrix_id = :matrix_id
                AND gene_id = :gene_id;
    """

CALCULATE_PERCENTILE_FOR_SINGLE_GENE_FOR_MULTIPLE_INPUTS = """
    SELECT
    label,
    expression_value_comparison,
    count(*)
    FROM
    (
        SELECT
        label,
        CASE
            WHEN round(expression_value::numeric, 6) = input_expression_value THEN 'equal'
            WHEN round(expression_value::numeric, 6) > input_expression_value THEN 'greater'
            WHEN round(expression_value::numeric, 6) < input_expression_value THEN 'lower'
            ELSE NULL
            END AS expression_value_comparison
        FROM
            {matrix_expvals}
        CROSS JOIN {input_expvals}
        WHERE
            matrix_id = :matrix_id
            AND gene_id = :gene_id
    ) t
    GROUP BY 1, 2;
"""


CALCULATE_PERCENT_ZEROES_FOR_SINGLE_GENE = """
    WITH counts AS (
        SELECT
            gene_id,
            round(expression_value :: numeric, 6)::float = 0::float AS is_zero,
            count(*)
        FROM
            {matrix_expvals}
        WHERE
            matrix_id = :matrix_id
            AND gene_id = :gene_id
        GROUP BY
            1,
            2
    ),
    totals AS (
        SELECT
            gene_id,
            sum(count)
        FROM
            counts
        GROUP BY
            1
    ),
    zero_counts AS (
        SELECT
            *
        FROM
            counts
        WHERE
            is_zero
    )
    SELECT
        gene_id,
        is_zero,
        count,
        sum,
        CASE
            WHEN count IS NULL THEN 0
            ELSE count
        END AS zero_count,
        CASE
            WHEN count IS NULL THEN 0
            ELSE (count :: float / sum :: float) * 100.0
        END AS percent_zeroes
    FROM
        totals
        LEFT JOIN zero_counts USING (gene_id)
    WHERE
        gene_id = :gene_id;
    """


CALCULATE_SPEARMAN_CORRELATION = """
    SELECT analysis_id, corr(matrix_rank, input_rank)  as sc
    FROM (
        SELECT
            (rank() over (
                partition by analysis_id
                order by matrix_expvals.expression_value
                )
            + count() over (
                partition by analysis_id
                order by matrix_expvals.expression_value
                ))::float/2.0
            as matrix_rank,
            input_rank,
            mapped_gene_id,
            analysis_id
        FROM (
            SELECT
                (rank() over (order by expression_value)
                    + count() over (order by expression_value)
                )::float/2.0 as input_rank,
                mapped_gene_id
            FROM (
                SELECT *
                FROM {input_expvals}
                WHERE unique_mapped_gene_id_pair is not null
            ) mapped_input
        ) input_ranks
        JOIN {matrix_expvals} matrix_expvals
        ON gene_id = mapped_gene_id
        WHERE matrix_id = :matrix_id
    ) input
    GROUP BY analysis_id;


"""
