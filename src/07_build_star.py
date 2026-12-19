"""Step 07 - Build the star schema in DuckDB: one fact table, nine dimensions (brief 5.2).

Reads   data/staging/06_*.parquet, 05_merchants.parquet, config/ref_country.csv, data/reference/holidays_fr_metro.csv
Writes  data/delivery/fraudwatch.duckdb

Grain: one row of fact_transaction = one authorisation attempt (transaction_id).
Special members, always visible: -1 = UNKNOWN, -2 = NOT APPLICABLE.

    python -W ignore src/07_build_star.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fraudwatch import prep  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import DELIVERY, REFERENCE  # noqa: E402

WAREHOUSE = DELIVERY / "fraudwatch.duckdb"

DIMENSIONS = {
    # complete calendar: every day, up to the extraction date because frauds are reported until then
    "dim_date": f"""
        SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key, CAST(d AS DATE) AS full_date, year(d) AS year, quarter(d) AS quarter,
               month(d) AS month, strftime(d, '%Y-%m') AS year_month, CAST(date_trunc('week', d) AS DATE) AS week_start, day(d) AS day_of_month,
               isodow(d) AS weekday, dayname(d) AS weekday_name, isodow(d) >= 6 AS is_weekend, h.day IS NOT NULL AS is_holiday
        FROM generate_series(TIMESTAMP '{prep.PERIOD_START}', TIMESTAMP '{prep.EXTRACTION_DATE}', INTERVAL 1 DAY) s(d)
        LEFT JOIN holidays h ON h.day = CAST(d AS DATE)
        UNION ALL SELECT -2, {', '.join(['NULL'] * 8)}, 'NOT_APPLICABLE', NULL, NULL
        ORDER BY 1""",
    "dim_time": """
        SELECT CAST(h AS INTEGER) AS time_key, CAST(h AS INTEGER) AS hour, h < 6 AS is_night,
               CASE WHEN h < 6 THEN 'night' WHEN h < 12 THEN 'morning' WHEN h < 18 THEN 'afternoon' ELSE 'evening' END AS part_of_day
        FROM range(24) r(h) ORDER BY 1""",
    # a customer gets a new version when the age band changes, so that old payments keep the old band (slowly changing dimension, type 2).
    # keys follow the order of the codes, not of the original ids: they say nothing about the customer
    "dim_customer": """
        SELECT CAST(row_number() OVER (ORDER BY customer_pseudo_id, age_band) AS INTEGER) AS customer_key, customer_pseudo_id, age_band,
               sex, customer_region, income_band, segment,
               CAST(row_number() OVER (PARTITION BY customer_pseudo_id ORDER BY age_band) AS INTEGER) AS version
        FROM (SELECT DISTINCT customer_pseudo_id, age_band FROM tx) JOIN people USING (customer_pseudo_id) ORDER BY 1""",
    "dim_card": """
        SELECT CAST(row_number() OVER (ORDER BY card_pseudo_id) AS INTEGER) AS card_key, card_pseudo_id, card_type
        FROM plastic ORDER BY 1""",
    # two members without name: an online shop has a sector that we do not know, a shop or a cash machine has none
    "dim_merchant": """
        SELECT CAST(row_number() OVER (ORDER BY merchant_id) AS INTEGER) AS merchant_key, merchant_id, merchant_name,
               category AS merchant_category, coalesce(osmp_sector, 'NOT_APPLICABLE') AS online_sector, coalesce(mcc, 'UNKNOWN') AS mcc, is_online
        FROM merchants
        UNION ALL VALUES (-1, 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', true),
                         (-2, 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'NOT_APPLICABLE', 'UNKNOWN', false)
        ORDER BY 1""",
    "dim_geography": """
        SELECT CAST(CASE WHEN country_code = 'UNKNOWN' THEN -1 ELSE row_number() OVER (ORDER BY country_code = 'UNKNOWN', country_code) END
                    AS INTEGER) AS geography_key, country_code, country_name, zone
        FROM ref_country ORDER BY 1""",
    "dim_channel": """
        SELECT CAST(row_number() OVER (ORDER BY channel, auth_mode) AS INTEGER) AS channel_key, channel,
               CASE WHEN channel IN ('proximity_chip', 'contactless', 'mobile') THEN 'proximity' ELSE channel END AS channel_group, auth_mode
        FROM (SELECT DISTINCT channel, auth_mode FROM tx) ORDER BY 1""",
    "dim_outcome": """
        SELECT CAST(row_number() OVER (ORDER BY response, decline_reason, alert_action, analyst_decision) AS INTEGER) AS outcome_key,
               response, decline_reason, alert_action, analyst_decision
        FROM (SELECT DISTINCT response, coalesce(decline_reason, 'NOT_APPLICABLE') AS decline_reason, alert_action, analyst_decision FROM tx)
        ORDER BY 1""",
    "dim_fraud_type": """
        SELECT CAST(CASE WHEN fraud_type = 'NOT_APPLICABLE' THEN -2
                         ELSE row_number() OVER (ORDER BY fraud_type = 'NOT_APPLICABLE', fraud_type) END AS INTEGER) AS fraud_type_key, fraud_type
        FROM (SELECT DISTINCT fraud_type FROM tx) ORDER BY 1""",
}

# the measures are built once, here. 0 when the row is not concerned, so that they can always be summed
FACT = """
    SELECT t.transaction_id, CAST(strftime(t.tx_datetime, '%Y%m%d') AS INTEGER) AS date_key, CAST(hour(t.tx_datetime) AS INTEGER) AS time_key,
           c.customer_key, k.card_key, m.merchant_key, g.geography_key, ch.channel_key, o.outcome_key, ft.fraud_type_key,
           coalesce(CAST(strftime(t.fraud_report_date, '%Y%m%d') AS INTEGER), -2) AS report_date_key,
           t.tx_datetime, t.tx_type, t.fraud_case_id, t.original_transaction_id, t.is_country_repaired, t.is_sign_corrected,
           t.amount_eur,
           CASE WHEN ok AND t.tx_type <> 'refund' THEN t.amount_eur ELSE 0 END AS paid_amount_eur,
           CASE WHEN t.is_fraud THEN t.amount_eur ELSE 0 END AS fraud_attempt_eur,
           CASE WHEN t.is_fraud AND ok THEN t.amount_eur ELSE 0 END AS fraud_loss_eur,
           CASE WHEN t.is_fraud AND NOT ok THEN t.amount_eur ELSE 0 END AS fraud_declined_eur,
           CASE WHEN t.is_fraud AND t.is_alert THEN t.amount_eur ELSE 0 END AS fraud_alerted_eur,
           CAST(t.is_fraud AS TINYINT) AS is_fraud, CAST(t.is_alert AS TINYINT) AS is_alert,
           CAST(t.is_alert AND NOT t.is_fraud AS TINYINT) AS is_alert_legit, CAST(NOT t.is_fraud AS TINYINT) AS is_legit,
           CAST(NOT t.is_fraud AND o.decline_reason = 'fraud_rule' AS TINYINT) AS is_legit_blocked,
           t.balance_before_eur, t.rule_score, CAST(NULL AS DECIMAL(6,4)) AS model_score,
           t.amount_ratio_usual, t.tx_count_prev_24h, CAST(t.is_new_merchant AS TINYINT) AS is_new_merchant
    FROM (SELECT *, response = 'approved' AS ok,
                 CASE WHEN merchant_id <> 'UNKNOWN' THEN merchant_id END AS known_merchant,
                 CASE WHEN channel IN ('internet', 'moto') THEN -1 ELSE -2 END AS unknown_merchant_key FROM tx) t
    LEFT JOIN wh.dim_customer c ON c.customer_pseudo_id = t.customer_pseudo_id AND c.age_band = t.age_band
    LEFT JOIN wh.dim_card k ON k.card_pseudo_id = t.card_pseudo_id
    LEFT JOIN wh.dim_merchant m ON m.merchant_id = coalesce(t.known_merchant, 'UNKNOWN')
                               AND (t.known_merchant IS NOT NULL OR m.merchant_key = t.unknown_merchant_key)
    LEFT JOIN wh.dim_geography g ON g.country_code = t.country_code
    LEFT JOIN wh.dim_channel ch ON ch.channel = t.channel AND ch.auth_mode = t.auth_mode
    LEFT JOIN wh.dim_outcome o ON o.response = t.response AND o.decline_reason = coalesce(t.decline_reason, 'NOT_APPLICABLE')
                              AND o.alert_action = t.alert_action AND o.analyst_decision = t.analyst_decision
    LEFT JOIN wh.dim_fraud_type ft ON ft.fraud_type = t.fraud_type
    ORDER BY t.tx_datetime, t.transaction_id"""

KEYS = {"date_key": "dim_date", "report_date_key": "dim_date", "time_key": "dim_time", "customer_key": "dim_customer", "card_key": "dim_card",
        "merchant_key": "dim_merchant", "geography_key": "dim_geography", "channel_key": "dim_channel", "outcome_key": "dim_outcome",
        "fraud_type_key": "dim_fraud_type"}


def run_checks(con) -> list[tuple[str, bool]]:
    one = lambda sql: prep.scalar(con, sql)  # noqa: E731
    primary = lambda dim: "date_key" if dim == "dim_date" else dim.replace("dim_", "") + "_key"  # noqa: E731
    orphans = {k: one(f"SELECT count(*) FROM wh.fact_transaction f LEFT JOIN wh.{d} d ON d.{primary(d)} = f.{k} WHERE d.{primary(d)} IS NULL")
               for k, d in KEYS.items()}
    joins = " ".join(f"JOIN wh.{d} d{i} ON d{i}.{primary(d)} = f.{k}" for i, (k, d) in enumerate(KEYS.items()))
    totals = "count(*), sum(amount_eur), sum(fraud_loss_eur), sum(is_alert)"
    days = one(f"SELECT date_diff('day', DATE '{prep.PERIOD_START}', DATE '{prep.EXTRACTION_DATE}') + 1")
    return [
        ("grain: rows = distinct transaction_id", one("SELECT count(*) - count(DISTINCT transaction_id) FROM wh.fact_transaction") == 0),
        ("same rows and euros as step 06", con.execute("SELECT count(*), sum(amount_eur) FROM wh.fact_transaction").fetchone()
         == con.execute("SELECT count(*), sum(amount_eur) FROM tx").fetchone()),
        ("every key of every dimension is unique",
         all(one(f"SELECT count(*) - count(DISTINCT {primary(d)}) FROM wh.{d}") == 0 for d in DIMENSIONS)),
        ("no orphan key" + "".join(f" [{k}: {n}]" for k, n in orphans.items() if n), not any(orphans.values())),
        ("total after joining all dimensions = total of the fact table alone",
         con.execute(f"SELECT {totals} FROM wh.fact_transaction f {joins}").fetchone()
         == con.execute(f"SELECT {totals} FROM wh.fact_transaction").fetchone()),
        ("complete calendar: one line per day", one("SELECT count(*) FROM wh.dim_date WHERE date_key > 0") == days),
        ("the unknown members are visible", one("SELECT count(*) FROM wh.fact_transaction WHERE merchant_key < 0") > 0
         and one("SELECT count(*) FROM wh.fact_transaction WHERE geography_key = -1") > 0),
        ("one current code per customer: versions differ only by age band", one(
            "SELECT count(*) FROM (SELECT customer_pseudo_id FROM wh.dim_customer GROUP BY 1 HAVING count(*) <> count(DISTINCT age_band))") == 0),
    ]


def main() -> int:
    log = get_logger("07_build_star")
    con = prep.connect()
    for view, name in (("tx", "06_transactions"), ("people", "06_customers"), ("plastic", "06_cards"), ("merchants", "05_merchants")):
        prep.read_staging(con, view, name)
    con.execute(f"""CREATE TABLE holidays AS SELECT CAST(date AS DATE) AS day
                    FROM read_csv('{(REFERENCE / 'holidays_fr_metro.csv').as_posix()}', all_varchar=true, header=true)""")
    DELIVERY.mkdir(parents=True, exist_ok=True)
    WAREHOUSE.unlink(missing_ok=True)
    con.execute(f"ATTACH '{WAREHOUSE.as_posix()}' AS wh")
    for name, query in {**DIMENSIONS, "fact_transaction": FACT}.items():
        con.execute(f"CREATE TABLE wh.{name} AS {query}")
        log.info("%-18s %9d rows", name, prep.scalar(con, f"SELECT count(*) FROM wh.{name}"))
    code = prep.report(run_checks(con), log)
    con.execute("DETACH wh")
    return code


if __name__ == "__main__":
    sys.exit(main())
