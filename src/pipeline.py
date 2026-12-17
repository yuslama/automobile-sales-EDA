"""SQL staging, grain reconciliation, and monthly reference exports for automobile-sales-EDA."""

from __future__ import annotations

import csv
import hashlib
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SQL_PATH = REPO_ROOT / "sql" / "01_staging_and_views.sql"
DEFAULT_CSV_PATH = REPO_ROOT / "automobile.csv"

REQUIRED_COLUMNS = (
    "ORDERNUMBER",
    "QUANTITYORDERED",
    "PRICEEACH",
    "ORDERLINENUMBER",
    "SALES",
    "ORDERDATE",
    "DAYS_SINCE_LASTORDER",
    "STATUS",
    "PRODUCTLINE",
    "MSRP",
    "PRODUCTCODE",
    "CUSTOMERNAME",
    "PHONE",
    "ADDRESSLINE1",
    "CITY",
    "POSTALCODE",
    "COUNTRY",
    "CONTACTLASTNAME",
    "CONTACTFIRSTNAME",
    "DEALSIZE",
)


def parse_cents(raw_value: str, field_name: str, row_num: int) -> int:
    """Convert a decimal currency string into exact integer cents."""
    cleaned = raw_value.strip()
    if not cleaned:
        raise ValueError(f"Row {row_num}: blank decimal field '{field_name}'")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Row {row_num}: invalid decimal '{cleaned}' in '{field_name}'") from exc
    if dec < 0:
        raise ValueError(f"Row {row_num}: negative value '{cleaned}' in '{field_name}'")
    return int((dec * 100).to_integral_exact()) if dec == dec.quantize(Decimal("0.01")) else int(round(dec * 100))


def parse_dayfirst_date(raw_date: str, row_num: int) -> str:
    """Parse DD/MM/YYYY date strings strictly into ISO YYYY-MM-DD."""
    cleaned = raw_date.strip()
    if not cleaned:
        raise ValueError(f"Row {row_num}: missing ORDERDATE")
    try:
        dt = datetime.strptime(cleaned, "%d/%m/%Y")
    except ValueError as exc:
        raise ValueError(f"Row {row_num}: invalid DD/MM/YYYY ORDERDATE '{cleaned}'") from exc
    return dt.strftime("%Y-%m-%d")


@dataclass(frozen=True)
class SourceProfile:
    csv_path: str
    sha256: str
    row_count: int
    column_count: int
    null_or_blank_fields: dict[str, int]
    distinct_orders: int
    distinct_buyers: int
    distinct_countries: int
    distinct_product_codes: int
    distinct_product_lines: int
    duplicate_order_line_keys: int
    duplicate_order_product_keys: int
    orders_with_conflicting_headers: int
    shared_phone_collisions: int
    min_order_date: str
    max_order_date: str
    distinct_months: int
    sales_exact_qty_price_matches: int
    sales_rounding_diffs_gt_1_cent: list[dict[str, str]]
    rows_price_above_msrp: int


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_csv_rows(csv_path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read and validate CSV header and non-empty data rows."""
    with csv_path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"CSV file '{csv_path}' is missing headers")
        missing = [col for col in REQUIRED_COLUMNS if col not in reader.fieldnames]
        if missing:
            raise ValueError(f"CSV file '{csv_path}' missing required columns: {missing}")
        rows = list(reader)
    if not rows:
        raise ValueError(f"CSV file '{csv_path}' contains zero data rows")
    return list(reader.fieldnames), rows


def profile_source_csv(csv_path: Path) -> SourceProfile:
    """Profile grain, schema completeness, functional dependencies, and arithmetic parity."""
    cols, rows = load_csv_rows(csv_path)
    nulls: dict[str, int] = {}
    for col in cols:
        cnt = sum(1 for row in rows if row[col] is None or row[col].strip() == "")
        if cnt:
            nulls[col] = cnt

    pk_counts = Counter((row["ORDERNUMBER"].strip(), row["ORDERLINENUMBER"].strip()) for row in rows)
    prod_key_counts = Counter((row["ORDERNUMBER"].strip(), row["PRODUCTCODE"].strip()) for row in rows)
    dup_pk = sum(1 for v in pk_counts.values() if v > 1)
    dup_prod = sum(1 for v in prod_key_counts.values() if v > 1)

    order_headers: dict[str, set[tuple[str, str, str]]] = defaultdict(set)
    phone_buyers: dict[str, set[str]] = defaultdict(set)
    parsed_dates: list[str] = []
    exact_qty_price = 0
    rounding_diffs: list[dict[str, str]] = []
    above_msrp = 0

    for idx, row in enumerate(rows, start=2):
        iso_date = parse_dayfirst_date(row["ORDERDATE"], idx)
        parsed_dates.append(iso_date)
        order_no = row["ORDERNUMBER"].strip()
        buyer = row["CUSTOMERNAME"].strip()
        status = row["STATUS"].strip()
        order_headers[order_no].add((buyer, iso_date, status))
        phone_buyers[row["PHONE"].strip()].add(buyer)

        qty = int(row["QUANTITYORDERED"])
        price_cents = parse_cents(row["PRICEEACH"], "PRICEEACH", idx)
        sales_cents = parse_cents(row["SALES"], "SALES", idx)
        msrp_cents = parse_cents(row["MSRP"], "MSRP", idx)
        calc_cents = qty * price_cents
        if calc_cents == sales_cents:
            exact_qty_price += 1
        elif abs(sales_cents - calc_cents) > 1:
            rounding_diffs.append(
                {
                    "order_number": order_no,
                    "order_line_number": row["ORDERLINENUMBER"].strip(),
                    "qty": str(qty),
                    "price_each": f"{price_cents / 100:.2f}",
                    "computed_sales": f"{calc_cents / 100:.2f}",
                    "reported_sales": row["SALES"].strip(),
                    "diff_usd": f"{(sales_cents - calc_cents) / 100:+.2f}",
                }
            )
        if price_cents > msrp_cents:
            above_msrp += 1

    conflicting_headers = sum(1 for vals in order_headers.values() if len(vals) > 1)
    phone_collisions = sum(1 for buyers in phone_buyers.values() if len(buyers) > 1)
    distinct_months = len({d[:7] for d in parsed_dates})

    return SourceProfile(
        csv_path=str(csv_path),
        sha256=sha256_file(csv_path),
        row_count=len(rows),
        column_count=len(cols),
        null_or_blank_fields=nulls,
        distinct_orders=len(order_headers),
        distinct_buyers=len({r["CUSTOMERNAME"].strip() for r in rows}),
        distinct_countries=len({r["COUNTRY"].strip() for r in rows}),
        distinct_product_codes=len({r["PRODUCTCODE"].strip() for r in rows}),
        distinct_product_lines=len({r["PRODUCTLINE"].strip() for r in rows}),
        duplicate_order_line_keys=dup_pk,
        duplicate_order_product_keys=dup_prod,
        orders_with_conflicting_headers=conflicting_headers,
        shared_phone_collisions=phone_collisions,
        min_order_date=min(parsed_dates),
        max_order_date=max(parsed_dates),
        distinct_months=distinct_months,
        sales_exact_qty_price_matches=exact_qty_price,
        sales_rounding_diffs_gt_1_cent=rounding_diffs,
        rows_price_above_msrp=above_msrp,
    )


def build_sqlite_database(
    csv_path: Path,
    sql_path: Path = DEFAULT_SQL_PATH,
    db_path: str | Path = ":memory:",
    extra_sql_paths: tuple[Path, ...] | list[Path] = (),
) -> sqlite3.Connection:
    """Load CSV rows strictly after verifying grain uniqueness and execute SQL staging views."""
    _, rows = load_csv_rows(csv_path)
    seen_keys: set[tuple[int, int]] = set()
    records: list[tuple[object, ...]] = []

    for idx, row in enumerate(rows, start=2):
        order_number = int(row["ORDERNUMBER"].strip())
        line_number = int(row["ORDERLINENUMBER"].strip())
        key = (order_number, line_number)
        if key in seen_keys:
            raise ValueError(
                f"Duplicate order line key (ORDERNUMBER={order_number}, ORDERLINENUMBER={line_number}) at row {idx}"
            )
        seen_keys.add(key)

        quantity = int(row["QUANTITYORDERED"].strip())
        if quantity <= 0:
            raise ValueError(f"Row {idx}: QUANTITYORDERED must be positive, got {quantity}")
        price_each_cents = parse_cents(row["PRICEEACH"], "PRICEEACH", idx)
        sales_cents = parse_cents(row["SALES"], "SALES", idx)
        msrp_cents = parse_cents(row["MSRP"], "MSRP", idx)
        order_date = parse_dayfirst_date(row["ORDERDATE"], idx)
        days_since = int(row["DAYS_SINCE_LASTORDER"].strip())

        records.append(
            (
                order_number,
                line_number,
                quantity,
                price_each_cents,
                sales_cents,
                order_date,
                days_since,
                row["STATUS"].strip(),
                row["PRODUCTLINE"].strip(),
                msrp_cents,
                row["PRODUCTCODE"].strip(),
                row["CUSTOMERNAME"].strip(),
                row["PHONE"].strip(),
                row["CITY"].strip(),
                row["POSTALCODE"].strip(),
                row["COUNTRY"].strip(),
                row["DEALSIZE"].strip(),
            )
        )

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    ddl = sql_path.read_text(encoding="utf-8")
    conn.executescript(ddl)
    for extra_path in extra_sql_paths:
        conn.executescript(extra_path.read_text(encoding="utf-8"))
    conn.executemany(
        """
        INSERT INTO raw_order_lines (
            order_number,
            order_line_number,
            quantity_ordered,
            price_each_cents,
            sales_cents,
            order_date,
            days_since_last_order,
            status,
            product_line,
            msrp_cents,
            product_code,
            customer_name,
            phone,
            city,
            postal_code,
            country,
            deal_size
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        records,
    )
    conn.commit()
    return conn


def query_dicts(conn: sqlite3.Connection, sql: str) -> list[dict[str, object]]:
    """Execute a read-only SELECT query and return rows as plain dictionaries."""
    cur = conn.execute(sql)
    return [dict(row) for row in cur.fetchall()]


def verify_reconciliation_parity(conn: sqlite3.Connection) -> dict[str, object]:
    """Cross-check totals across raw lines, order grain, status breakdown, monthly views, and countries."""
    raw_totals = query_dicts(
        conn,
        """
        SELECT
            COUNT(*) AS line_count,
            COUNT(DISTINCT order_number) AS order_count,
            COUNT(DISTINCT customer_name) AS buyer_count,
            COUNT(DISTINCT country) AS country_count,
            SUM(sales_cents) AS sales_cents
        FROM raw_order_lines
        """,
    )[0]
    order_grain_totals = query_dicts(
        conn,
        """
        SELECT
            SUM(order_line_count) AS line_count,
            COUNT(*) AS order_count,
            COUNT(DISTINCT customer_name) AS buyer_count,
            SUM(order_sales_cents) AS sales_cents
        FROM vw_order_grain
        """,
    )[0]
    status_totals = query_dicts(
        conn,
        """
        SELECT
            SUM(line_count) AS line_count,
            SUM(distinct_order_count) AS order_count,
            SUM(reported_sales_cents) AS sales_cents
        FROM vw_status_reconciliation
        """,
    )[0]
    monthly_all_totals = query_dicts(
        conn,
        """
        SELECT
            SUM(all_line_count) AS line_count,
            SUM(all_order_count) AS order_count,
            SUM(all_sales_cents) AS sales_cents
        FROM vw_monthly_all_statuses
        """,
    )[0]
    monthly_active_totals = query_dicts(
        conn,
        """
        SELECT
            SUM(active_line_count) AS line_count,
            SUM(distinct_order_count) AS order_count,
            SUM(revenue_cents) AS sales_cents
        FROM vw_monthly_kpis
        """,
    )[0]
    country_active_totals = query_dicts(
        conn,
        """
        SELECT
            SUM(active_line_count) AS line_count,
            SUM(distinct_order_count) AS order_count,
            SUM(revenue_cents) AS sales_cents
        FROM vw_country_totals_excl_cancelled
        """,
    )[0]

    if raw_totals["sales_cents"] != order_grain_totals["sales_cents"]:
        raise AssertionError("Raw sales do not equal order-grain total")
    if raw_totals["sales_cents"] != status_totals["sales_cents"]:
        raise AssertionError("Raw sales do not equal status reconciliation total")
    if raw_totals["sales_cents"] != monthly_all_totals["sales_cents"]:
        raise AssertionError("Raw sales do not equal monthly all-status total")
    if monthly_active_totals["sales_cents"] != country_active_totals["sales_cents"]:
        raise AssertionError("Active monthly sales do not equal active country sales")
    if raw_totals["order_count"] != order_grain_totals["order_count"]:
        raise AssertionError("Raw distinct order count does not match order-grain row count")

    return {
        "raw": raw_totals,
        "order_grain": order_grain_totals,
        "status_sum": status_totals,
        "monthly_all_sum": monthly_all_totals,
        "monthly_active_sum": monthly_active_totals,
        "country_active_sum": country_active_totals,
    }


def check_naive_phone_join_fanout(conn: sqlite3.Connection) -> dict[str, int]:
    """Execute a naive join on PHONE vs deduplicated customer_name to detect join fan-out."""
    dedup = query_dicts(
        conn,
        """
        SELECT
            COUNT(*) AS joined_lines,
            COUNT(DISTINCT s.order_number) AS distinct_orders,
            SUM(s.sales_cents) AS joined_sales_cents
        FROM vw_stg_order_lines s
        JOIN vw_customer_dim_dedup c ON c.customer_name = s.customer_name
        """,
    )[0]
    naive = query_dicts(
        conn,
        """
        WITH naive_phone_dim AS (
            SELECT DISTINCT phone, customer_name
            FROM raw_order_lines
        )
        SELECT
            COUNT(*) AS joined_lines,
            COUNT(DISTINCT s.order_number) AS distinct_orders,
            SUM(s.sales_cents) AS joined_sales_cents
        FROM vw_stg_order_lines s
        JOIN raw_order_lines r
          ON r.order_number = s.order_number
         AND r.order_line_number = s.order_line_number
        JOIN naive_phone_dim np ON np.phone = r.phone
        """,
    )[0]
    return {
        "dedup_lines": int(dedup["joined_lines"]),
        "dedup_sales_cents": int(dedup["joined_sales_cents"]),
        "naive_lines": int(naive["joined_lines"]),
        "naive_sales_cents": int(naive["joined_sales_cents"]),
    }


def export_csv(rows: list[dict[str, object]], out_path: Path) -> None:
    """Write query result dictionaries to a clean CSV file."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"Cannot export empty row set to {out_path}")
    fieldnames = list(rows[0].keys())
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
