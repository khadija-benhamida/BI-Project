"""Step 08 - Delivery file: the single flat table read by Tableau, built from the star schema (brief 5.5).

Reads   data/delivery/fraudwatch.duckdb, config/delivery_contract.csv (the 48 columns)
Writes  data/delivery/fact_delivery.csv                       UTF-8, ISO dates, one row = one transaction
        data/sample/sample_fact_delivery.csv                  all frauds + 1 normal payment out of 50, to design the dashboard
        docs/02_deliverables/quality/control_totals.csv       the totals and KPIs that Tableau must show
        docs/02_deliverables/data_dictionary_delivery.md

The sample holds far too much fraud by construction: never quote a rate computed on it.

    python -W ignore src/08_delivery_file.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fraudwatch import contract, prep, quality  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import DATA, DELIVERY, DOCS  # noqa: E402

WAREHOUSE = DELIVERY / "fraudwatch.duckdb"
DELIVERED = DELIVERY / "fact_delivery.csv"
SAMPLE = DATA / "sample" / "sample_fact_delivery.csv"
SAMPLE_ONE_IN = 50

# columns whose name in the star schema is different
RENAMED = {"tx_date": "dd.full_date", "tx_week_start": "dd.week_start", "tx_year": "dd.year", "tx_month": "dd.month",
           "tx_weekday": "dd.weekday", "tx_hour": "tt.hour", "fraud_report_date": "rd.full_date", "is_holiday": "dd.is_holiday"}
STAR = """wh.fact_transaction f
    JOIN wh.dim_date dd ON dd.date_key = f.date_key JOIN wh.dim_date rd ON rd.date_key = f.report_date_key
    JOIN wh.dim_time tt ON tt.time_key = f.time_key JOIN wh.dim_customer cu USING (customer_key) JOIN wh.dim_card ca USING (card_key)
    JOIN wh.dim_merchant me USING (merchant_key) JOIN wh.dim_geography ge USING (geography_key)
    JOIN wh.dim_channel ch USING (channel_key) JOIN wh.dim_outcome ou USING (outcome_key) JOIN wh.dim_fraud_type ft USING (fraud_type_key)"""

# the KPIs of document 04: ratios of sums, never averages of ratios
TOTALS = {
    "Rows": ("rows", "count(*)"),
    "Amount": ("EUR", "sum(amount_eur)"),
    "Paid amount": ("EUR", "sum(paid_amount_eur)"),
    "Frauds": ("rows", "sum(is_fraud)"),
    "Fraud attempted": ("EUR", "sum(fraud_attempt_eur)"),
    "Alerts": ("rows", "sum(is_alert)"),
    "K1 Fraud rate": ("bps", "sum(fraud_loss_eur) / sum(paid_amount_eur) * 10000"),
    "K2 Detection rate": ("%", "sum(fraud_alerted_eur) / sum(fraud_attempt_eur) * 100"),
    "K3 Useless alerts": ("%", "sum(is_alert_legit) / sum(is_alert) * 100"),
    "K4 Net fraud loss": ("EUR", "sum(fraud_loss_eur)"),
    "K5 Customer friction": ("per 1,000", "sum(is_legit_blocked) / sum(is_legit) * 1000"),
    "Prevention rate": ("%", "sum(fraud_declined_eur) / sum(fraud_attempt_eur) * 100"),
}


def build(con) -> None:
    """Table `delivery`: exactly the columns, order and types of the contract."""
    select = ",\n".join(f"CAST({RENAMED.get(r.name, r.name)} AS {contract.SQL_TYPES[r.type]}) AS {r.name}"
                        for r in contract.load().itertuples(index=False))
    con.execute(f"CREATE TABLE delivery AS SELECT {select} FROM {STAR}")


def read_back(con, table: str, path) -> None:
    """Open a delivered file as a user would, with the types of the contract."""
    columns = ", ".join(f"'{r.name}': '{contract.SQL_TYPES[r.type]}'" for r in contract.load().itertuples(index=False))
    con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_csv('{path.as_posix()}', header=true, columns={{{columns}}})")


def control_totals(con, table: str) -> pd.DataFrame:
    values = con.execute(f"SELECT {', '.join(sql for _, sql in TOTALS.values())} FROM {table}").fetchone()
    return pd.DataFrame([(name, unit, float(v)) for (name, (unit, _)), v in zip(TOTALS.items(), values)], columns=["total", "unit", "value"])


def main() -> int:
    log = get_logger("08_delivery_file")
    if not WAREHOUSE.exists():
        raise SystemExit("fraudwatch.duckdb is missing: run step 07 first")
    con = prep.connect()
    con.execute(f"ATTACH '{WAREHOUSE.as_posix()}' AS wh (READ_ONLY)")
    build(con)
    contract.export_csv(con, "SELECT * FROM delivery ORDER BY tx_datetime, transaction_id", DELIVERED)
    SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    pick = f"is_fraud = 1 OR CAST(substr(transaction_id, 3) AS BIGINT) * 7919 % 1000003 % {SAMPLE_ONE_IN} = 0"
    contract.export_csv(con, f"SELECT * FROM delivery WHERE {pick} ORDER BY tx_datetime, transaction_id", SAMPLE)

    # every control is made on the files read back from the disk, not on the table in memory
    read_back(con, "file", DELIVERED)
    read_back(con, "sample", SAMPLE)
    totals = control_totals(con, "file")
    for r in totals.itertuples():
        log.info("control total | %-22s %18s %s", r.total, f"{r.value:,.2f}", r.unit)
    quality.QUALITY.mkdir(parents=True, exist_ok=True)
    totals.to_csv(quality.QUALITY / "control_totals.csv", index=False, encoding="utf-8", float_format="%.4f", lineterminator="\n")
    (DOCS / "02_deliverables" / "data_dictionary_delivery.md").write_text(contract.to_markdown(), encoding="utf-8", newline="\n")

    prep.read_staging(con, "clean", "05_transactions")
    same = "SELECT count(*), sum(amount_eur) FROM "
    checks = contract.validate(con, "file") + [
        ("file = star schema = clean file, in rows and euros", con.execute(same + "file").fetchone()
         == con.execute(same + "wh.fact_transaction").fetchone() == con.execute(same + "clean").fetchone()),
        ("nothing changed by writing the file", prep.scalar(con, "SELECT count(*) FROM (FROM delivery EXCEPT ALL FROM file)") == 0),
    ] + [(f"sample: {label}", ok) for label, ok in contract.validate(con, "sample")]
    log.info("%s: %.0f MB | sample: %d rows, %d frauds", DELIVERED.name, DELIVERED.stat().st_size / 1e6,
             *con.execute("SELECT count(*), sum(is_fraud) FROM sample").fetchone())
    return prep.report(checks, log)


if __name__ == "__main__":
    sys.exit(main())
