"""Step 06 - Join the labels: link each transaction to its fraud case and its alert, then hide who the customer is.

Reads   data/staging/05_*.parquet, data/raw/alerts_raw.json
Writes  data/staging/06_transactions.parquet   one row per transaction, customer and card replaced by a code
        data/staging/06_customers.parquet      code, sex, region, income band, segment (no birth date, no postcode)
        data/staging/06_cards.parquet          code, card type

A transaction is a fraud when its id is in the list of confirmed frauds. An alert only means "suspicious".

    python -W ignore src/06_join_labels.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fraudwatch import prep, pseudonym  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import RAW  # noqa: E402

AGE = """date_diff('year', h.birth_date, f.tx_datetime)
         - CASE WHEN strftime(f.tx_datetime, '%m%d') < strftime(h.birth_date, '%m%d') THEN 1 ELSE 0 END"""
AGE_BAND = """CASE WHEN age IS NULL THEN 'UNKNOWN' WHEN age < 25 THEN '18-24' WHEN age < 35 THEN '25-34' WHEN age < 45 THEN '35-44'
                   WHEN age < 55 THEN '45-54' WHEN age < 65 THEN '55-64' WHEN age < 75 THEN '65-74' ELSE '75+' END"""

# the labels: fraud (confirmed list) and alert (rule engine), then the customer behind the card
JOINED = f"""CREATE TABLE joined AS
    SELECT f.* EXCLUDE (card_id), hc.pseudo_id AS customer_pseudo_id, kc.pseudo_id AS card_pseudo_id, {AGE} AS age,
           d.transaction_id IS NOT NULL AS is_fraud, d.dispute_id AS fraud_case_id, d.report_date AS fraud_report_date,
           coalesce(d.fraud_type, 'NOT_APPLICABLE') AS fraud_type,
           a.transaction_id IS NOT NULL AS is_alert, coalesce(a.action, 'NONE') AS alert_action, a.score AS rule_score,
           CASE WHEN a.transaction_id IS NULL THEN 'NOT_APPLICABLE' ELSE coalesce(a.analysis.decision, 'pending') END AS analyst_decision
    FROM tx f
    JOIN cards c USING (card_id) JOIN card_codes kc ON kc.id = c.card_id
    JOIN customers h USING (customer_id) JOIN customer_codes hc ON hc.id = h.customer_id
    LEFT JOIN disputes d ON d.transaction_id = f.transaction_id
    LEFT JOIN alerts a ON a.transaction_id = f.transaction_id"""

# behaviour of the customer: every window ends BEFORE the current row (no look into the future)
FINAL = f"""
    SELECT * EXCLUDE (age, bought), {AGE_BAND} AS age_band,
           CASE WHEN tx_type = 'purchase' AND count(*) FILTER (WHERE bought) OVER last50 >= 5
                THEN amount_eur / avg(amount_eur) FILTER (WHERE bought) OVER last50 END AS amount_ratio_usual,
           count(*) OVER day - 1 AS tx_count_prev_24h,
           merchant_id <> 'UNKNOWN' AND row_number() OVER (PARTITION BY customer_pseudo_id, merchant_id
                                                           ORDER BY tx_datetime, transaction_id) = 1 AS is_new_merchant
    FROM (SELECT *, response = 'approved' AND tx_type = 'purchase' AS bought FROM joined)
    WINDOW last50 AS (PARTITION BY customer_pseudo_id ORDER BY tx_datetime, transaction_id ROWS BETWEEN 50 PRECEDING AND 1 PRECEDING),
           day AS (PARTITION BY customer_pseudo_id ORDER BY tx_datetime RANGE BETWEEN INTERVAL 24 HOUR PRECEDING AND CURRENT ROW)
    ORDER BY source_row"""


def load(con) -> None:
    prep.read_staging(con, "tx", "05_transactions")
    for name in ("customers", "cards", "merchants", "disputes"):
        prep.read_staging(con, name, f"05_{name}")
    con.execute(f"CREATE VIEW alerts AS SELECT * FROM read_json('{(RAW / 'alerts_raw.json').as_posix()}', format='newline_delimited')")
    key = pseudonym.secret_key()
    for table, column, prefix in (("customer", "customer_id", "CUS"), ("card", "card_id", "CRD")):
        ids = [r[0] for r in con.execute(f"SELECT {column} FROM {table}s ORDER BY 1").fetchall()]
        codes = pseudonym.table(ids, prefix, key)  # noqa: F841  (read by DuckDB on the next line)
        con.execute(f"CREATE TABLE {table}_codes AS SELECT * FROM codes")


def run_checks(con) -> list[tuple[str, bool]]:
    one = lambda sql: prep.scalar(con, sql)  # noqa: E731
    names = {c[0] for t in ("done", "people", "plastic") for c in con.execute(f"DESCRIBE {t}").fetchall()}
    real_ids = " + ".join(f"count(*) FILTER (WHERE regexp_matches({c}, '^(CU|CA)\\d'))" for c in ("customer_pseudo_id", "card_pseudo_id"))
    return [
        ("same rows and same euros as step 05", con.execute("SELECT count(*), sum(amount_eur) FROM done").fetchone()
         == con.execute("SELECT count(*), sum(amount_eur) FROM tx").fetchone()),
        ("one row = one transaction_id", one("SELECT count(*) - count(DISTINCT transaction_id) FROM done") == 0),
        ("every known fraud of the clean file is labelled", one("SELECT sum(is_fraud::INT) FROM done")
         == one("SELECT count(*) FROM disputes WHERE transaction_id IN (SELECT transaction_id FROM tx)")),
        ("every alert of the clean file is linked", one("SELECT sum(is_alert::INT) FROM done")
         == one("SELECT count(*) FROM alerts WHERE transaction_id IN (SELECT transaction_id FROM tx)")),
        ("no case is reported before its first fraud", one("""SELECT count(*) FROM (SELECT min(CAST(tx_datetime AS DATE)) AS first_fraud,
            min(fraud_report_date) AS reported FROM done WHERE is_fraud GROUP BY fraud_case_id) WHERE reported < first_fraud""") == 0),
        # once the case is reported the card is blocked: the thief can still try, the bank refuses
        ("a fraud attempt after the report is always declined", one("""SELECT count(*) FROM done
            WHERE fraud_report_date < CAST(tx_datetime AS DATE) AND response = 'approved'""") == 0),
        ("as many customers and cards as before the codes", con.execute(
            "SELECT count(DISTINCT customer_pseudo_id), count(DISTINCT card_pseudo_id) FROM done").fetchone()
         == con.execute("SELECT count(DISTINCT customer_id), count(DISTINCT card_id) FROM tx JOIN cards USING (card_id)").fetchone()),
        ("no customer id, card id, birth date or postcode left",
         not names & {"customer_id", "card_id", "birth_date", "postcode", "commune_name", "commune_insee", "age"}
         and one(f"SELECT {real_ids} FROM done") == 0),
    ]


def main() -> int:
    log = get_logger("06_join_labels")
    con = prep.connect()
    load(con)
    con.execute(JOINED)
    prep.write_staging(con, FINAL, "06_transactions")
    prep.write_staging(con, """SELECT pseudo_id AS customer_pseudo_id, sex, region_name AS customer_region, income_band, segment
        FROM customers JOIN customer_codes ON id = customer_id ORDER BY 1""", "06_customers")
    prep.write_staging(con, "SELECT pseudo_id AS card_pseudo_id, card_type FROM cards JOIN card_codes ON id = card_id ORDER BY 1", "06_cards")
    for view, name in (("done", "06_transactions"), ("people", "06_customers"), ("plastic", "06_cards")):
        prep.read_staging(con, view, name)
    log.info("transactions %d | known frauds %d in %d cases | alerts %d | alerted frauds %d", *con.execute("""SELECT count(*),
        sum(is_fraud::INT), count(DISTINCT fraud_case_id), sum(is_alert::INT), sum((is_fraud AND is_alert)::INT) FROM done""").fetchone())
    return prep.report(run_checks(con), log)


if __name__ == "__main__":
    sys.exit(main())
