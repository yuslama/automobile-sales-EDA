-- Automobile Sales Analysis (yuslama/automobile-sales-EDA)
-- Period comparisons (complete periods excluding partial months), pure SQL Bennett
-- matched Price/Volume + Assortment decomposition, and Tableau baseline cross-check.
-- Requires sql/01_staging_and_views.sql objects to exist first.

DROP VIEW IF EXISTS vw_tableau_baseline_crosscheck;
DROP VIEW IF EXISTS vw_nov_peak_sku_bridge_sql;
DROP VIEW IF EXISTS vw_complete_period_comparisons;

-- Complete-period benchmark table (excluding Cancelled lines; separates realized Shipped revenue).
-- Includes only comparable full windows:
--   1. Jan-May YTD (2018 vs 2019 vs 2020)
--   2. Complete Jan-Nov (2018 vs 2019, excluding mid-December cutoff months 2018-12 and 2019-12)
--   3. Peak Month YoY (2018-11 vs 2019-11, excluding partial December months)
CREATE VIEW vw_complete_period_comparisons AS
WITH period_defs(period_key, period_label, start_ym, end_ym, comparison_group) AS (
    VALUES
        ('YTD_2018_01_05', '2018 Jan-May YTD (Complete 5M)', '2018-01', '2018-05', 'YTD_5M'),
        ('YTD_2019_01_05', '2019 Jan-May YTD (Complete 5M)', '2019-01', '2019-05', 'YTD_5M'),
        ('YTD_2020_01_05', '2020 Jan-May YTD (Complete 5M)', '2020-01', '2020-05', 'YTD_5M'),
        ('JAN_NOV_2018', '2018 Jan-Nov (Excl. Partial Dec 01..09)', '2018-01', '2018-11', 'COMPLETE_11M'),
        ('JAN_NOV_2019', '2019 Jan-Nov (Excl. Partial Dec 01..17)', '2019-01', '2019-11', 'COMPLETE_11M'),
        ('NOV_2018_PEAK', 'November 2018 Peak Month', '2018-11', '2018-11', 'NOV_PEAK_YOY'),
        ('NOV_2019_PEAK', 'November 2019 Peak Month', '2019-11', '2019-11', 'NOV_PEAK_YOY')
),
active_agg AS (
    SELECT
        p.period_key,
        COUNT(*) AS active_lines,
        COUNT(DISTINCT s.order_number) AS active_orders,
        COUNT(DISTINCT s.customer_name) AS active_buyers,
        COUNT(DISTINCT s.product_code) AS active_skus,
        SUM(s.quantity_ordered) AS active_units,
        SUM(s.sales_cents) AS active_revenue_cents,
        SUM(CASE WHEN s.is_shipped = 1 THEN s.sales_cents ELSE 0 END) AS shipped_revenue_cents,
        SUM(CASE WHEN s.is_shipped = 0 THEN s.sales_cents ELSE 0 END) AS non_shipped_active_cents
    FROM period_defs p
    JOIN vw_stg_order_lines s
      ON s.is_active = 1
     AND s.year_month BETWEEN p.start_ym AND p.end_ym
    GROUP BY p.period_key
),
buyer_period AS (
    SELECT
        p.period_key,
        s.customer_name,
        SUM(s.sales_cents) AS buyer_cents
    FROM period_defs p
    JOIN vw_stg_order_lines s
      ON s.is_active = 1
     AND s.year_month BETWEEN p.start_ym AND p.end_ym
    GROUP BY p.period_key, s.customer_name
),
ranked_buyers AS (
    SELECT
        period_key,
        buyer_cents,
        ROW_NUMBER() OVER (PARTITION BY period_key ORDER BY buyer_cents DESC, customer_name ASC) AS rnk
    FROM buyer_period
),
top5 AS (
    SELECT
        period_key,
        SUM(CASE WHEN rnk <= 5 THEN buyer_cents ELSE 0 END) AS top5_cents
    FROM ranked_buyers
    GROUP BY period_key
)
SELECT
    p.period_key,
    p.period_label,
    p.comparison_group,
    p.start_ym,
    p.end_ym,
    COALESCE(a.active_lines, 0) AS active_lines,
    COALESCE(a.active_orders, 0) AS active_orders,
    COALESCE(a.active_buyers, 0) AS active_buyers,
    COALESCE(a.active_skus, 0) AS active_skus,
    COALESCE(a.active_units, 0) AS active_units,
    ROUND(COALESCE(a.active_revenue_cents, 0) / 100.0, 2) AS active_revenue_usd,
    ROUND(COALESCE(a.shipped_revenue_cents, 0) / 100.0, 2) AS shipped_revenue_usd,
    ROUND(COALESCE(a.non_shipped_active_cents, 0) / 100.0, 2) AS non_shipped_active_usd,
    CASE
        WHEN COALESCE(a.active_orders, 0) > 0
            THEN ROUND((a.active_revenue_cents / 100.0) / a.active_orders, 2)
        ELSE NULL
    END AS sales_per_order_usd,
    CASE
        WHEN COALESCE(a.active_revenue_cents, 0) > 0
            THEN ROUND(COALESCE(t.top5_cents, 0) * 100.0 / a.active_revenue_cents, 2)
        ELSE NULL
    END AS top5_buyer_share_pct
FROM period_defs p
LEFT JOIN active_agg a ON a.period_key = p.period_key
LEFT JOIN top5 t ON t.period_key = p.period_key
ORDER BY p.comparison_group, p.start_ym, p.end_ym;

-- Pure SQL Bennett (midpoint) Price / Volume + Assortment bridge for Peak Month YoY: 2018-11 -> 2019-11.
-- Uses UNION + FULL emulation so new and dropped SKUs are never omitted (zero unexplained residual).
CREATE VIEW vw_nov_peak_sku_bridge_sql AS
WITH p0 AS (
    SELECT
        product_code,
        SUM(quantity_ordered) AS q0,
        SUM(calc_sales_cents) AS c0,
        SUM(sales_cents) AS s0
    FROM vw_stg_order_lines
    WHERE is_active = 1 AND year_month = '2018-11'
    GROUP BY product_code
),
p1 AS (
    SELECT
        product_code,
        SUM(quantity_ordered) AS q1,
        SUM(calc_sales_cents) AS c1,
        SUM(sales_cents) AS s1
    FROM vw_stg_order_lines
    WHERE is_active = 1 AND year_month = '2019-11'
    GROUP BY product_code
),
merged AS (
    SELECT
        p0.product_code,
        p0.q0, p0.c0, p0.s0,
        COALESCE(p1.q1, 0) AS q1,
        COALESCE(p1.c1, 0) AS c1,
        COALESCE(p1.s1, 0) AS s1
    FROM p0
    LEFT JOIN p1 ON p1.product_code = p0.product_code
    UNION ALL
    SELECT
        p1.product_code,
        0 AS q0, 0 AS c0, 0 AS s0,
        p1.q1, p1.c1, p1.s1
    FROM p1
    LEFT JOIN p0 ON p0.product_code = p1.product_code
    WHERE p0.product_code IS NULL
),
decomposed AS (
    SELECT
        product_code,
        CASE WHEN q0 > 0 AND q1 > 0 THEN 1 ELSE 0 END AS is_matched,
        CASE WHEN q0 = 0 AND q1 > 0 THEN 1 ELSE 0 END AS is_new,
        CASE WHEN q0 > 0 AND q1 = 0 THEN 1 ELSE 0 END AS is_dropped,
        s0,
        s1,
        c0,
        c1,
        CASE
            WHEN q0 > 0 AND q1 > 0
                THEN ((CAST(c1 AS REAL) / q1) - (CAST(c0 AS REAL) / q0)) * ((q0 + q1) / 2.0)
            ELSE 0.0
        END AS price_effect_cents,
        CASE
            WHEN q0 > 0 AND q1 > 0
                THEN (q1 - q0) * (((CAST(c0 AS REAL) / q0) + (CAST(c1 AS REAL) / q1)) / 2.0)
            ELSE 0.0
        END AS volume_effect_cents,
        CASE WHEN q0 = 0 AND q1 > 0 THEN c1 ELSE 0 END AS assortment_new_cents,
        CASE WHEN q0 > 0 AND q1 = 0 THEN -c0 ELSE 0 END AS assortment_dropped_cents
    FROM merged
)
SELECT
    '2018-11 -> 2019-11 (Excl. Cancelled)' AS comparison_label,
    SUM(is_matched) AS matched_sku_count,
    SUM(is_new) AS new_sku_count,
    SUM(is_dropped) AS dropped_sku_count,
    ROUND(SUM(s0) / 100.0, 2) AS baseline_sales_usd,
    ROUND(SUM(s1) / 100.0, 2) AS current_sales_usd,
    ROUND((SUM(s1) - SUM(s0)) / 100.0, 2) AS total_delta_usd,
    ROUND(SUM(price_effect_cents) / 100.0, 2) AS matched_price_effect_usd,
    ROUND(SUM(volume_effect_cents) / 100.0, 2) AS matched_volume_effect_usd,
    ROUND(SUM(assortment_new_cents) / 100.0, 2) AS assortment_new_usd,
    ROUND(SUM(assortment_dropped_cents) / 100.0, 2) AS assortment_dropped_usd,
    ROUND(((SUM(s1) - SUM(s0)) - (SUM(c1) - SUM(c0))) / 100.0, 2) AS csv_rounding_delta_usd,
    ROUND(
        (
            (SUM(s1) - SUM(s0))
            - (
                SUM(price_effect_cents)
                + SUM(volume_effect_cents)
                + SUM(assortment_new_cents)
                + SUM(assortment_dropped_cents)
                + ((SUM(s1) - SUM(s0)) - (SUM(c1) - SUM(c0)))
            )
        ) / 100.0,
        2
    ) AS unexplained_residual_usd
FROM decomposed;

-- Cross-check baseline matching the Tableau auto_sales1.png default view (All Statuses) vs Excl. Cancelled.
CREATE VIEW vw_tableau_baseline_crosscheck AS
SELECT
    'Portfolio Overview (All Statuses = Tableau Screenshot)' AS slice_name,
    'ALL' AS status_scope,
    'ALL' AS country_filter,
    'ALL' AS product_line_filter,
    COUNT(*) AS line_count,
    COUNT(DISTINCT order_number) AS order_count,
    COUNT(DISTINCT customer_name) AS buyer_count,
    SUM(quantity_ordered) AS units,
    ROUND(SUM(sales_cents) / 100.0, 2) AS sales_usd
FROM vw_stg_order_lines
UNION ALL
SELECT
    'Portfolio Overview (Excl. Cancelled = SQL Primary)',
    'EXCL_CANCELLED', 'ALL', 'ALL',
    COUNT(*), COUNT(DISTINCT order_number), COUNT(DISTINCT customer_name),
    SUM(quantity_ordered), ROUND(SUM(sales_cents) / 100.0, 2)
FROM vw_stg_order_lines WHERE is_active = 1
UNION ALL
SELECT
    'Portfolio Overview (Shipped Only)',
    'SHIPPED_ONLY', 'ALL', 'ALL',
    COUNT(*), COUNT(DISTINCT order_number), COUNT(DISTINCT customer_name),
    SUM(quantity_ordered), ROUND(SUM(sales_cents) / 100.0, 2)
FROM vw_stg_order_lines WHERE is_shipped = 1
UNION ALL
SELECT
    'Treemap Reference: Classic Cars (All Statuses)',
    'ALL', 'ALL', 'Classic Cars',
    COUNT(*), COUNT(DISTINCT order_number), COUNT(DISTINCT customer_name),
    SUM(quantity_ordered), ROUND(SUM(sales_cents) / 100.0, 2)
FROM vw_stg_order_lines WHERE product_line = 'Classic Cars'
UNION ALL
SELECT
    'Country Reference: USA (All Statuses)',
    'ALL', 'USA', 'ALL',
    COUNT(*), COUNT(DISTINCT order_number), COUNT(DISTINCT customer_name),
    SUM(quantity_ordered), ROUND(SUM(sales_cents) / 100.0, 2)
FROM vw_stg_order_lines WHERE country = 'USA'
UNION ALL
SELECT
    'Country Reference: USA (Excl. Cancelled)',
    'EXCL_CANCELLED', 'USA', 'ALL',
    COUNT(*), COUNT(DISTINCT order_number), COUNT(DISTINCT customer_name),
    SUM(quantity_ordered), ROUND(SUM(sales_cents) / 100.0, 2)
FROM vw_stg_order_lines WHERE is_active = 1 AND country = 'USA'
UNION ALL
SELECT
    'Country + Product Reference: USA + Classic Cars (Excl. Cancelled)',
    'EXCL_CANCELLED', 'USA', 'Classic Cars',
    COUNT(*), COUNT(DISTINCT order_number), COUNT(DISTINCT customer_name),
    SUM(quantity_ordered), ROUND(SUM(sales_cents) / 100.0, 2)
FROM vw_stg_order_lines WHERE is_active = 1 AND country = 'USA' AND product_line = 'Classic Cars';
