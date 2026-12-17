# Source Profile & Reconciliation Audit (`automobile.csv`)

## 1. File Provenance & Schema Checksum

- **Source file:** `automobile.csv` (`yuslama/automobile-sales-EDA` @ `7ab3e764`)
- **SHA-256:** `5f8077f206253c5f33ef4cceda289219f4cf254bcc1e3a589f2cea374358eb99`
- **Rows / Columns:** `2747` rows x `20` columns
- **Null / blank fields:** `0` (`0` nulls across all 20 columns)
- **Date range (`ORDERDATE`, parsed strictly `DD/MM/YYYY`):** `2018-01-06` to `2020-05-31` (`29` calendar months)
- **Currency & status assumption:** Raw file carries USD numeric values (`SALES`, `PRICEEACH`, `MSRP`) without a `CURRENCY` column; return/credit-memo codes are absent beyond the 6 `STATUS` categories (`Shipped`, `Resolved`, `In Process`, `On Hold`, `Cancelled`, `Disputed`).

## 2. Line Grain & Functional Dependencies

- **Primary line grain:** `(ORDERNUMBER, ORDERLINENUMBER)` — `0` duplicates across `2747` rows (`0` duplicate `(ORDERNUMBER, PRODUCTCODE)` pairs).
- **Order header grain (`vw_order_grain`):** `298` distinct `ORDERNUMBER` values (`0` orders have conflicting buyer, date, or status).
- **Dimension integrity:** `89` unique `CUSTOMERNAME` values (`0` location conflicts per buyer), `19` countries, `109` `PRODUCTCODE`s, `7` `PRODUCTLINE`s.
- **Duplicate-join trap verified:** `PHONE` has only `88` distinct values across `89` buyers (`1` shared phone collision linking two buyers). Naive join on `PHONE` fans out rows from `2747` to `2798` lines (`$9,944,880.07` vs true `$9,760,221.71`); joining strictly on `customer_name` (`vw_customer_dim_dedup`) preserves `2747` lines.

## 3. Count & Status Reconciliation (`2,747` lines / `298` orders / `89` buyers)

- `2,747` lines, `298` distinct orders, `89` buyers, and `$9,760,221.71` represent **all 6 statuses combined** (including `Cancelled`, `On Hold`, `Disputed`, `In Process`, and `Resolved`).
- Excluding `Cancelled` (`4` orders / `60` lines / `$194,487.48`) yields **`2687` active lines**, **`294` active orders**, and **`$9,565,734.23` active sales**.
- Strictly `Shipped` orders account for **`2,541` lines** and **`277` orders** (`$9,019,093.94`).

| Status | Lines | Distinct Orders | Distinct Buyers | Reported Sales | Qty x Price | Diff |
|---|---:|---:|---:|---:|---:|---:|
| Shipped | 2541 | 277 | 89 | $9,019,093.94 | $9,019,094.00 | $-0.06 |
| Cancelled | 60 | 4 | 4 | $194,487.48 | $194,487.48 | $0.00 |
| Resolved | 47 | 4 | 4 | $150,718.28 | $150,718.28 | $0.00 |
| On Hold | 44 | 4 | 4 | $178,979.19 | $178,979.19 | $0.00 |
| In Process | 41 | 6 | 6 | $144,729.96 | $144,729.96 | $0.00 |
| Disputed | 14 | 3 | 3 | $72,212.86 | $72,212.86 | $0.00 |

## 4. Discrepancies Found vs. Historical Portfolio & Notebook Assumptions

1. **Peak-month discrepancy (newly reproduced vs. historical Tableau read-off):**
   - Exact monthly aggregation of `automobile.csv` confirms annual revenue peaks in **November 2018 (`2018-11`: `$1,029,837.66`, `28` orders)** and **November 2019 (`2019-11`: `$1,058,699.29`, `32` orders; `$1,008,360.47` excluding On Hold + `$24,078.61` Resolved / `$1,058,699.29` excl. Cancelled)**.
   - By contrast, `2018-12` (`$236,444.58`, `6` orders, `days 01..09`) and `2019-12` (`$372,802.66`, `11` orders, `days 01..17`) drop sharply and end mid-month. The historical Tableau dashboard screenshot plotted continuous quarterly axis labels (`December 2018`, `December 2019`) directly right of the tall November bars, leading downstream portfolio summaries to mislabel the November peaks as December.
   - Even `automobile_sales.ipynb` Cell 41 wrote *"October and November"* in its text summary while Cell 34 used every-4-month ticks; the verified monthly table shows **November** exceeded October (`$448,452.95` in `2018-10`, `$552,924.25` in `2019-10`) by more than `1.9x` in both years.
2. **`SALES` vs. `QUANTITYORDERED * PRICEEACH` discrepancy:**
   - `2742` of `2747` rows match `QUANTITYORDERED * PRICEEACH` to `$0.00`.
   - The remaining `5` rows differ by `$0.02`–`$0.04` because source CSV values `>= $10,000` were formatted to 5 significant digits (one decimal place, e.g. `10172.68 -> 10172.7`):

| Order | Line | Qty | Price Each | Qty x Price | CSV Reported Sales | Diff |
|---|---:|---:|---:|---:|---:|---:|
| 10304 | 6 | 47 | $216.44 | $10172.68 | $10172.7 | $+0.02 |
| 10312 | 3 | 48 | $242.16 | $11623.68 | $11623.7 | $+0.02 |
| 10405 | 3 | 76 | $154.47 | $11739.72 | $11739.7 | $-0.02 |
| 10375 | 2 | 43 | $233.48 | $10039.64 | $10039.6 | $-0.04 |
| 10388 | 2 | 46 | $218.84 | $10066.64 | $10066.6 | $-0.04 |

3. **Realized selling price above `MSRP`:** `1398` / `2747` rows (`50.89%`) record `PRICEEACH > MSRP`; CSV contains no discount or cost columns.
4. **Partial month windows:** Dataset spans `2018-01-06` (`day 06`) to `2020-05-31`, with early month-end cutoffs in `2018-12` (`days 01..09`), `2019-12` (`days 01..17`), and `2020-04` (`days 01..23`), plus high non-shipped backlog in `2020-05` (`$239,246.84` of `$457,861.06` in `On Hold` / `Disputed` / `In Process`).
