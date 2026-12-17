# Complete-Period Comparisons, SKU Decomposition & Tableau Cross-Check (`04B`)

Generated from [sql/02_period_decomposition_views.sql](../sql/02_period_decomposition_views.sql) and [src/decomposition.py](../src/decomposition.py) on `automobile.csv` (real source only; synthetic fixtures stay isolated under `tests/fixtures/`).

- **Additive Bennett (midpoint) identity:** `Delta Revenue = Matched Price + Matched Volume + Assortment New + Assortment Dropped + CSV Rounding Adjustment`
- **Partial-month rule (`R2`/`T3`):** Default period benchmarks exclude partial-window Decembers (`2018-12` `01..09`, `2019-12` `01..17`) and compare equal calendar spans (`Jan-May YTD` across 2018/2019/2020, `Jan-Nov` 11M, and `2018-11` vs `2019-11`).

## 1. Complete-Period Comparisons (Excl. Cancelled)

| Period | Orders | Buyers | Active Revenue | Realized Shipped | Non-Shipped Backlog | Sales / Order | Top-5 Share |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2018 Jan-Nov (Excl. Partial Dec 01..09) | 92 | 62 | $3,067,858.56 | $3,039,307.97 | $28,550.59 | $33,346.29 | 22.88% |
| 2019 Jan-Nov (Excl. Partial Dec 01..17) | 128 | 78 | $4,151,345.34 | $4,101,006.52 | $50,338.82 | $32,432.39 | 18.80% |
| November 2018 Peak Month | 28 | 27 | $1,029,837.66 | $1,029,837.66 | $0.00 | $36,779.92 | 30.42% |
| November 2019 Peak Month | 32 | 29 | $1,058,699.29 | $1,008,360.47 | $50,338.82 | $33,084.35 | 30.82% |
| 2018 Jan-May YTD (Complete 5M) | 26 | 25 | $820,681.77 | $820,681.77 | $0.00 | $31,564.68 | 35.52% |
| 2019 Jan-May YTD (Complete 5M) | 41 | 33 | $1,244,070.21 | $1,244,070.21 | $0.00 | $30,343.18 | 37.81% |
| 2020 Jan-May YTD (Complete 5M) | 57 | 39 | $1,737,283.09 | $1,269,532.21 | $467,750.88 | $30,478.65 | 46.27% |

## 2. SKU Revenue Bridge (`Matched Price + Matched Volume + Assortment`)

| Comparison | SKUs (Match / New / Drop) | Revenue Bridge | Total Delta | Price Effect | Volume Effect | Net Assortment | CSV Rounding | Unexplained |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 2018 YTD vs 2019 YTD (Jan-May) | 109 / 0 / 0 | $820,681.77 -> $1,244,070.21 | $+423,388.44 | $+14,864.00 | $+408,524.44 | $+0.00 | $+0.00 | $0.00 |
| 2019 YTD vs 2020 YTD (Jan-May) | 109 / 0 / 0 | $1,244,070.21 -> $1,737,283.09 | $+493,212.88 | $+9,073.57 | $+484,139.41 | $+0.00 | $-0.10 | $0.00 |
| Complete 11M: 2018 Jan-Nov vs 2019 Jan-Nov | 109 / 0 / 0 | $3,067,858.56 -> $4,151,345.34 | $+1,083,486.78 | $-4,054.47 | $+1,087,541.21 | $+0.00 | $+0.04 | $0.00 |
| Peak Month YoY: 2018-11 vs 2019-11 | 102 / 7 / 0 | $1,029,837.66 -> $1,058,699.29 | $+28,861.63 | $+22,568.86 | $-50,054.24 | $+56,347.01 | $+0.00 | $0.00 |
| MoM Surge: 2019-10 vs 2019-11 | 109 / 0 / 0 | $552,924.25 -> $1,058,699.29 | $+505,775.04 | $+10,411.74 | $+495,363.34 | $+0.00 | $-0.04 | $0.00 |

## 3. Filtered Tableau Screenshot vs. SQL Reconciliation (`auto_sales1.png`)

| Slice | Status Scope | Lines | Orders | Units | Sales |
|---|---|---:|---:|---:|---:|
| Portfolio Overview (All Statuses = Tableau Screenshot) | ALL | 2747 | 298 | 96,428 | $9,760,221.71 |
| Portfolio Overview (Excl. Cancelled = SQL Primary) | EXCL_CANCELLED | 2687 | 294 | 94,390 | $9,565,734.23 |
| Portfolio Overview (Shipped Only) | SHIPPED_ONLY | 2541 | 277 | 88,764 | $9,019,093.94 |
| Treemap Reference: Classic Cars (All Statuses) | ALL | 949 | 193 | 33,373 | $3,842,868.54 |
| Country Reference: USA (All Statuses) | ALL | 928 | 103 | 33,020 | $3,355,575.69 |
| Country Reference: USA (Excl. Cancelled) | EXCL_CANCELLED | 914 | 102 | 32,566 | $3,310,218.03 |
| Country + Product Reference: USA + Classic Cars (Excl. Cancelled) | EXCL_CANCELLED | 310 | 64 | 10,986 | $1,264,980.70 |
