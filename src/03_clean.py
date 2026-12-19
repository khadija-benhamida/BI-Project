"""Step 03 - Clean: read dates and amounts, correct wrong signs, find the duplicates (brief 5.3).

Reads   data/raw/ (never modified)
Writes  data/staging/03_*.parquet   one file per source, same number of rows as the raw file

No row is removed here: duplicates are only numbered (copy_no > 1) and step 05 takes them out with a reason.
Personal data that nobody needs later (names, e-mail, address, IBAN, NIR, card number, SIRET) stops here.

    python -W ignore src/03_clean.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fraudwatch import prep  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402

# output file -> query. The original text of the date and of the amount is kept next to the value that was read.
OUTPUTS = {
    "03_transactions": f"""
        SELECT source_row, transaction_id, card_id, merchant_id, timestamp AS raw_timestamp, amount AS raw_amount, currency, tx_type,
               channel, auth_mode, country, response, decline_reason, original_transaction_id,
               CAST(balance_before AS DECIMAL(14,2)) AS balance_before_eur,
               copy_no, ts_fmt, ts, amt_fmt, amt,
               {prep.SIGN_FIX} AS is_sign_corrected,
               CASE WHEN {prep.SIGN_FIX} THEN -amt ELSE amt END AS amount_eur
        FROM t ORDER BY source_row""",
    "03_customers": f"""
        SELECT source_row, customer_id, {prep.VALID_BIRTH_DATE} AS birth_date, {prep.VALID_BIRTH_DATE} IS NULL AS is_birth_date_invalid,
               sex, postcode, postcode IS NULL AS is_postcode_missing, commune_insee, commune_name, department_code, region_name,
               income_band, segment, CAST(customer_since AS DATE) AS customer_since,
               row_number() OVER (PARTITION BY nir, birth_date ORDER BY source_row) AS copy_no
        FROM raw_customers ORDER BY source_row""",
    "03_cards": """
        SELECT source_row, card_id, customer_id, card_type, CAST(contactless_enabled AS BOOLEAN) AS contactless_enabled,
               CAST(issue_date AS DATE) AS issue_date, CAST(expiry_date AS DATE) AS expiry_date, issue_reason, status,
               CAST(status_date AS DATE) AS status_date
        FROM raw_cards ORDER BY source_row""",
    "03_merchants": """
        SELECT source_row, merchant_id, display_name(merchant_name) AS merchant_name,
               merchant_name <> display_name(merchant_name) AS is_name_corrected, mcc, mcc IS NULL AS is_mcc_missing, mcc_description,
               category, osmp_sector, channel_type, country AS country_code, commune_name, department_code,
               CAST(is_online AS BOOLEAN) AS is_online
        FROM raw_merchants ORDER BY source_row""",
    "03_disputes": """
        SELECT source_row, dispute_id, transaction_id, CAST(report_date AS DATE) AS report_date, fraud_type, source,
               CAST(amount_claimed AS DECIMAL(14,2)) AS amount_claimed_eur, CAST(refund_date AS DATE) AS refund_date,
               row_number() OVER (PARTITION BY transaction_id ORDER BY source_row) AS copy_no
        FROM raw_confirmations ORDER BY source_row""",
}
SOURCES = {"03_transactions": prep.TRANSACTIONS, "03_customers": "raw_customers", "03_cards": "raw_cards",
           "03_merchants": "raw_merchants", "03_disputes": "raw_confirmations"}
PERSONAL = {"first_name", "last_name", "email", "address_line", "iban", "nir", "pan", "siret"}


def run_checks(con) -> list[tuple[str, bool]]:
    one = lambda sql: prep.scalar(con, sql)  # noqa: E731
    for name in OUTPUTS:
        prep.read_staging(con, f"s{name}", name)
    columns = {c[0] for name in OUTPUTS for c in con.execute(f"DESCRIBE s{name}").fetchall()}
    tx = "s03_transactions"
    return [
        ("every output has as many rows as its raw file",
         all(one(f"SELECT count(*) FROM s{out}") == one(f"SELECT count(*) FROM {raw}") for out, raw in SOURCES.items())),
        ("every date has a known format; only dates that do not exist stay empty",
         one(f"SELECT count(*) FROM {tx} WHERE ts_fmt IN ('unknown', 'missing') OR (ts IS NULL AND ts_fmt <> 'iso_local')") == 0),
        ("every filled amount is read", one(f"SELECT count(*) FROM {tx} WHERE raw_amount IS NOT NULL AND amt IS NULL") == 0),
        ("no negative purchase left", one(f"SELECT count(*) FROM {tx} WHERE tx_type = 'purchase' AND amount_eur < 0") == 0),
        ("refunds are still negative", one(f"SELECT count(*) FROM {tx} WHERE tx_type = 'refund' AND amount_eur > 0") == 0),
        ("one first row per transaction_id",
         one(f"SELECT count(*) FILTER (WHERE copy_no = 1) - count(DISTINCT transaction_id) FROM {tx}") == 0),
        ("no direct personal data in the outputs", not columns & PERSONAL),
    ]


def main() -> int:
    log = get_logger("03_clean")
    con = prep.connect()
    prep.load_raw(con)
    prep.typed_transactions(con)
    for name, query in OUTPUTS.items():
        prep.write_staging(con, query, name)
        log.info("wrote %-16s %9d rows", name, prep.scalar(con, f"SELECT count(*) FROM {SOURCES[name]}"))
    checks = run_checks(con)
    fixed = con.execute("""SELECT count(*) FILTER (WHERE ts_fmt <> 'iso_local'), count(*) FILTER (WHERE amt_fmt = 'french'),
                           count(*) FILTER (WHERE is_sign_corrected), count(*) FILTER (WHERE copy_no > 1) FROM s03_transactions""").fetchone()
    log.info("dates rewritten %d | French amounts read %d | signs corrected %d | duplicates found %d", *fixed)
    return prep.report(checks, log)


if __name__ == "__main__":
    sys.exit(main())
