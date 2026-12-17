-- Automobile Sales Analysis (yuslama/automobile-sales-EDA)
-- Tested SQLite (3.x) DDL, staging normalization, calendar spine, LAG,
-- distinct order counts, cancellation reconciliation, and top-5 buyer share.
--
-- Grain definition:
--   1 row = 1 order line item, uniquely identified by (order_number, order_line_number).
--   All reported currency amounts are stored as exact integer cents (USD * 100)
--   to prevent floating-point drift across monthly, country, and buyer rollups.

DROP VIEW IF EXISTS vw_country_totals_excl_cancelled;
DROP VIEW IF EXISTS vw_country_totals_all_statuses;
DROP VIEW IF EXISTS vw_monthly_kpis;
DROP VIEW IF EXISTS vw_monthly_all_statuses;
DROP VIEW IF EXISTS vw_customer_dim_dedup;
DROP VIEW IF EXISTS vw_status_reconciliation;
DROP VIEW IF EXISTS vw_order_grain;
DROP VIEW IF EXISTS vw_calendar_months;
DROP VIEW IF EXISTS vw_stg_order_lines;
DROP TABLE IF EXISTS raw_order_lines;

CREATE TABLE raw_order_lines (
    order_number        INTEGER NOT NULL,
    order_line_number   INTEGER NOT NULL,
    quantity_ordered    INTEGER NOT NULL CHECK (quantity_ordered > 0),
    price_each_cents    INTEGER NOT NULL CHECK (price_each_cents >= 0),
    sales_cents         INTEGER NOT NULL CHECK (sales_cents >= 0),
    order_date          TEXT    NOT NULL, -- Normalized ISO date YYYY-MM-DD
    days_since_last_order INTEGER NOT NULL,
    status              TEXT    NOT NULL,
    product_line        TEXT    NOT NULL,
    msrp_cents          INTEGER NOT NULL CHECK (msrp_cents >= 0),
    product_code        TEXT    NOT NULL,
    customer_name       TEXT    NOT NULL,
    phone               TEXT    NOT NULL,
    city                TEXT    NOT NULL,
    postal_code         TEXT    NOT NULL,
    country             TEXT    NOT NULL,
    deal_size           TEXT    NOT NULL,
    PRIMARY KEY (order_number, order_line_number)
);

CREATE VIEW vw_stg_order_lines AS
SELECT
    order_number,
    order_line_number,
    order_date,
    substr(order_date, 1, 7) AS year_month,
    substr(order_date, 1, 7) || '-01' AS month_start,
    CAST(strftime('%d', order_date) AS INTEGER) AS order_day,
    quantity_ordered,
    price_each_cents,
    sales_cents,
    msrp_cents,
    (quantity_ordered * price_each_cents) AS calc_sales_cents,
    (sales_cents - (quantity_ordered * price_each_cents)) AS sales_discrepancy_cents,
    CASE WHEN price_each_cents > msrp_cents THEN 1 ELSE 0 END AS is_price_above_msrp,
    status,
    CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END AS is_cancelled,
    CASE WHEN status = 'Shipped' THEN 1 ELSE 0 END AS is_shipped,
    CASE WHEN status <> 'Cancelled' THEN 1 ELSE 0 END AS is_active,
    product_line,
    product_code,
    customer_name,
    city,
    country,
    deal_size
FROM raw_order_lines;

-- One row per unique buyer key (customer_name). Contrasts with raw phone, which can collide across distinct buyers.
CREATE VIEW vw_customer_dim_dedup AS
SELECT
    customer_name,
    MIN(city) AS city,
    MIN(country) AS country,
    MIN(postal_code) AS postal_code
FROM raw_order_lines
GROUP BY customer_name;

-- Order-header grain: 1 row per distinct ORDERNUMBER.
CREATE VIEW vw_order_grain AS
SELECT
    order_number,
    MIN(order_date) AS order_date,
    MIN(year_month) AS year_month,
    MIN(order_day) AS order_day,
    MIN(customer_name) AS customer_name,
    MIN(country) AS country,
    MIN(status) AS status,
    MAX(is_cancelled) AS is_cancelled,
    MIN(is_active) AS is_active,
    MIN(is_shipped) AS is_shipped,
    COUNT(*) AS order_line_count,
    SUM(quantity_ordered) AS total_units,
    SUM(sales_cents) AS order_sales_cents,
    SUM(calc_sales_cents) AS order_calc_sales_cents
FROM vw_stg_order_lines
GROUP BY order_number;

CREATE VIEW vw_status_reconciliation AS
SELECT
    status,
    COUNT(*) AS line_count,
    COUNT(DISTINCT order_number) AS distinct_order_count,
    COUNT(DISTINCT customer_name) AS distinct_buyer_count,
    SUM(quantity_ordered) AS total_units,
    SUM(sales_cents) AS reported_sales_cents,
    ROUND(SUM(sales_cents) / 100.0, 2) AS reported_sales_usd,
    ROUND(SUM(calc_sales_cents) / 100.0, 2) AS computed_sales_usd,
    ROUND((SUM(sales_cents) - SUM(calc_sales_cents)) / 100.0, 2) AS rounding_discrepancy_usd
FROM vw_stg_order_lines
GROUP BY status;

-- Continuous calendar month spine from min(order_date) month to max(order_date) month.
-- Ensures missing months stay visible in LAG and prevents skipping across calendar gaps.
CREATE VIEW vw_calendar_months AS
WITH RECURSIVE bounds AS (
    SELECT
        date(strftime('%Y-%m-01', MIN(order_date))) AS min_month,
        date(strftime('%Y-%m-01', MAX(order_date))) AS max_month
    FROM raw_order_lines
),
months(month_start) AS (
    SELECT min_month FROM bounds WHERE min_month IS NOT NULL
    UNION ALL
    SELECT date(month_start, '+1 month')
    FROM months, bounds
    WHERE month_start < bounds.max_month
)
SELECT
    strftime('%Y-%m', month_start) AS year_month,
    month_start,
    CAST(strftime('%d', date(month_start, '+1 month', '-1 day')) AS INTEGER) AS days_in_month
FROM months;

CREATE VIEW vw_monthly_all_statuses AS
WITH monthly_gross AS (
    SELECT
        year_month,
        COUNT(*) AS all_line_count,
        COUNT(DISTINCT order_number) AS all_order_count,
        COUNT(DISTINCT customer_name) AS all_buyer_count,
        SUM(quantity_ordered) AS all_units,
        SUM(sales_cents) AS all_sales_cents,
        SUM(CASE WHEN is_shipped = 1 THEN sales_cents ELSE 0 END) AS shipped_sales_cents,
        COUNT(DISTINCT CASE WHEN is_cancelled = 1 THEN order_number END) AS cancelled_order_count,
        SUM(CASE WHEN is_cancelled = 1 THEN sales_cents ELSE 0 END) AS cancelled_sales_cents,
        MIN(order_day) AS min_order_day,
        MAX(order_day) AS max_order_day
    FROM vw_stg_order_lines
    GROUP BY year_month
)
SELECT
    c.year_month,
    c.month_start,
    c.days_in_month,
    COALESCE(g.all_line_count, 0) AS all_line_count,
    COALESCE(g.all_order_count, 0) AS all_order_count,
    COALESCE(g.all_buyer_count, 0) AS all_buyer_count,
    COALESCE(g.all_units, 0) AS all_units,
    COALESCE(g.all_sales_cents, 0) AS all_sales_cents,
    ROUND(COALESCE(g.all_sales_cents, 0) / 100.0, 2) AS all_sales_usd,
    ROUND(COALESCE(g.shipped_sales_cents, 0) / 100.0, 2) AS shipped_sales_usd,
    COALESCE(g.cancelled_order_count, 0) AS cancelled_order_count,
    ROUND(COALESCE(g.cancelled_sales_cents, 0) / 100.0, 2) AS cancelled_sales_usd,
    g.min_order_day,
    g.max_order_day
FROM vw_calendar_months c
LEFT JOIN monthly_gross g ON g.year_month = c.year_month
ORDER BY c.month_start;

-- Primary monthly KPI view (excludes 'Cancelled' lines while keeping reconciliation columns).
-- Uses LAG on the continuous calendar spine, suppresses % change against a zero or NULL baseline,
-- and joins top-5 buyer share at month grain (no fan-out of line or order counts).
CREATE VIEW vw_monthly_kpis AS
WITH active_monthly AS (
    SELECT
        year_month,
        COUNT(*) AS active_line_count,
        COUNT(DISTINCT order_number) AS distinct_order_count,
        COUNT(DISTINCT customer_name) AS distinct_buyer_count,
        SUM(quantity_ordered) AS total_units,
        SUM(sales_cents) AS revenue_cents,
        SUM(CASE WHEN is_shipped = 1 THEN sales_cents ELSE 0 END) AS shipped_revenue_cents,
        SUM(CASE WHEN is_shipped = 0 THEN sales_cents ELSE 0 END) AS open_or_disputed_revenue_cents,
        MIN(order_day) AS min_order_day,
        MAX(order_day) AS max_order_day
    FROM vw_stg_order_lines
    WHERE is_active = 1
    GROUP BY year_month
),
buyer_monthly AS (
    SELECT
        year_month,
        customer_name,
        SUM(sales_cents) AS buyer_revenue_cents
    FROM vw_stg_order_lines
    WHERE is_active = 1
    GROUP BY year_month, customer_name
),
ranked_buyers AS (
    SELECT
        year_month,
        customer_name,
        buyer_revenue_cents,
        ROW_NUMBER() OVER (
            PARTITION BY year_month
            ORDER BY buyer_revenue_cents DESC, customer_name ASC
        ) AS buyer_rank
    FROM buyer_monthly
),
top5_monthly AS (
    SELECT
        year_month,
        SUM(CASE WHEN buyer_rank <= 5 THEN buyer_revenue_cents ELSE 0 END) AS top5_buyer_revenue_cents,
        COUNT(CASE WHEN buyer_rank <= 5 THEN 1 END) AS top5_buyer_count
    FROM ranked_buyers
    GROUP BY year_month
),
spine_joined AS (
    SELECT
        c.year_month,
        c.month_start,
        c.days_in_month,
        COALESCE(a.active_line_count, 0) AS active_line_count,
        COALESCE(a.distinct_order_count, 0) AS distinct_order_count,
        COALESCE(a.distinct_buyer_count, 0) AS distinct_buyer_count,
        COALESCE(a.total_units, 0) AS total_units,
        COALESCE(a.revenue_cents, 0) AS revenue_cents,
        COALESCE(a.shipped_revenue_cents, 0) AS shipped_revenue_cents,
        COALESCE(a.open_or_disputed_revenue_cents, 0) AS open_or_disputed_revenue_cents,
        a.min_order_day,
        a.max_order_day,
        COALESCE(t.top5_buyer_revenue_cents, 0) AS top5_buyer_revenue_cents,
        COALESCE(t.top5_buyer_count, 0) AS top5_buyer_count,
        g.all_order_count,
        g.all_sales_usd,
        g.cancelled_order_count,
        g.cancelled_sales_usd
    FROM vw_calendar_months c
    LEFT JOIN active_monthly a ON a.year_month = c.year_month
    LEFT JOIN top5_monthly t ON t.year_month = c.year_month
    LEFT JOIN vw_monthly_all_statuses g ON g.year_month = c.year_month
),
with_lag AS (
    SELECT
        *,
        LAG(year_month) OVER (ORDER BY month_start) AS prior_year_month,
        LAG(revenue_cents) OVER (ORDER BY month_start) AS prior_month_revenue_cents,
        LAG(distinct_order_count) OVER (ORDER BY month_start) AS prior_month_order_count
    FROM spine_joined
)
SELECT
    year_month,
    month_start,
    days_in_month,
    CASE WHEN all_order_count = 0 THEN 1 ELSE 0 END AS is_missing_month,
    active_line_count,
    distinct_order_count,
    distinct_buyer_count,
    total_units,
    revenue_cents,
    ROUND(revenue_cents / 100.0, 2) AS revenue_usd,
    ROUND(shipped_revenue_cents / 100.0, 2) AS shipped_revenue_usd,
    ROUND(open_or_disputed_revenue_cents / 100.0, 2) AS open_or_disputed_revenue_usd,
    CASE
        WHEN distinct_order_count > 0 THEN ROUND((revenue_cents / 100.0) / distinct_order_count, 2)
        ELSE NULL
    END AS sales_per_order_usd,
    top5_buyer_count,
    ROUND(top5_buyer_revenue_cents / 100.0, 2) AS top5_buyer_revenue_usd,
    CASE
        WHEN revenue_cents > 0 THEN ROUND(top5_buyer_revenue_cents * 100.0 / revenue_cents, 2)
        ELSE NULL
    END AS top5_buyer_share_pct,
    prior_year_month,
    CASE
        WHEN prior_month_revenue_cents IS NOT NULL THEN ROUND(prior_month_revenue_cents / 100.0, 2)
        ELSE NULL
    END AS prior_month_revenue_usd,
    prior_month_order_count,
    CASE
        WHEN prior_month_revenue_cents IS NOT NULL THEN ROUND((revenue_cents - prior_month_revenue_cents) / 100.0, 2)
        ELSE NULL
    END AS mom_delta_usd,
    CASE
        WHEN prior_month_revenue_cents IS NULL OR prior_month_revenue_cents = 0 THEN NULL
        ELSE ROUND((revenue_cents - prior_month_revenue_cents) * 100.0 / prior_month_revenue_cents, 2)
    END AS mom_growth_pct,
    CASE
        WHEN prior_month_revenue_cents IS NULL THEN 'NO_PRIOR_MONTH'
        WHEN prior_month_revenue_cents = 0 THEN 'UNAVAILABLE_ZERO_BASELINE'
        WHEN revenue_cents = 0 THEN 'ZERO_CURRENT_MONTH'
        ELSE 'COMPARABLE'
    END AS mom_growth_status,
    min_order_day,
    max_order_day,
    CASE
        WHEN all_order_count = 0 THEN 'MISSING_MONTH'
        WHEN active_line_count = 0 THEN 'CANCELLED_ONLY_MONTH'
        WHEN min_order_day >= 15 OR max_order_day <= 17 THEN 'PARTIAL_MONTH_WINDOW'
        ELSE 'ACTIVE_MONTH'
    END AS coverage_flag,
    all_order_count,
    all_sales_usd,
    cancelled_order_count,
    cancelled_sales_usd
FROM with_lag
ORDER BY month_start;

CREATE VIEW vw_country_totals_excl_cancelled AS
WITH total AS (
    SELECT SUM(sales_cents) AS grand_total_cents
    FROM vw_stg_order_lines
    WHERE is_active = 1
)
SELECT
    s.country,
    COUNT(*) AS active_line_count,
    COUNT(DISTINCT s.order_number) AS distinct_order_count,
    COUNT(DISTINCT s.customer_name) AS distinct_buyer_count,
    SUM(s.quantity_ordered) AS total_units,
    SUM(s.sales_cents) AS revenue_cents,
    ROUND(SUM(s.sales_cents) / 100.0, 2) AS revenue_usd,
    ROUND(SUM(s.sales_cents) * 100.0 / NULLIF(t.grand_total_cents, 0), 2) AS revenue_share_pct
FROM vw_stg_order_lines s
CROSS JOIN total t
WHERE s.is_active = 1
GROUP BY s.country, t.grand_total_cents
ORDER BY revenue_cents DESC, s.country ASC;

CREATE VIEW vw_country_totals_all_statuses AS
WITH total AS (
    SELECT SUM(sales_cents) AS grand_total_cents
    FROM vw_stg_order_lines
)
SELECT
    s.country,
    COUNT(*) AS line_count,
    COUNT(DISTINCT s.order_number) AS distinct_order_count,
    COUNT(DISTINCT s.customer_name) AS distinct_buyer_count,
    SUM(s.quantity_ordered) AS total_units,
    SUM(s.sales_cents) AS revenue_cents,
    ROUND(SUM(s.sales_cents) / 100.0, 2) AS revenue_usd,
    ROUND(SUM(s.sales_cents) * 100.0 / NULLIF(t.grand_total_cents, 0), 2) AS revenue_share_pct
FROM vw_stg_order_lines s
CROSS JOIN total t
GROUP BY s.country, t.grand_total_cents
ORDER BY revenue_cents DESC, s.country ASC;
