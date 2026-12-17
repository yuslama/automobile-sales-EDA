"""Complete-period comparison, Bennett SKU Price/Volume/Assortment decomposition, and 04B exports."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from pipeline import (
    DEFAULT_CSV_PATH,
    DEFAULT_SQL_PATH,
    REPO_ROOT,
    build_sqlite_database,
    export_csv,
    query_dicts,
)

PERIOD_SQL_PATH = REPO_ROOT / "sql" / "02_period_decomposition_views.sql"


@dataclass(frozen=True)
class DecompositionResult:
    label: str
    period_0: str
    period_1: str
    matched_skus: int
    new_skus: int
    dropped_skus: int
    baseline_sales_usd: Decimal
    current_sales_usd: Decimal
    total_delta_usd: Decimal
    matched_price_effect_usd: Decimal
    matched_volume_effect_usd: Decimal
    assortment_new_usd: Decimal
    assortment_dropped_usd: Decimal
    csv_rounding_delta_usd: Decimal
    unexplained_residual_usd: Decimal


def quantize_2(val: Decimal) -> Decimal:
    """Round Decimal cleanly to USD cents using standard half-up rounding."""
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_04b_database(csv_path: Path = DEFAULT_CSV_PATH) -> sqlite3.Connection:
    """Load CSV into SQLite with both 04A staging views and 04B period/decomposition views."""
    return build_sqlite_database(
        csv_path=csv_path,
        sql_path=DEFAULT_SQL_PATH,
        extra_sql_paths=(PERIOD_SQL_PATH,),
    )


def decompose_period_windows(
    conn: sqlite3.Connection,
    label: str,
    p0_start_ym: str,
    p0_end_ym: str,
    p1_start_ym: str,
    p1_end_ym: str,
    *,
    active_only: bool = True,
    exclude_partial_months: bool = True,
    country: str | None = None,
    product_line: str | None = None,
) -> DecompositionResult:
    """
    Compute exact additive Bennett/midpoint Price & Volume effects on matched SKUs,
    separate Assortment New / Dropped effects, and reconcile CSV rounding differences.
    """
    filters = ["1=1"]
    params_base: list[object] = []

    if active_only:
        filters.append("s.is_active = 1")
    if exclude_partial_months:
        filters.append(
            "s.year_month NOT IN (SELECT year_month FROM vw_monthly_kpis WHERE coverage_flag = 'PARTIAL_MONTH_WINDOW')"
        )
    if country is not None:
        filters.append("s.country = ?")
        params_base.append(country)
    if product_line is not None:
        filters.append("s.product_line = ?")
        params_base.append(product_line)

    where_sql = " AND ".join(filters)
    sql = f"""
    WITH p0 AS (
        SELECT
            s.product_code,
            SUM(s.quantity_ordered) AS q0,
            SUM(s.calc_sales_cents) AS c0,
            SUM(s.sales_cents) AS s0
        FROM vw_stg_order_lines s
        WHERE {where_sql} AND s.year_month BETWEEN ? AND ?
        GROUP BY s.product_code
    ),
    p1 AS (
        SELECT
            s.product_code,
            SUM(s.quantity_ordered) AS q1,
            SUM(s.calc_sales_cents) AS c1,
            SUM(s.sales_cents) AS s1
        FROM vw_stg_order_lines s
        WHERE {where_sql} AND s.year_month BETWEEN ? AND ?
        GROUP BY s.product_code
    )
    SELECT
        COALESCE(p0.product_code, p1.product_code) AS product_code,
        COALESCE(p0.q0, 0) AS q0,
        COALESCE(p0.c0, 0) AS c0,
        COALESCE(p0.s0, 0) AS s0,
        COALESCE(p1.q1, 0) AS q1,
        COALESCE(p1.c1, 0) AS c1,
        COALESCE(p1.s1, 0) AS s1
    FROM p0
    LEFT JOIN p1 ON p1.product_code = p0.product_code
    UNION ALL
    SELECT
        p1.product_code,
        0, 0, 0,
        p1.q1, p1.c1, p1.s1
    FROM p1
    LEFT JOIN p0 ON p0.product_code = p1.product_code
    WHERE p0.product_code IS NULL
    """
    params = [*params_base, p0_start_ym, p0_end_ym, *params_base, p1_start_ym, p1_end_ym]
    rows = [dict(row) for row in conn.execute(sql, params).fetchall()]

    matched = [r for r in rows if int(r["q0"]) > 0 and int(r["q1"]) > 0]
    new_skus = [r for r in rows if int(r["q0"]) == 0 and int(r["q1"]) > 0]
    dropped_skus = [r for r in rows if int(r["q0"]) > 0 and int(r["q1"]) == 0]

    s0 = sum((Decimal(int(r["s0"])) for r in rows), Decimal("0")) / Decimal("100")
    s1 = sum((Decimal(int(r["s1"])) for r in rows), Decimal("0")) / Decimal("100")
    c0 = sum((Decimal(int(r["c0"])) for r in rows), Decimal("0")) / Decimal("100")
    c1 = sum((Decimal(int(r["c1"])) for r in rows), Decimal("0")) / Decimal("100")

    price_effect = Decimal("0")
    volume_effect = Decimal("0")
    for r in matched:
        q0 = Decimal(int(r["q0"]))
        q1 = Decimal(int(r["q1"]))
        p0 = (Decimal(int(r["c0"])) / Decimal("100")) / q0
        p1 = (Decimal(int(r["c1"])) / Decimal("100")) / q1
        price_effect += (p1 - p0) * (q0 + q1) / Decimal("2")
        volume_effect += (q1 - q0) * (p0 + p1) / Decimal("2")

    assort_new = sum((Decimal(int(r["c1"])) for r in new_skus), Decimal("0")) / Decimal("100")
    assort_drop = -sum((Decimal(int(r["c0"])) for r in dropped_skus), Decimal("0")) / Decimal("100")
    csv_round_delta = (s1 - s0) - (c1 - c0)

    p_usd = quantize_2(price_effect)
    v_usd = quantize_2(volume_effect)
    an_usd = quantize_2(assort_new)
    ad_usd = quantize_2(assort_drop)
    rd_usd = quantize_2(csv_round_delta)
    total_delta = quantize_2(s1 - s0)
    residual = quantize_2(total_delta - (p_usd + v_usd + an_usd + ad_usd + rd_usd))

    return DecompositionResult(
        label=label,
        period_0=f"{p0_start_ym}..{p0_end_ym}",
        period_1=f"{p1_start_ym}..{p1_end_ym}",
        matched_skus=len(matched),
        new_skus=len(new_skus),
        dropped_skus=len(dropped_skus),
        baseline_sales_usd=quantize_2(s0),
        current_sales_usd=quantize_2(s1),
        total_delta_usd=total_delta,
        matched_price_effect_usd=p_usd,
        matched_volume_effect_usd=v_usd,
        assortment_new_usd=an_usd,
        assortment_dropped_usd=ad_usd,
        csv_rounding_delta_usd=rd_usd,
        unexplained_residual_usd=residual,
    )


def verify_decomposition_reconciles(
    result: DecompositionResult,
    tolerance_usd: Decimal = Decimal("0.01"),
) -> None:
    """Assert that Price + Volume + Assortment + CSV rounding explains delta within rounding tolerance."""
    if abs(result.unexplained_residual_usd) > tolerance_usd:
        raise ValueError(
            f"Decomposition failed reconciliation for '{result.label}': "
            f"delta={result.total_delta_usd}, residual={result.unexplained_residual_usd}"
        )


def naive_inner_join_omitting_assortment(
    conn: sqlite3.Connection,
    label: str,
    p0_start_ym: str,
    p0_end_ym: str,
    p1_start_ym: str,
    p1_end_ym: str,
) -> DecompositionResult:
    """
    Demonstrate broken reconciliation when an analyst uses INNER JOIN on matched SKUs
    while comparing against total period revenue (omitting New and Dropped assortment SKUs).
    """
    full = decompose_period_windows(
        conn, label, p0_start_ym, p0_end_ym, p1_start_ym, p1_end_ym, exclude_partial_months=False
    )
    residual_missing_assort = quantize_2(
        full.total_delta_usd
        - (full.matched_price_effect_usd + full.matched_volume_effect_usd + full.csv_rounding_delta_usd)
    )
    return DecompositionResult(
        label=f"{label} [NAIVE INNER JOIN]",
        period_0=full.period_0,
        period_1=full.period_1,
        matched_skus=full.matched_skus,
        new_skus=0,
        dropped_skus=0,
        baseline_sales_usd=full.baseline_sales_usd,
        current_sales_usd=full.current_sales_usd,
        total_delta_usd=full.total_delta_usd,
        matched_price_effect_usd=full.matched_price_effect_usd,
        matched_volume_effect_usd=full.matched_volume_effect_usd,
        assortment_new_usd=Decimal("0.00"),
        assortment_dropped_usd=Decimal("0.00"),
        csv_rounding_delta_usd=full.csv_rounding_delta_usd,
        unexplained_residual_usd=residual_missing_assort,
    )


def run_filtered_slice(
    conn: sqlite3.Connection,
    *,
    status_scope: str = "excl_cancelled",
    country: str | None = None,
    product_line: str | None = None,
    exclude_partial_months: bool = True,
) -> dict[str, object]:
    """Compute filtered totals (lines, distinct orders, buyers, units, sales, top5 buyer share)."""
    filters = ["1=1"]
    params: list[object] = []

    if status_scope == "excl_cancelled":
        filters.append("s.is_active = 1")
    elif status_scope == "shipped_only":
        filters.append("s.is_shipped = 1")
    elif status_scope != "all":
        raise ValueError(f"Unsupported status_scope '{status_scope}'")

    if exclude_partial_months:
        filters.append(
            "s.year_month NOT IN (SELECT year_month FROM vw_monthly_kpis WHERE coverage_flag = 'PARTIAL_MONTH_WINDOW')"
        )
    if country is not None:
        filters.append("s.country = ?")
        params.append(country)
    if product_line is not None:
        filters.append("s.product_line = ?")
        params.append(product_line)

    where_sql = " AND ".join(filters)
    summary_sql = f"""
    WITH filtered AS (
        SELECT * FROM vw_stg_order_lines s WHERE {where_sql}
    ),
    buyers AS (
        SELECT customer_name, SUM(sales_cents) AS buyer_cents
        FROM filtered GROUP BY customer_name
    ),
    ranked AS (
        SELECT buyer_cents, ROW_NUMBER() OVER (ORDER BY buyer_cents DESC, customer_name ASC) AS rnk
        FROM buyers
    )
    SELECT
        COUNT(*) AS line_count,
        COUNT(DISTINCT order_number) AS order_count,
        COUNT(DISTINCT customer_name) AS buyer_count,
        COALESCE(SUM(quantity_ordered), 0) AS units,
        COALESCE(SUM(sales_cents), 0) AS sales_cents,
        ROUND(COALESCE(SUM(sales_cents), 0) / 100.0, 2) AS sales_usd,
        ROUND(
            COALESCE((SELECT SUM(buyer_cents) FROM ranked WHERE rnk <= 5), 0)
            * 100.0 / NULLIF(COALESCE(SUM(sales_cents), 0), 0),
            2
        ) AS top5_buyer_share_pct
    FROM filtered
    """
    row = dict(conn.execute(summary_sql, params).fetchone())
    row["status_scope"] = status_scope
    row["country"] = country or "ALL"
    row["product_line"] = product_line or "ALL"
    row["exclude_partial_months"] = exclude_partial_months
    return row


def reset_reference_slice(conn: sqlite3.Connection) -> dict[str, object]:
    """Reset filters to the default unfiltered complete-month SQL reference view."""
    return run_filtered_slice(
        conn,
        status_scope="excl_cancelled",
        country=None,
        product_line=None,
        exclude_partial_months=False,
    )


def decomposition_to_row(res: DecompositionResult) -> dict[str, object]:
    """Serialize DecompositionResult into plain dict for CSV export."""
    return {
        "comparison": res.label,
        "period_0": res.period_0,
        "period_1": res.period_1,
        "matched_skus": res.matched_skus,
        "new_skus": res.new_skus,
        "dropped_skus": res.dropped_skus,
        "baseline_sales_usd": f"{res.baseline_sales_usd:.2f}",
        "current_sales_usd": f"{res.current_sales_usd:.2f}",
        "total_delta_usd": f"{res.total_delta_usd:.2f}",
        "matched_price_effect_usd": f"{res.matched_price_effect_usd:.2f}",
        "matched_volume_effect_usd": f"{res.matched_volume_effect_usd:.2f}",
        "assortment_new_usd": f"{res.assortment_new_usd:.2f}",
        "assortment_dropped_usd": f"{res.assortment_dropped_usd:.2f}",
        "csv_rounding_delta_usd": f"{res.csv_rounding_delta_usd:.2f}",
        "unexplained_residual_usd": f"{res.unexplained_residual_usd:.2f}",
    }


def generate_04b_outputs(
    csv_path: Path = DEFAULT_CSV_PATH,
    exports_dir: Path = REPO_ROOT / "exports",
    docs_dir: Path = REPO_ROOT / "docs",
) -> None:
    """Compute complete-period bridges, filtered Tableau cross-checks, and decision memo."""
    conn = build_04b_database(csv_path)
    try:
        periods = query_dicts(conn, "SELECT * FROM vw_complete_period_comparisons")
        tableau_rows = query_dicts(conn, "SELECT * FROM vw_tableau_baseline_crosscheck")

        decomps = [
            decompose_period_windows(
                conn, "2018 YTD vs 2019 YTD (Jan-May)", "2018-01", "2018-05", "2019-01", "2019-05"
            ),
            decompose_period_windows(
                conn, "2019 YTD vs 2020 YTD (Jan-May)", "2019-01", "2019-05", "2020-01", "2020-05"
            ),
            decompose_period_windows(
                conn,
                "Complete 11M: 2018 Jan-Nov vs 2019 Jan-Nov",
                "2018-01",
                "2018-11",
                "2019-01",
                "2019-11",
            ),
            decompose_period_windows(
                conn, "Peak Month YoY: 2018-11 vs 2019-11", "2018-11", "2018-11", "2019-11", "2019-11"
            ),
            decompose_period_windows(
                conn, "MoM Surge: 2019-10 vs 2019-11", "2019-10", "2019-10", "2019-11", "2019-11"
            ),
        ]
        for d in decomps:
            verify_decomposition_reconciles(d)

        decomp_rows = [decomposition_to_row(d) for d in decomps]
        export_csv(periods, exports_dir / "period_comparisons.csv")
        export_csv(decomp_rows, exports_dir / "sku_decomposition_summary.csv")
        export_csv(tableau_rows, exports_dir / "tableau_crosscheck_slices.csv")

        periods_md = "\n".join(
            f"| {r['period_label']} | {r['active_orders']} | {r['active_buyers']} | "
            f"${float(r['active_revenue_usd']):,.2f} | ${float(r['shipped_revenue_usd']):,.2f} | "
            f"${float(r['non_shipped_active_usd']):,.2f} | ${float(r['sales_per_order_usd']):,.2f} | "
            f"{float(r['top5_buyer_share_pct']):.2f}% |"
            for r in periods
        )

        decomp_md = "\n".join(
            f"| {d.label} | {d.matched_skus} / {d.new_skus} / {d.dropped_skus} | "
            f"${d.baseline_sales_usd:,.2f} -> ${d.current_sales_usd:,.2f} | "
            f"${d.total_delta_usd:+,.2f} | ${d.matched_price_effect_usd:+,.2f} | "
            f"${d.matched_volume_effect_usd:+,.2f} | ${d.assortment_new_usd + d.assortment_dropped_usd:+,.2f} | "
            f"${d.csv_rounding_delta_usd:+,.2f} | ${d.unexplained_residual_usd:.2f} |"
            for d in decomps
        )

        tableau_md = "\n".join(
            f"| {r['slice_name']} | {r['status_scope']} | {r['line_count']} | {r['order_count']} | "
            f"{r['units']:,} | ${float(r['sales_usd']):,.2f} |"
            for r in tableau_rows
        )

        bridge_md = f"""# Complete-Period Comparisons, SKU Decomposition & Tableau Cross-Check (`04B`)

Generated from [sql/02_period_decomposition_views.sql](../sql/02_period_decomposition_views.sql) and [src/decomposition.py](../src/decomposition.py) on `automobile.csv` (real source only; synthetic fixtures stay isolated under `tests/fixtures/`).

- **Additive Bennett (midpoint) identity:** `Delta Revenue = Matched Price + Matched Volume + Assortment New + Assortment Dropped + CSV Rounding Adjustment`
- **Partial-month rule (`R2`/`T3`):** Default period benchmarks exclude partial-window Decembers (`2018-12` `01..09`, `2019-12` `01..17`) and compare equal calendar spans (`Jan-May YTD` across 2018/2019/2020, `Jan-Nov` 11M, and `2018-11` vs `2019-11`).

## 1. Complete-Period Comparisons (Excl. Cancelled)

| Period | Orders | Buyers | Active Revenue | Realized Shipped | Non-Shipped Backlog | Sales / Order | Top-5 Share |
|---|---:|---:|---:|---:|---:|---:|---:|
{periods_md}

## 2. SKU Revenue Bridge (`Matched Price + Matched Volume + Assortment`)

| Comparison | SKUs (Match / New / Drop) | Revenue Bridge | Total Delta | Price Effect | Volume Effect | Net Assortment | CSV Rounding | Unexplained |
|---|---|---|---:|---:|---:|---:|---:|---:|
{decomp_md}

## 3. Filtered Tableau Screenshot vs. SQL Reconciliation (`auto_sales1.png`)

| Slice | Status Scope | Lines | Orders | Units | Sales |
|---|---|---:|---:|---:|---:|
{tableau_md}
"""
        (exports_dir / "SKU_DECOMPOSITION_AND_PERIODS.md").write_text(bridge_md, encoding="utf-8")

        memo_md = """# Decision Memo: Automobile Wholesale Trading & Fulfillment Review (`04B`)

**Prepared from:** `yuslama/automobile-sales-EDA` (`7ab3e764`, `automobile.csv`: `2,747` lines, `298` orders, `89` buyers, `2018-01-06` to `2020-05-31`).
**Baseline convention:** Commercial metrics below exclude `4` `Cancelled` orders (`$194,487.48`) unless noted, leaving **`2,687` active lines / `294` orders / `$9,565,734.23`**. Interactive `.twb`/`.twbx` filters and return/cost tables were unavailable locally; reference tables are SQL-verified offline.

## Executive Findings

1. **Observed peaks sit in November (`2018-11`, `2019-11`), not December — and remain observations:** Revenue surged in **November 2018 (`$1,029,837.66`, `28` orders)** and **November 2019 (`$1,058,699.29`, `32` orders)** before dropping sharply in truncated December windows (`2018-12`: `$236,444.58`, days `01..09`; `2019-12`: `$372,802.66`, days `01..17`). Earlier portfolio summaries read Tableau's right-adjacent quarterly axis ticks (`December 2018` / `December 2019` in `auto_sales1.png`) onto the tall November bars. Treating those two spikes strictly as **observations**: SKU decomposition shows `2019-11` (`+$28,861.63` YoY vs `2018-11`) only edged higher because **`7` new assortment SKUs (`+$56,347.01`) and price (`+$22,568.86`) offset a `-$50,054.24` matched-SKU volume decline**.
2. **2020 YTD active growth masks an unshipped backlog:** Complete `Jan-May 2020` active sales rose **`+39.65%` YoY (`$1,737,283.09` vs `$1,244,070.21`)** (driven `+$484,139.41` by volume), yet **realized `Shipped` YTD revenue rose only `+2.05%` (`$1,269,532.21` vs `$1,244,070.21`)**. Exactly **`$467,750.88` (`26.92%` of 2020 active YTD)** remains open (`In Process`, `On Hold`, `Disputed`, `Resolved`), led by May 2020 (`$239,246.84` unshipped).
3. **Concentration flips between anchor months and November surges:** `Euro Shopping Channel` (`$862,283.46`, `9.01%`) and `Mini Gifts Distributors Ltd.` (`$654,858.06`, `6.85%`) contribute `15.86%` of cumulative active revenue, while Top-5 buyer share runs **`55.92%`–`100.00%`** in non-peak months before broadening to **`30.42%`–`30.82%`** during November surges. Meanwhile, secondary markets **Norway (`$196.5K -> $110.9K -> $0` YTD20)**, **Singapore (`$165.7K -> $116.0K -> $6.8K`)**, **Philippines (`$78.1K -> $15.9K -> $0`)**, and **Australia (`-8.2%` FY19)** softened.

## Three Recommended Actions

| # | Decision / Action | Owner | Target Evidence & Trigger | Missing Data Needed Before Execution |
|---|---|---|---|---|
| 1 | **Audit the `$467,750.88` 2020 YTD unshipped backlog** (`In Process` `$144.7K`, `On Hold` `$152.7K`, `Disputed` `$72.2K`, `Resolved` `$98.1K`) before projecting Q2 growth or stocking inventory. | **Sales Operations & Credit Control Lead** | Reconcile each open 2020 order (`10401`–`10425`), separating credit blocks from warehouse delays; report realized Shipped conversion rate. | Warehouse dispatch timestamps, credit-hold reason codes, and formal return / credit-memo policy table. |
| 2 | **Investigate whether `2018-11` / `2019-11` demand surges (`+$505.8K` MoM in `2019-11`) reflect trade promotions or batch B2B ordering, alongside Nordic/APAC retention (`Norway`, `Singapore`, `Philippines`).** | **Regional Sales Leads (NA & EMEA/APAC)** | Check order timing and promo calendars with top distributors (`USA` `34.60%`, `Spain` `12.19%`, `France` `11.61%`) before changing Q4 inventory commitments; audit churn in `Norway`/`Philippines`. | Campaign/promotion calendar, distributor rebate terms, unit COGS (`PRICEEACH > MSRP` on `50.89%` of lines gives no margin view), and stock-on-hand ledger. |
| 3 | **Standardize BI period labels and status filters:** switch Tableau timeline axis from quarterly ticks to monthly bins, rename reported peaks from December to **November**, exclude `Cancelled` (`$194.5K`) from realized revenue, and mark partial months (`01..09`, `01..17`) explicitly. | **BI / Analytics Owner** | Re-publish dashboard with explicit status/partial-month controls matching SQL totals (`$9,565,734.23` active / `$9,019,093.94` shipped) and run a `3`-reader 2-minute comprehension test. | Source `.twb`/`.twbx` workbook and upstream extract cutoff logs explaining partial December dates. |
"""
        (docs_dir / "DECISION_MEMO.md").write_text(memo_md, encoding="utf-8")
    finally:
        conn.close()


if __name__ == "__main__":
    generate_04b_outputs()
    print("Generated 04B exports and docs/DECISION_MEMO.md successfully.")
