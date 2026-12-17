"""04B tests: complete periods, matched-SKU Price/Volume + Assortment decomposition, filtered Tableau parity, and failure cases."""

from __future__ import annotations

import sys
import unittest
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from decomposition import (  # noqa: E402
    build_04b_database,
    decompose_period_windows,
    naive_inner_join_omitting_assortment,
    reset_reference_slice,
    run_filtered_slice,
    verify_decomposition_reconciles,
)
from pipeline import DEFAULT_CSV_PATH, query_dicts  # noqa: E402

TINY_DECOMP_CSV = REPO_ROOT / "tests" / "fixtures" / "tiny_decomposition.csv"


class AutomobileDecompositionTests(unittest.TestCase):
    def test_tiny_fixture_partial_month_exclusion_filter_parity_and_reset_t3(self) -> None:
        conn = build_04b_database(TINY_DECOMP_CSV)
        try:
            monthly = {r["year_month"]: r for r in query_dicts(conn, "SELECT * FROM vw_monthly_kpis")}
            self.assertEqual(monthly["2024-01"]["coverage_flag"], "ACTIVE_MONTH")
            self.assertEqual(monthly["2024-02"]["coverage_flag"], "ACTIVE_MONTH")
            self.assertEqual(monthly["2024-03"]["coverage_flag"], "PARTIAL_MONTH_WINDOW")

            # Default filtered view excludes partial month 2024-03 ($999) and Cancelled ($500)
            active_complete = run_filtered_slice(
                conn, status_scope="excl_cancelled", exclude_partial_months=True
            )
            self.assertEqual(active_complete["line_count"], 4)
            self.assertEqual(active_complete["order_count"], 4)
            self.assertEqual(active_complete["sales_usd"], 1280.00)

            # Reset restores full unfiltered Excl. Cancelled baseline (including 2024-03 = +$999)
            restored = reset_reference_slice(conn)
            self.assertEqual(restored["line_count"], 5)
            self.assertEqual(restored["sales_usd"], 2279.00)

            # Filtered product line slice matches exact SQL
            cc = run_filtered_slice(
                conn, status_scope="excl_cancelled", product_line="Classic Cars", exclude_partial_months=True
            )
            self.assertEqual(cc["line_count"], 2)
            self.assertEqual(cc["sales_usd"], 680.00)
        finally:
            conn.close()

    def test_tiny_fixture_pvm_assortment_reconciliation_t4(self) -> None:
        conn = build_04b_database(TINY_DECOMP_CSV)
        try:
            # 2024-01 active ($200 + $300 = $500; $500 cancelled excluded) -> 2024-02 active ($480 + $300 = $780)
            res = decompose_period_windows(
                conn,
                "Tiny Fixture Jan -> Feb",
                "2024-01",
                "2024-01",
                "2024-02",
                "2024-02",
                exclude_partial_months=True,
            )
            verify_decomposition_reconciles(res)
            self.assertEqual(res.matched_skus, 1)
            self.assertEqual(res.new_skus, 1)
            self.assertEqual(res.dropped_skus, 1)
            self.assertEqual(res.baseline_sales_usd, Decimal("500.00"))
            self.assertEqual(res.current_sales_usd, Decimal("780.00"))
            self.assertEqual(res.total_delta_usd, Decimal("280.00"))
            # SKU_MATCH: Q0=2, P0=$100 -> Q1=4, P1=$120 => Price = +$20 * 3 = +$60; Vol = +2 * $110 = +$220
            self.assertEqual(res.matched_price_effect_usd, Decimal("60.00"))
            self.assertEqual(res.matched_volume_effect_usd, Decimal("220.00"))
            self.assertEqual(res.assortment_new_usd, Decimal("300.00"))
            self.assertEqual(res.assortment_dropped_usd, Decimal("-300.00"))
            self.assertEqual(res.unexplained_residual_usd, Decimal("0.00"))
        finally:
            conn.close()

    def test_failure_omitting_assortment_breaks_reconciliation(self) -> None:
        conn = build_04b_database(DEFAULT_CSV_PATH)
        try:
            # In real data 2018-11 -> 2019-11 has 7 new SKUs (+$56,347.01).
            # Omitting assortment via naive INNER JOIN leaves an exact +$56,347.01 unexplained residual.
            broken = naive_inner_join_omitting_assortment(
                conn, "Peak Nov YoY", "2018-11", "2018-11", "2019-11", "2019-11"
            )
            self.assertEqual(broken.unexplained_residual_usd, Decimal("56347.01"))
            with self.assertRaisesRegex(ValueError, "Decomposition failed reconciliation"):
                verify_decomposition_reconciles(broken)
        finally:
            conn.close()

    def test_failure_partial_month_inclusion_distorts_period_comparison(self) -> None:
        conn = build_04b_database(TINY_DECOMP_CSV)
        try:
            # If Feb-Mar is compared WITH partial 2024-03 vs excluded, 2024-03 adds +$999.00 active sales.
            with_partial = run_filtered_slice(conn, exclude_partial_months=False)
            complete_only = run_filtered_slice(conn, exclude_partial_months=True)
            self.assertEqual(
                Decimal(str(with_partial["sales_usd"])) - Decimal(str(complete_only["sales_usd"])),
                Decimal("999.00"),
            )
        finally:
            conn.close()

    def test_real_source_periods_sql_bridge_and_tableau_crosscheck(self) -> None:
        conn = build_04b_database(DEFAULT_CSV_PATH)
        try:
            # 1. Pure SQL view for Nov Peak YoY reconciles to $0.00 unexplained residual
            nov_sql = query_dicts(conn, "SELECT * FROM vw_nov_peak_sku_bridge_sql")[0]
            self.assertEqual(nov_sql["matched_sku_count"], 102)
            self.assertEqual(nov_sql["new_sku_count"], 7)
            self.assertEqual(nov_sql["dropped_sku_count"], 0)
            self.assertEqual(nov_sql["total_delta_usd"], 28861.63)
            self.assertEqual(nov_sql["matched_price_effect_usd"], 22568.86)
            self.assertEqual(nov_sql["matched_volume_effect_usd"], -50054.24)
            self.assertEqual(nov_sql["assortment_new_usd"], 56347.01)
            self.assertEqual(nov_sql["unexplained_residual_usd"], 0.0)

            # Python engine matches SQL view identically
            nov_py = decompose_period_windows(
                conn, "Peak Nov YoY", "2018-11", "2018-11", "2019-11", "2019-11"
            )
            verify_decomposition_reconciles(nov_py)
            self.assertEqual(float(nov_py.total_delta_usd), nov_sql["total_delta_usd"])
            self.assertEqual(float(nov_py.matched_price_effect_usd), nov_sql["matched_price_effect_usd"])
            self.assertEqual(float(nov_py.matched_volume_effect_usd), nov_sql["matched_volume_effect_usd"])
            self.assertEqual(float(nov_py.assortment_new_usd), nov_sql["assortment_new_usd"])

            # 2. Complete YTD Jan-May & Jan-Nov SQL comparisons
            periods = {r["period_key"]: r for r in query_dicts(conn, "SELECT * FROM vw_complete_period_comparisons")}
            self.assertEqual(periods["YTD_2018_01_05"]["active_revenue_usd"], 820681.77)
            self.assertEqual(periods["YTD_2019_01_05"]["active_revenue_usd"], 1244070.21)
            self.assertEqual(periods["YTD_2020_01_05"]["active_revenue_usd"], 1737283.09)
            self.assertEqual(periods["YTD_2020_01_05"]["shipped_revenue_usd"], 1269532.21)
            self.assertEqual(periods["YTD_2020_01_05"]["non_shipped_active_usd"], 467750.88)
            self.assertEqual(periods["JAN_NOV_2018"]["active_revenue_usd"], 3067858.56)
            self.assertEqual(periods["JAN_NOV_2019"]["active_revenue_usd"], 4151345.34)

            # 3. Complete 2018->2019 & 2019->2020 YTD Python decompositions match complete periods exactly
            ytd_18_19 = decompose_period_windows(
                conn, "YTD 18->19", "2018-01", "2018-05", "2019-01", "2019-05"
            )
            verify_decomposition_reconciles(ytd_18_19)
            self.assertEqual(ytd_18_19.baseline_sales_usd, Decimal("820681.77"))
            self.assertEqual(ytd_18_19.total_delta_usd, Decimal("423388.44"))
            ytd_19_20 = decompose_period_windows(
                conn, "YTD 19->20", "2019-01", "2019-05", "2020-01", "2020-05"
            )
            verify_decomposition_reconciles(ytd_19_20)
            self.assertEqual(ytd_19_20.total_delta_usd, Decimal("493212.88"))
            self.assertEqual(ytd_19_20.csv_rounding_delta_usd, Decimal("-0.10"))

            # 4. Filtered Tableau baseline & USA / Classic Cars cross-check + reset
            tb = {r["slice_name"]: r for r in query_dicts(conn, "SELECT * FROM vw_tableau_baseline_crosscheck")}
            self.assertEqual(tb["Portfolio Overview (All Statuses = Tableau Screenshot)"]["sales_usd"], 9760221.71)
            self.assertEqual(tb["Treemap Reference: Classic Cars (All Statuses)"]["units"], 33373)
            self.assertEqual(tb["Country Reference: USA (Excl. Cancelled)"]["sales_usd"], 3310218.03)

            usa_cc = run_filtered_slice(
                conn,
                status_scope="excl_cancelled",
                country="USA",
                product_line="Classic Cars",
                exclude_partial_months=False,
            )
            self.assertEqual(
                usa_cc["sales_usd"],
                tb["Country + Product Reference: USA + Classic Cars (Excl. Cancelled)"]["sales_usd"],
            )
            restored_real = reset_reference_slice(conn)
            self.assertEqual(restored_real["sales_usd"], 9565734.23)
            self.assertEqual(restored_real["order_count"], 294)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
