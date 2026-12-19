"""Step 05 - Quarantine: take the unusable rows out, each with a reason, and prove that nothing is lost (brief 5.3).

Reads   data/staging/03_*.parquet, 04_transactions.parquet
Writes  data/rejects/*.csv                  copies (a first row is kept elsewhere)
        data/quarantine/transactions.csv    rows that cannot be trusted and cannot be repaired
        data/staging/05_*.parquet           the clean files, ready for step 06
        docs/02_deliverables/quality/cleaning_reconciliation.csv and indicators_after.csv

    python -W ignore src/05_quarantine.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fraudwatch import prep, quality  # noqa: E402
from fraudwatch.io_utils import sha256  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import QUARANTINE, RAW, REJECTS  # noqa: E402

CLEAN_TX = """
    SELECT source_row, transaction_id, card_id, merchant_id, ts AS tx_datetime, tx_type, channel, auth_mode, country_code, response,
           decline_reason, original_transaction_id, amount_eur, balance_before_eur, is_sign_corrected,
           ts_fmt <> 'iso_local' AS is_date_corrected, amt_fmt = 'french' AS is_amount_corrected, is_channel_corrected,
           is_country_corrected, is_country_repaired, is_merchant_unknown
    FROM fated WHERE fate = 'delivered' ORDER BY source_row"""
# all the reasons of an excluded row (the first one decides where it goes)
ALL_REASONS = "concat_ws(' + ', " + ", ".join(f"CASE WHEN {cond} THEN '{why.split(': ')[1]}' END" for why, cond in prep.EXCLUSIONS) + ")"
EXCLUDED_COLUMNS = ("source_row, transaction_id, card_id, merchant_id, raw_timestamp, raw_amount, currency, tx_type, raw_channel, "
                    "raw_country, response, amt AS amount_read_eur")


def export(con, relation: str, path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({relation}) TO '{path.as_posix()}' (FORMAT csv, HEADER true, DELIMITER ',')")


def split(con) -> None:
    """Send every row to exactly one place."""
    con.execute(f"CREATE TABLE fated AS SELECT *, {prep.FATE} AS fate, {ALL_REASONS} AS all_reasons FROM tx")
    prep.write_staging(con, CLEAN_TX, "05_transactions")
    for kind, path in (("rejected", REJECTS / "transactions.csv"), ("quarantine", QUARANTINE / "transactions.csv")):
        export(con, f"""SELECT {EXCLUDED_COLUMNS}, split_part(fate, ': ', 2) AS reason, all_reasons
                        FROM fated WHERE fate LIKE '{kind}:%' ORDER BY source_row""", path)
    for name, key in (("customers", "customer_id"), ("disputes", "dispute_id, transaction_id")):
        prep.write_staging(con, f"SELECT * EXCLUDE (copy_no) FROM {name} WHERE copy_no = 1 ORDER BY source_row", f"05_{name}")
        export(con, f"SELECT source_row, {key}, 'duplicate' AS reason FROM {name} WHERE copy_no > 1 ORDER BY source_row",
               REJECTS / f"{name}.csv")
    for name in ("cards", "merchants"):
        prep.write_staging(con, f"SELECT * FROM {name} ORDER BY source_row", f"05_{name}")


def reconciliation(con) -> pd.DataFrame:
    """Rows and euros: read + sign corrections - excluded = clean. The last line is the gap and must be zero.

    The excluded rows are counted from the files on disk, not from the table that produced them."""
    lines = [("read in the raw file", *con.execute("SELECT count(*), sum(amt) FROM tx").fetchone())]
    fixes = prep.scalar(con, "SELECT coalesce(sum(amount_eur - amt), 0) FROM fated WHERE fate = 'delivered'")
    lines.append(("correction: negative purchases made positive", 0, fixes))
    for folder, kind in ((REJECTS, "rejected"), (QUARANTINE, "quarantine")):
        lines += [(f"{kind}: {why}", -n, -eur) for why, n, eur in con.execute(
            f"""SELECT reason, count(*), coalesce(sum(CAST(amount_read_eur AS DECIMAL(14,2))), 0)
                FROM read_csv('{(folder / "transactions.csv").as_posix()}', header=true, all_varchar=true)
                GROUP BY 1 ORDER BY 1""").fetchall()]
    n, eur = con.execute("SELECT count(*), sum(amount_eur) FROM clean").fetchone()
    expected = (sum(x[1] for x in lines), sum(x[2] for x in lines))
    lines += [("clean file", n, eur), ("gap", expected[0] - n, expected[1] - eur)]
    return pd.DataFrame(lines, columns=["line", "rows", "amount_eur"])


def indicators_after(con) -> pd.DataFrame:
    """The clean file is written back as text and goes through exactly the same measure as the raw file."""
    con.execute(f"""CREATE OR REPLACE VIEW {prep.TRANSACTIONS} AS SELECT source_row, transaction_id, tx_type, channel,
        strftime(tx_datetime, '%Y-%m-%dT%H:%M:%S') AS timestamp, CAST(amount_eur AS VARCHAR) AS amount,
        nullif(merchant_id, 'UNKNOWN') AS merchant_id, nullif(country_code, 'UNKNOWN') AS country FROM clean""")
    prep.typed_transactions(con)
    return quality.measure_indicators(con)


def run_checks(con, recon: pd.DataFrame) -> list[tuple[str, bool]]:
    one = lambda sql: prep.scalar(con, sql)  # noqa: E731
    gap = recon.iloc[-1]
    sums = dict(reversed(line.split()) for line in (RAW / "CHECKSUMS.txt").read_text(encoding="utf-8").splitlines())
    return [
        ("reconciliation: gap of 0 row and 0.00 EUR", gap["rows"] == 0 and gap["amount_eur"] == 0),
        ("every excluded row has a reason", one("SELECT count(*) FROM fated WHERE fate <> 'delivered' AND all_reasons = ''") == 0),
        ("no defect reason on a clean row", one("SELECT count(*) FROM fated WHERE fate = 'delivered' AND all_reasons <> ''") == 0),
        ("one row = one transaction_id", one("SELECT count(*) - count(DISTINCT transaction_id) FROM clean") == 0),
        ("no empty date, amount, channel, country, merchant or card", one("""SELECT count(*) FROM clean WHERE tx_datetime IS NULL
            OR amount_eur IS NULL OR channel IS NULL OR country_code IS NULL OR merchant_id IS NULL OR card_id IS NULL""") == 0),
        (f"every date is between {prep.PERIOD_START} and {prep.PERIOD_END}", one(f"""SELECT count(*) FROM clean
            WHERE CAST(tx_datetime AS DATE) NOT BETWEEN '{prep.PERIOD_START}' AND '{prep.PERIOD_END}'""") == 0),
        ("every transaction has its card and its customer", one("""SELECT count(*) FROM clean LEFT JOIN cards USING (card_id)
            LEFT JOIN (SELECT customer_id, true AS found FROM customers WHERE copy_no = 1) USING (customer_id) WHERE found IS NULL""") == 0),
        ("raw files still identical to CHECKSUMS.txt", all(sha256(RAW / f) == h for f, h in sums.items())),
    ]


def write_results(recon: pd.DataFrame, after: pd.DataFrame) -> None:
    quality.QUALITY.mkdir(parents=True, exist_ok=True)
    recon.to_csv(quality.QUALITY / "cleaning_reconciliation.csv", index=False, encoding="utf-8", lineterminator="\n")
    after.rename(columns={"pct": "after_pct"}).to_csv(quality.QUALITY / "indicators_after.csv", index=False, encoding="utf-8",
                                                      float_format="%.4f", lineterminator="\n")
    before = pd.read_csv(quality.QUALITY / "indicators_before.csv")
    table = ["| Indicator | Measure | Before (%) | After (%) |", "|---|---|---|---|"]
    table += [f"| {b.indicator} | {b.measure} | {b.before_pct:.2f} | {a.pct:.2f} |" for b, a in zip(before.itertuples(), after.itertuples())]
    quality.update_document({"INDICATORS": table})


def main() -> int:
    log = get_logger("05_quarantine")
    con = prep.connect()
    prep.read_staging(con, "tx", "04_transactions")
    for name in ("customers", "cards", "merchants", "disputes"):
        prep.read_staging(con, name, f"03_{name}")
    split(con)
    prep.read_staging(con, "clean", "05_transactions")
    recon = reconciliation(con)
    for r in recon.itertuples():
        log.info("%-46s %12s rows %18s EUR", r.line, f"{r.rows:,}", f"{r.amount_eur:,.2f}")
    log.info("known frauds among the quarantined rows: %d", prep.scalar(
        con, "SELECT count(*) FROM fated JOIN disputes d USING (transaction_id) WHERE fate LIKE 'quarantine%' AND d.copy_no = 1"))
    log.info("refunds whose purchase is no longer in the clean file: %d", prep.scalar(con, """SELECT count(*) FROM clean
        WHERE original_transaction_id IS NOT NULL AND original_transaction_id NOT IN (SELECT transaction_id FROM clean)"""))
    checks = run_checks(con, recon)
    after = indicators_after(con)
    for r in after.itertuples():
        log.info("after | %-12s | %-48s | %6.2f %%", r.indicator, r.measure, r.pct)
    write_results(recon, after)
    return prep.report(checks, log)


if __name__ == "__main__":
    sys.exit(main())
