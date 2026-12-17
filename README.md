# Automobile Wholesale Sales — SQL Reconciliation, PVM Decomposition & EDA

![Python](https://img.shields.io/badge/Python-3.11%2B_(Stdlib)-3776AB?logo=python&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-SQLite3_Views-003B57?logo=sqlite&logoColor=white)
![BI](https://img.shields.io/badge/BI-Tableau_Public-E97627?logo=tableau&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-10%2F10_Passing-2E7D32)

Reproducible SQL and Python audit of a wholesale automobile order ledger (`automobile.csv`: `2,747` order lines, `298` distinct orders, `89` buyers, `2018-01-06` to `2020-05-31`). Reconciles historical notebook & Tableau Public views against integer-cent SQL staging views, exposes a quarterly axis-tick misread (`November` vs. `December` peaks), decomposes year-over-year revenue shifts into **Price / Volume / Mix (PVM)** and new-SKU effects, and separates realized `Shipped` sales from unshipped 2020 backlog.

---

## Executive Findings (SQL-Reconciled Baseline)

| Metric / Dimension | Historical View / Caveat | SQL-Reconciled Figure | Key Takeaway |
|---|---:|---:|---|
| **Dataset Scope** | `2,747` raw lines (`$9,760,221.71`) | **`2,687` active lines** (`294` active orders / `89` buyers) | Excludes `4` `Cancelled` orders (`$194,487.48`) from active trading totals (`$9,565,734.23`) |
| **Realized Fulfillment** | All-status sum conflates open backlog | **`$9,019,093.94` Shipped** | `2020 Jan–May` active sales grew **`+39.65%` YoY**, but `Shipped` grew only **`+2.05%` YoY** (`$467,750.88` unshipped backlog) |
| **Observed Revenue Peaks** | Misread as December from quarterly axis ticks | **Nov 2018 (`$1,029,837.66`)** & **Nov 2019 (`$1,058,699.29`)** | December windows are truncated (`2018-12` stops Dec 9; `2019-12` stops Dec 17) |
| **Nov 2019 YoY Decomposition** | Headline `+$28,861.63` YoY growth | **New SKUs `+$56,347.01` + Price `+$22,568.86`** vs. **Volume `-$50,054.24`** | Assortment expansion and pricing offset a matched-SKU volume decline |
| **Buyer Concentration** | Top-2 cumulative share `15.86%` | **Top-5 share: `55.92%–100.00%` (non-peak)** vs. **`30.42%–30.82%` (Nov surges)** | Anchor months rely heavily on top distributors; secondary markets (`Norway`, `Singapore`, `Philippines`) softened |

---

## Interactive Dashboards (Historical Reference)

- **Tableau Public — Overview & Trend:** [Automobile Sales Dashboard 1](https://public.tableau.com/shared/9YFGGWMBW?:display_count=n&:origin=viz_share_link)
- **Tableau Public — High-Value Buyers:** [Automobile High-Value Customers Dashboard](https://public.tableau.com/views/AutomobileHighValueCust/Dashboard3?:language=en-US&:sid=&:display_count=n&:origin=viz_share_link)
- **Notebook Preview:** [automobile_sales.ipynb](automobile_sales.ipynb)

> **Reconciliation Note:** The historical Tableau dashboards display quarterly December axis ticks adjacent to November revenue peaks and aggregate across order statuses. See [docs/DECISION_MEMO.md](docs/DECISION_MEMO.md) and [exports/REFERENCE_TABLES.md](exports/REFERENCE_TABLES.md) for the reconciled monthly tables and status splits.

---

## Pipeline Architecture

```mermaid
flowchart LR
  CSV["automobile.csv<br/>(2,747 raw lines)"] --> SQL1["sql/01_staging_and_views.sql<br/>(Integer-Cent Staging & Status Views)"]
  SQL1 --> PROF["src/profile_source.py<br/>(docs/SOURCE_PROFILE.md + Core CSVs)"]
  SQL1 --> SQL2["sql/02_period_decomposition_views.sql<br/>(Matched-SKU PVM & Period Bridges)"]
  SQL2 --> DEC["src/decomposition.py<br/>(docs/DECISION_MEMO.md + Decomposition CSVs)"]
  PROF --> TESTS["tests/test_pipeline.py &<br/>tests/test_decomposition.py (10/10)"]
  DEC --> TESTS
```

---

## Repository Structure

```text
automobile-sales-EDA/
├── automobile.csv                           # Source wholesale order-line ledger (2,747 rows)
├── automobile_sales.ipynb                   # Original exploratory notebook (preserved unchanged)
├── sql/
│   ├── 01_staging_and_views.sql             # Staging, active vs. shipped views & join-fanout checks
│   └── 02_period_decomposition_views.sql    # YoY & MoM matched-SKU PVM and new/dropped SKU views
├── src/
│   ├── pipeline.py                          # SQLite loader, query runner & CSV export helpers
│   ├── profile_source.py                    # Generates docs/SOURCE_PROFILE.md & core reference CSVs
│   └── decomposition.py                     # Generates docs/DECISION_MEMO.md & PVM bridge exports
├── docs/
│   ├── SOURCE_PROFILE.md                    # Data quality profile, status splits & partial-month flags
│   └── DECISION_MEMO.md                     # Executive trading review & 3 prioritized action items
├── exports/                                 # Reproducible SQL-verified CSV & Markdown tables
│   ├── REFERENCE_TABLES.md
│   ├── SKU_DECOMPOSITION_AND_PERIODS.md
│   ├── monthly_kpis_excl_cancelled.csv
│   ├── monthly_reconciliation_all_statuses.csv
│   ├── period_comparisons.csv
│   ├── sku_decomposition_summary.csv
│   ├── status_breakdown.csv
│   ├── country_totals_excl_cancelled.csv
│   ├── product_line_breakdown.csv
│   ├── tableau_crosscheck_slices.csv
│   └── top_buyers_excl_cancelled.csv
└── tests/
    ├── fixtures/                            # Synthetic tiny_orders.csv & tiny_decomposition.csv
    ├── test_pipeline.py                     # Staging totals, cancelled exclusion & fanout tests
    └── test_decomposition.py                # Exact PVM identity & period reconciliation tests
```

---

## Quickstart & Reproducibility

Zero third-party packages required—runs on **Python 3.11+ standard library (`sqlite3`, `csv`, `unittest`)**:

```bash
# 1. Run all unit & reconciliation tests (10/10 passing)
python3 -m unittest discover -s tests -v

# 2. Regenerate source profile and core SQL reference tables
PYTHONPATH=. python3 src/profile_source.py

# 3. Regenerate matched-SKU PVM decompositions and Decision Memo
PYTHONPATH=. python3 src/decomposition.py
```

---

## Scope & Limitations

- **No margin, promo, or stock inference:** `automobile.csv` contains no unit COGS (`PRICEEACH > MSRP` on `50.89%` of lines), promotion calendars, credit-hold reason codes, or warehouse inventory ledgers. Profitability, promotional lift, and stock-demand claims are explicitly withheld.
- **Truncated December periods:** Both `2018-12` (`Dec 1–9`) and `2019-12` (`Dec 1–17`) end mid-month without upstream extract cutoff logs; November spikes are reported strictly as observed trading peaks rather than proven seasonal patterns.
- **Offline SQL verification:** Source `.twb`/`.twbx` files are not bundled locally; Tableau alignment is cross-checked via [exports/tableau_crosscheck_slices.csv](exports/tableau_crosscheck_slices.csv).
