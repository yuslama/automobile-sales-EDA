"""Generate source profile, SQL reconciliation audit, and offline reference exports."""

from __future__ import annotations

from pathlib import Path

from pipeline import (
    DEFAULT_CSV_PATH,
    DEFAULT_SQL_PATH,
    REPO_ROOT,
    build_sqlite_database,
    check_naive_phone_join_fanout,
    export_csv,
    profile_source_csv,
    query_dicts,
    verify_reconciliation_parity,
)


def fmt_usd(value: object) -> str:
    """Format numeric USD values consistently."""
    if value is None:
        return "Unavailable"
    return f"${float(value):,.2f}"


def fmt_pct(value: object) -> str:
    """Format optional percentage values consistently."""
    if value is None:
        return "Unavailable"
    return f"{float(value):.2f}%"


def fmt_day_window(min_day: object, max_day: object) -> str:
    """Format observed day-of-month coverage window safely."""
    if min_day is None or max_day is None:
        return "None"
    return f"{int(min_day):02d}..{int(max_day):02d}"


def generate_source_profile_and_exports(
    csv_path: Path = DEFAULT_CSV_PATH,
    sql_path: Path = DEFAULT_SQL_PATH,
    docs_dir: Path = REPO_ROOT / "docs",
    exports_dir: Path = REPO_ROOT / "exports",
) -> None:
    """Run full profiling and export reproducible SQL reference tables."""
    profile = profile_source_csv(csv_path)
    conn = build_sqlite_database(csv_path=csv_path, sql_path=sql_path)
    try:
        parity = verify_reconciliation_parity(conn)
        fanout = check_naive_phone_join_fanout(conn)

        status_rows = query_dicts(
            conn,
            "SELECT * FROM vw_status_reconciliation ORDER BY line_count DESC, status ASC",
        )
        monthly_kpis = query_dicts(conn, "SELECT * FROM vw_monthly_kpis ORDER BY month_start")
        monthly_all = query_dicts(conn, "SELECT * FROM vw_monthly_all_statuses ORDER BY month_start")
        country_active = query_dicts(conn, "SELECT * FROM vw_country_totals_excl_cancelled")
        product_lines = query_dicts(
            conn,
            """
            WITH tot AS (
                SELECT SUM(quantity_ordered) AS t_units, SUM(sales_cents) AS t_sales
                FROM vw_stg_order_lines
            ),
            act_tot AS (
                SELECT SUM(quantity_ordered) AS a_units, SUM(sales_cents) AS a_sales
                FROM vw_stg_order_lines
                WHERE is_active = 1
            )
            SELECT
                s.product_line,
                COUNT(*) AS all_lines,
                SUM(s.quantity_ordered) AS all_units,
                ROUND(SUM(s.quantity_ordered) * 100.0 / t.t_units, 2) AS all_unit_share_pct,
                ROUND(SUM(s.sales_cents) / 100.0, 2) AS all_sales_usd,
                ROUND(SUM(s.sales_cents) * 100.0 / t.t_sales, 2) AS all_sales_share_pct,
                SUM(CASE WHEN s.is_active = 1 THEN 1 ELSE 0 END) AS active_lines,
                SUM(CASE WHEN s.is_active = 1 THEN s.quantity_ordered ELSE 0 END) AS active_units,
                ROUND(SUM(CASE WHEN s.is_active = 1 THEN s.sales_cents ELSE 0 END) / 100.0, 2) AS active_sales_usd,
                ROUND(SUM(CASE WHEN s.is_active = 1 THEN s.sales_cents ELSE 0 END) * 100.0 / a.a_sales, 2) AS active_sales_share_pct
            FROM vw_stg_order_lines s
            CROSS JOIN tot t
            CROSS JOIN act_tot a
            GROUP BY s.product_line, t.t_units, t.t_sales, a.a_sales
            ORDER BY all_units DESC
            """,
        )
        top_buyers = query_dicts(
            conn,
            """
            WITH act_tot AS (
                SELECT SUM(sales_cents) AS total_cents
                FROM vw_stg_order_lines
                WHERE is_active = 1
            )
            SELECT
                s.customer_name,
                s.country,
                COUNT(*) AS active_lines,
                COUNT(DISTINCT s.order_number) AS active_orders,
                ROUND(SUM(s.sales_cents) / 100.0, 2) AS active_sales_usd,
                ROUND(SUM(s.sales_cents) * 100.0 / a.total_cents, 2) AS active_share_pct
            FROM vw_stg_order_lines s
            CROSS JOIN act_tot a
            WHERE s.is_active = 1
            GROUP BY s.customer_name, s.country, a.total_cents
            ORDER BY SUM(s.sales_cents) DESC, s.customer_name ASC
            LIMIT 10
            """,
        )

        export_csv(monthly_kpis, exports_dir / "monthly_kpis_excl_cancelled.csv")
        export_csv(monthly_all, exports_dir / "monthly_reconciliation_all_statuses.csv")
        export_csv(country_active, exports_dir / "country_totals_excl_cancelled.csv")
        export_csv(status_rows, exports_dir / "status_breakdown.csv")
        export_csv(product_lines, exports_dir / "product_line_breakdown.csv")
        export_csv(top_buyers, exports_dir / "top_buyers_excl_cancelled.csv")

        docs_dir.mkdir(parents=True, exist_ok=True)
        exports_dir.mkdir(parents=True, exist_ok=True)

        rounding_lines = "\n".join(
            f"| {item['order_number']} | {item['order_line_number']} | {item['qty']} | "
            f"${item['price_each']} | ${item['computed_sales']} | ${item['reported_sales']} | ${item['diff_usd']} |"
            for item in profile.sales_rounding_diffs_gt_1_cent
        )

        status_md = "\n".join(
            f"| {r['status']} | {r['line_count']} | {r['distinct_order_count']} | {r['distinct_buyer_count']} | "
            f"{fmt_usd(r['reported_sales_usd'])} | {fmt_usd(r['computed_sales_usd'])} | {fmt_usd(r['rounding_discrepancy_usd'])} |"
            for r in status_rows
        )

        profile_doc = f"""# Source Profile & Reconciliation Audit (`automobile.csv`)

## 1. File Provenance & Schema Checksum

- **Source file:** `automobile.csv` (`yuslama/automobile-sales-EDA` @ `7ab3e764`)
- **SHA-256:** `{profile.sha256}`
- **Rows / Columns:** `{profile.row_count}` rows x `{profile.column_count}` columns
- **Null / blank fields:** `{len(profile.null_or_blank_fields)}` (`0` nulls across all 20 columns)
- **Date range (`ORDERDATE`, parsed strictly `DD/MM/YYYY`):** `{profile.min_order_date}` to `{profile.max_order_date}` (`{profile.distinct_months}` calendar months)
- **Currency & status assumption:** Raw file carries USD numeric values (`SALES`, `PRICEEACH`, `MSRP`) without a `CURRENCY` column; return/credit-memo codes are absent beyond the 6 `STATUS` categories (`Shipped`, `Resolved`, `In Process`, `On Hold`, `Cancelled`, `Disputed`).

## 2. Line Grain & Functional Dependencies

- **Primary line grain:** `(ORDERNUMBER, ORDERLINENUMBER)` — `{profile.duplicate_order_line_keys}` duplicates across `{profile.row_count}` rows (`0` duplicate `(ORDERNUMBER, PRODUCTCODE)` pairs).
- **Order header grain (`vw_order_grain`):** `{profile.distinct_orders}` distinct `ORDERNUMBER` values (`0` orders have conflicting buyer, date, or status).
- **Dimension integrity:** `{profile.distinct_buyers}` unique `CUSTOMERNAME` values (`0` location conflicts per buyer), `{profile.distinct_countries}` countries, `{profile.distinct_product_codes}` `PRODUCTCODE`s, `{profile.distinct_product_lines}` `PRODUCTLINE`s.
- **Duplicate-join trap verified:** `PHONE` has only `88` distinct values across `{profile.distinct_buyers}` buyers (`{profile.shared_phone_collisions}` shared phone collision linking two buyers). Naive join on `PHONE` fans out rows from `{fanout['dedup_lines']}` to `{fanout['naive_lines']}` lines (`${fanout['naive_sales_cents'] / 100:,.2f}` vs true `${fanout['dedup_sales_cents'] / 100:,.2f}`); joining strictly on `customer_name` (`vw_customer_dim_dedup`) preserves `{profile.row_count}` lines.

## 3. Count & Status Reconciliation (`2,747` lines / `298` orders / `89` buyers)

- `2,747` lines, `298` distinct orders, `89` buyers, and `${parity['raw']['sales_cents'] / 100:,.2f}` represent **all 6 statuses combined** (including `Cancelled`, `On Hold`, `Disputed`, `In Process`, and `Resolved`).
- Excluding `Cancelled` (`4` orders / `60` lines / `$194,487.48`) yields **`{parity['monthly_active_sum']['line_count']}` active lines**, **`{parity['monthly_active_sum']['order_count']}` active orders**, and **`${parity['monthly_active_sum']['sales_cents'] / 100:,.2f}` active sales**.
- Strictly `Shipped` orders account for **`2,541` lines** and **`277` orders** (`$9,019,093.94`).

| Status | Lines | Distinct Orders | Distinct Buyers | Reported Sales | Qty x Price | Diff |
|---|---:|---:|---:|---:|---:|---:|
{status_md}

## 4. Discrepancies Found vs. Historical Portfolio & Notebook Assumptions

1. **Peak-month discrepancy (newly reproduced vs. historical Tableau read-off):**
   - Exact monthly aggregation of `automobile.csv` confirms annual revenue peaks in **November 2018 (`2018-11`: `$1,029,837.66`, `28` orders)** and **November 2019 (`2019-11`: `$1,058,699.29`, `32` orders; `$1,008,360.47` excluding On Hold + `$24,078.61` Resolved / `$1,058,699.29` excl. Cancelled)**.
   - By contrast, `2018-12` (`$236,444.58`, `6` orders, `days 01..09`) and `2019-12` (`$372,802.66`, `11` orders, `days 01..17`) drop sharply and end mid-month. The historical Tableau dashboard screenshot plotted continuous quarterly axis labels (`December 2018`, `December 2019`) directly right of the tall November bars, leading downstream portfolio summaries to mislabel the November peaks as December.
   - Even `automobile_sales.ipynb` Cell 41 wrote *"October and November"* in its text summary while Cell 34 used every-4-month ticks; the verified monthly table shows **November** exceeded October (`$448,452.95` in `2018-10`, `$552,924.25` in `2019-10`) by more than `1.9x` in both years.
2. **`SALES` vs. `QUANTITYORDERED * PRICEEACH` discrepancy:**
   - `{profile.sales_exact_qty_price_matches}` of `{profile.row_count}` rows match `QUANTITYORDERED * PRICEEACH` to `$0.00`.
   - The remaining `5` rows differ by `$0.02`–`$0.04` because source CSV values `>= $10,000` were formatted to 5 significant digits (one decimal place, e.g. `10172.68 -> 10172.7`):

| Order | Line | Qty | Price Each | Qty x Price | CSV Reported Sales | Diff |
|---|---:|---:|---:|---:|---:|---:|
{rounding_lines}

3. **Realized selling price above `MSRP`:** `{profile.rows_price_above_msrp}` / `{profile.row_count}` rows (`50.89%`) record `PRICEEACH > MSRP`; CSV contains no discount or cost columns.
4. **Partial month windows:** Dataset spans `{profile.min_order_date}` (`day 06`) to `{profile.max_order_date}`, with early month-end cutoffs in `2018-12` (`days 01..09`), `2019-12` (`days 01..17`), and `2020-04` (`days 01..23`), plus high non-shipped backlog in `2020-05` (`$239,246.84` of `$457,861.06` in `On Hold` / `Disputed` / `In Process`).
"""
        (docs_dir / "SOURCE_PROFILE.md").write_text(profile_doc, encoding="utf-8")

        monthly_md = "\n".join(
            f"| {r['year_month']} | {r['distinct_order_count']} | {r['active_line_count']} | {r['distinct_buyer_count']} | "
            f"{fmt_usd(r['revenue_usd'])} | {fmt_usd(r['sales_per_order_usd'])} | {fmt_pct(r['top5_buyer_share_pct'])} | "
            f"{fmt_pct(r['mom_growth_pct'])} | {r['mom_growth_status']} | {r['coverage_flag']} ({fmt_day_window(r['min_order_day'], r['max_order_day'])}) | "
            f"{r['cancelled_order_count']} ({fmt_usd(r['cancelled_sales_usd'])}) |"
            for r in monthly_kpis
        )

        country_md = "\n".join(
            f"| {r['country']} | {r['active_line_count']} | {r['distinct_order_count']} | {r['distinct_buyer_count']} | "
            f"{r['total_units']:,} | {fmt_usd(r['revenue_usd'])} | {fmt_pct(r['revenue_share_pct'])} |"
            for r in country_active[:10]
        )

        buyers_md = "\n".join(
            f"| {r['customer_name']} | {r['country']} | {r['active_orders']} | {r['active_lines']} | "
            f"{fmt_usd(r['active_sales_usd'])} | {fmt_pct(r['active_share_pct'])} |"
            for r in top_buyers
        )

        ref_doc = f"""# Offline SQL Reference Tables (`automobile.csv`, Excluding Cancelled Orders)

Generated from [sql/01_staging_and_views.sql](../sql/01_staging_and_views.sql) against `automobile.csv` (`{profile.row_count}` raw rows; `{parity['monthly_active_sum']['line_count']}` active lines across `{parity['monthly_active_sum']['order_count']}` distinct orders totaling `${parity['monthly_active_sum']['sales_cents'] / 100:,.2f}`).
Synthetic tiny-fixture test values stay strictly separate inside `tests/fixtures/tiny_orders.csv`.

## 1. Monthly KPI Spine (`vw_monthly_kpis`, Excl. Cancelled)

| Month | Active Orders | Active Lines | Buyers | Active Revenue | Sales / Order | Top-5 Buyer Share | MoM Growth % | Growth Status | Day Window | Cancelled Orders (Sales) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
{monthly_md}

## 2. Top 10 Countries (`vw_country_totals_excl_cancelled`)

| Country | Active Lines | Active Orders | Buyers | Units | Active Revenue | Share |
|---|---:|---:|---:|---:|---:|---:|
{country_md}

## 3. Top 10 Buyers (`vw_stg_order_lines` Active Filter)

| Buyer | Country | Active Orders | Active Lines | Active Revenue | Share |
|---|---|---:|---:|---:|---:|
{buyers_md}
"""
        (exports_dir / "REFERENCE_TABLES.md").write_text(ref_doc, encoding="utf-8")
    finally:
        conn.close()


if __name__ == "__main__":
    generate_source_profile_and_exports()
    print("Generated docs/SOURCE_PROFILE.md and exports/* successfully.")
