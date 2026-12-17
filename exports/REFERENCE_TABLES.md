# Offline SQL Reference Tables (`automobile.csv`, Excluding Cancelled Orders)

Generated from [sql/01_staging_and_views.sql](../sql/01_staging_and_views.sql) against `automobile.csv` (`2747` raw rows; `2687` active lines across `294` distinct orders totaling `$9,565,734.23`).
Synthetic tiny-fixture test values stay strictly separate inside `tests/fixtures/tiny_orders.csv`.

## 1. Monthly KPI Spine (`vw_monthly_kpis`, Excl. Cancelled)

| Month | Active Orders | Active Lines | Buyers | Active Revenue | Sales / Order | Top-5 Buyer Share | MoM Growth % | Growth Status | Day Window | Cancelled Orders (Sales) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| 2018-01 | 5 | 39 | 5 | $129,753.60 | $25,950.72 | 100.00% | Unavailable | NO_PRIOR_MONTH | ACTIVE_MONTH (06..31) | 0 ($0.00) |
| 2018-02 | 3 | 41 | 3 | $140,836.19 | $46,945.40 | 100.00% | 8.54% | COMPARABLE | ACTIVE_MONTH (11..24) | 0 ($0.00) |
| 2018-03 | 5 | 44 | 5 | $155,809.32 | $31,161.86 | 100.00% | 10.63% | COMPARABLE | ACTIVE_MONTH (03..26) | 0 ($0.00) |
| 2018-04 | 7 | 58 | 7 | $201,609.55 | $28,801.36 | 97.06% | 29.40% | COMPARABLE | ACTIVE_MONTH (01..29) | 0 ($0.00) |
| 2018-05 | 6 | 58 | 6 | $192,673.11 | $32,112.18 | 94.95% | -4.43% | COMPARABLE | ACTIVE_MONTH (07..28) | 0 ($0.00) |
| 2018-06 | 6 | 46 | 5 | $168,082.56 | $28,013.76 | 100.00% | -12.76% | COMPARABLE | ACTIVE_MONTH (03..27) | 0 ($0.00) |
| 2018-07 | 6 | 50 | 6 | $187,731.88 | $31,288.65 | 91.93% | 11.69% | COMPARABLE | ACTIVE_MONTH (01..24) | 0 ($0.00) |
| 2018-08 | 5 | 58 | 5 | $197,809.30 | $39,561.86 | 100.00% | 5.37% | COMPARABLE | ACTIVE_MONTH (01..25) | 0 ($0.00) |
| 2018-09 | 8 | 76 | 8 | $263,973.36 | $32,996.67 | 80.17% | 33.45% | COMPARABLE | ACTIVE_MONTH (03..28) | 0 ($0.00) |
| 2018-10 | 13 | 108 | 13 | $399,742.03 | $30,749.39 | 66.94% | 51.43% | COMPARABLE | ACTIVE_MONTH (02..28) | 1 ($48,710.92) |
| 2018-11 | 28 | 296 | 27 | $1,029,837.66 | $36,779.92 | 30.42% | 157.63% | COMPARABLE | ACTIVE_MONTH (04..27) | 0 ($0.00) |
| 2018-12 | 6 | 63 | 5 | $236,444.58 | $39,407.43 | 100.00% | -77.04% | COMPARABLE | PARTIAL_MONTH_WINDOW (01..09) | 0 ($0.00) |
| 2019-01 | 7 | 83 | 7 | $292,688.10 | $41,812.59 | 88.56% | 23.79% | COMPARABLE | ACTIVE_MONTH (02..29) | 0 ($0.00) |
| 2019-02 | 10 | 86 | 9 | $311,419.53 | $31,141.95 | 80.46% | 6.40% | COMPARABLE | ACTIVE_MONTH (02..26) | 0 ($0.00) |
| 2019-03 | 7 | 56 | 7 | $205,733.73 | $29,390.53 | 88.31% | -33.94% | COMPARABLE | ACTIVE_MONTH (02..29) | 0 ($0.00) |
| 2019-04 | 10 | 64 | 10 | $206,148.12 | $20,614.81 | 75.24% | 0.20% | COMPARABLE | ACTIVE_MONTH (02..29) | 0 ($0.00) |
| 2019-05 | 7 | 60 | 7 | $228,080.73 | $32,582.96 | 81.45% | 10.64% | COMPARABLE | ACTIVE_MONTH (04..26) | 1 ($45,357.66) |
| 2019-06 | 8 | 55 | 8 | $186,255.32 | $23,281.92 | 85.88% | -18.34% | COMPARABLE | ACTIVE_MONTH (04..30) | 2 ($100,418.90) |
| 2019-07 | 10 | 91 | 10 | $327,144.09 | $32,714.41 | 74.16% | 75.64% | COMPARABLE | ACTIVE_MONTH (02..23) | 0 ($0.00) |
| 2019-08 | 12 | 133 | 12 | $461,501.27 | $38,458.44 | 60.13% | 41.07% | COMPARABLE | ACTIVE_MONTH (02..30) | 0 ($0.00) |
| 2019-09 | 12 | 95 | 12 | $320,750.91 | $26,729.24 | 67.78% | -30.50% | COMPARABLE | ACTIVE_MONTH (01..30) | 0 ($0.00) |
| 2019-10 | 13 | 159 | 13 | $552,924.25 | $42,532.63 | 55.92% | 72.38% | COMPARABLE | ACTIVE_MONTH (06..29) | 0 ($0.00) |
| 2019-11 | 32 | 293 | 29 | $1,058,699.29 | $33,084.35 | 30.82% | 91.47% | COMPARABLE | ACTIVE_MONTH (01..29) | 0 ($0.00) |
| 2019-12 | 11 | 110 | 9 | $372,802.66 | $33,891.15 | 77.25% | -64.79% | COMPARABLE | PARTIAL_MONTH_WINDOW (01..17) | 0 ($0.00) |
| 2020-01 | 12 | 99 | 11 | $339,543.42 | $28,295.28 | 69.13% | -8.92% | COMPARABLE | ACTIVE_MONTH (05..31) | 0 ($0.00) |
| 2020-02 | 10 | 84 | 6 | $303,982.56 | $30,398.26 | 98.69% | -10.47% | COMPARABLE | ACTIVE_MONTH (02..28) | 0 ($0.00) |
| 2020-03 | 12 | 106 | 10 | $374,262.76 | $31,188.56 | 78.62% | 23.12% | COMPARABLE | ACTIVE_MONTH (01..30) | 0 ($0.00) |
| 2020-04 | 9 | 56 | 8 | $261,633.29 | $29,070.37 | 93.42% | -30.09% | COMPARABLE | ACTIVE_MONTH (01..23) | 0 ($0.00) |
| 2020-05 | 14 | 120 | 12 | $457,861.06 | $32,704.36 | 68.75% | 75.00% | COMPARABLE | ACTIVE_MONTH (01..31) | 0 ($0.00) |

## 2. Top 10 Countries (`vw_country_totals_excl_cancelled`)

| Country | Active Lines | Active Orders | Buyers | Units | Active Revenue | Share |
|---|---:|---:|---:|---:|---:|---:|
| USA | 914 | 102 | 32 | 32,566 | $3,310,218.03 | 34.60% |
| Spain | 326 | 35 | 5 | 11,824 | $1,165,676.27 | 12.19% |
| France | 314 | 37 | 12 | 11,090 | $1,110,916.52 | 11.61% |
| Australia | 185 | 19 | 5 | 6,246 | $630,623.10 | 6.59% |
| UK | 130 | 12 | 5 | 4,584 | $428,472.21 | 4.48% |
| Italy | 113 | 8 | 3 | 3,773 | $374,674.31 | 3.92% |
| Finland | 92 | 9 | 3 | 3,192 | $329,581.91 | 3.45% |
| Norway | 85 | 9 | 3 | 2,842 | $307,463.70 | 3.21% |
| Singapore | 79 | 9 | 2 | 2,760 | $288,488.41 | 3.02% |
| Denmark | 63 | 7 | 2 | 2,197 | $245,637.15 | 2.57% |

## 3. Top 10 Buyers (`vw_stg_order_lines` Active Filter)

| Buyer | Country | Active Orders | Active Lines | Active Revenue | Share |
|---|---|---:|---:|---:|---:|
| Euro Shopping Channel | Spain | 25 | 243 | $862,283.46 | 9.01% |
| Mini Gifts Distributors Ltd. | USA | 17 | 180 | $654,858.06 | 6.85% |
| Australian Collectors, Co. | Australia | 5 | 55 | $200,995.41 | 2.10% |
| Muscle Machine Inc | USA | 4 | 48 | $197,736.94 | 2.07% |
| La Rochelle Gifts | France | 4 | 53 | $180,124.90 | 1.88% |
| Dragon Souveniers, Ltd. | Singapore | 5 | 43 | $172,989.68 | 1.81% |
| The Sharp Gifts Warehouse | USA | 4 | 40 | $160,010.27 | 1.67% |
| AV Stores, Co. | UK | 3 | 51 | $157,807.81 | 1.65% |
| Anna's Decorations, Ltd | Australia | 4 | 46 | $153,996.13 | 1.61% |
| Souveniers And Things Co. | Australia | 4 | 46 | $151,570.98 | 1.58% |
