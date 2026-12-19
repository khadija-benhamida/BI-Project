"""Build a SAMPLE of the delivery file, so that the dashboard (M3) and the analysis (M4) can start before steps 03 to 08.

1. Applies the decisions of document 03 in memory, on all rows (prototype of steps 03 to 08, written with the same shared rules).
2. Controls the result against config/delivery_contract.csv, reconciles rows and euros, computes the five KPIs.
3. Writes data/sample/sample_fact_delivery.csv: every known fraud + about 2 % of the other rows.
4. Writes the data dictionary docs/02_deliverables/data_dictionary_delivery.md.

The sample has far too much fraud by construction: never quote a figure from it.

    python -W ignore tools/build_sample_delivery.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fraudwatch import contract, prep  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import DATA, DOCS, REFERENCE  # noqa: E402

SAMPLE = DATA / "sample" / "sample_fact_delivery.csv"
SAMPLE_ONE_IN = 50

# fate of each raw row (document 03): the first matching reason wins
FATE = f"""CASE WHEN copy_no > 1 THEN 'rejected: duplicate'
    WHEN amt_fmt = 'missing' THEN 'quarantine: amount missing'
    WHEN abs(amt) > {prep.MAX_AMOUNT_EUR} THEN 'quarantine: amount not plausible'
    WHEN ts IS NULL THEN 'quarantine: date does not exist'
    WHEN CAST(ts AS DATE) > DATE '{prep.EXTRACTION_DATE}' THEN 'quarantine: date after extraction'
    ELSE 'delivered' END"""

CAPITALS = "array_to_string(list_transform(string_split(lower({0}), ' '), lambda w: upper(w[1]) || w[2:]), ' ')"

PREPARE = f"""
CREATE TABLE fated AS SELECT *, {FATE} AS fate, tx_type = 'purchase' AND amt < 0 AS sign_fix,
    CASE WHEN tx_type = 'purchase' THEN abs(amt) ELSE amt END AS amount_eur FROM t;

CREATE TABLE merchants AS SELECT merchant_id, category, osmp_sector, country,
    regexp_replace(CASE WHEN n = upper(n) OR n = lower(n) THEN {CAPITALS.format('n')} ELSE n END, '^Dab ', 'DAB ') AS merchant_name
    FROM (SELECT *, clean_name(merchant_name) AS n FROM raw_merchants);

CREATE TABLE disputes AS SELECT transaction_id, dispute_id, fraud_type, CAST(report_date AS DATE) AS report_date
    FROM raw_confirmations QUALIFY row_number() OVER (PARTITION BY transaction_id ORDER BY source_row) = 1;

CREATE TABLE holders AS SELECT card_id, customer_id, card_type, region_name,
    CASE WHEN try_cast(birth_date AS DATE) BETWEEN DATE '{prep.MIN_BIRTH_DATE}'
              AND DATE '{prep.EXTRACTION_DATE}' - INTERVAL {prep.ADULT_AGE} YEAR THEN CAST(birth_date AS DATE) END AS birth_date
    FROM raw_cards JOIN raw_customers USING (customer_id);

CREATE TABLE holidays AS SELECT CAST(date AS DATE) AS day
    FROM read_csv('{(REFERENCE / "holidays_fr_metro.csv").as_posix()}', all_varchar=true, header=true);
"""

# one row per delivered transaction, before the final selection of the columns
ENRICHED = """
CREATE TABLE enriched AS SELECT f.transaction_id, coalesce(f.merchant_id, 'UNKNOWN') AS merchant_id, d.dispute_id AS fraud_case_id,
    f.ts AS tx_datetime, CAST(f.ts AS DATE) AS tx_date, hd.day IS NOT NULL AS is_holiday, f.tx_type, f.channel_clean AS channel,
    CASE WHEN f.channel_clean IN ('proximity_chip', 'contactless', 'mobile') THEN 'proximity' ELSE f.channel_clean END AS channel_group,
    f.auth_mode, f.response, coalesce(f.decline_reason, 'NOT_APPLICABLE') AS decline_reason,
    coalesce(m.merchant_name, 'UNKNOWN') AS merchant_name, coalesce(m.category, 'UNKNOWN') AS merchant_category,
    coalesce(m.osmp_sector, CASE WHEN m.merchant_id IS NULL AND f.channel_clean IN ('internet', 'moto') THEN 'UNKNOWN'
                                 ELSE 'NOT_APPLICABLE' END) AS online_sector,
    coalesce(f.country_clean, m.country, 'UNKNOWN') AS country_code, f.country IS NULL AND m.country IS NOT NULL AS is_country_repaired,
    date_diff('year', h.birth_date, f.ts) - CASE WHEN strftime(f.ts, '%m%d') < strftime(h.birth_date, '%m%d') THEN 1 ELSE 0 END AS age,
    h.region_name AS customer_region, h.card_type, h.customer_id,
    coalesce(a.action, 'NONE') AS alert_action,
    CASE WHEN a.transaction_id IS NULL THEN 'NOT_APPLICABLE' ELSE coalesce(a.analysis.decision, 'pending') END AS analyst_decision,
    coalesce(d.fraud_type, 'NOT_APPLICABLE') AS fraud_type, d.report_date AS fraud_report_date, f.sign_fix AS is_sign_corrected,
    f.amount_eur, d.transaction_id IS NOT NULL AS is_fraud, a.transaction_id IS NOT NULL AS is_alert, a.score AS rule_score,
    CAST(f.balance_before AS DECIMAL(14,2)) AS balance_before_eur,
    f.response = 'approved' AS ok, f.response = 'approved' AND f.tx_type = 'purchase' AS bought
FROM fated f LEFT JOIN merchants m USING (merchant_id) JOIN holders h USING (card_id)
LEFT JOIN disputes d USING (transaction_id) LEFT JOIN raw_alerts a USING (transaction_id) LEFT JOIN holidays hd ON hd.day = CAST(f.ts AS DATE)
WHERE f.fate = 'delivered';
"""

EXPRESSIONS = {   # columns that are not simply copied from `enriched`
    "tx_week_start": "date_trunc('week', tx_date)", "tx_year": "year(tx_date)", "tx_month": "month(tx_date)",
    "tx_weekday": "isodow(tx_date)", "tx_hour": "hour(tx_datetime)", "zone": "c.zone",
    "age_band": "CASE WHEN age IS NULL THEN 'UNKNOWN' WHEN age < 25 THEN '18-24' WHEN age < 35 THEN '25-34' WHEN age < 45 THEN '35-44' "
                "WHEN age < 55 THEN '45-54' WHEN age < 65 THEN '55-64' WHEN age < 75 THEN '65-74' ELSE '75+' END",
    "paid_amount_eur": "CASE WHEN ok AND tx_type <> 'refund' THEN amount_eur ELSE 0 END",
    "fraud_attempt_eur": "CASE WHEN is_fraud THEN amount_eur ELSE 0 END",
    "fraud_loss_eur": "CASE WHEN is_fraud AND ok THEN amount_eur ELSE 0 END",
    "fraud_declined_eur": "CASE WHEN is_fraud AND NOT ok THEN amount_eur ELSE 0 END",
    "fraud_alerted_eur": "CASE WHEN is_fraud AND is_alert THEN amount_eur ELSE 0 END",
    "is_alert_legit": "is_alert AND NOT is_fraud", "is_legit": "NOT is_fraud",
    "is_legit_blocked": "NOT is_fraud AND decline_reason = 'fraud_rule'", "model_score": "NULL",
    # behaviour of the customer: every window ends BEFORE the current row (no look into the future)
    "amount_ratio_usual": "CASE WHEN tx_type = 'purchase' AND count(*) FILTER (WHERE bought) OVER last50 >= 5 "
                          "THEN amount_eur / avg(amount_eur) FILTER (WHERE bought) OVER last50 END",
    "tx_count_prev_24h": "count(*) OVER day - 1",
    "is_new_merchant": "merchant_id <> 'UNKNOWN' AND row_number() OVER (PARTITION BY customer_id, merchant_id ORDER BY tx_datetime, transaction_id) = 1",
}
WINDOWS = """WINDOW last50 AS (PARTITION BY customer_id ORDER BY tx_datetime, transaction_id ROWS BETWEEN 50 PRECEDING AND 1 PRECEDING),
    day AS (PARTITION BY customer_id ORDER BY tx_datetime RANGE BETWEEN INTERVAL 24 HOUR PRECEDING AND CURRENT ROW)"""

KPIS = {
    "K1 fraud rate (bps)": "sum(fraud_loss_eur) / sum(paid_amount_eur) * 10000",
    "K2 detection rate (%)": "sum(fraud_alerted_eur) / sum(fraud_attempt_eur) * 100",
    "K3 useless alerts (%)": "sum(is_alert_legit) / sum(is_alert) * 100",
    "K4 net fraud loss (EUR)": "sum(fraud_loss_eur)",
    "K5 friction (per 1,000)": "sum(is_legit_blocked) / sum(is_legit) * 1000",
    "prevention rate (%)": "sum(fraud_declined_eur) / sum(fraud_attempt_eur) * 100",
}


def build_fact(con) -> None:
    """Table `fact`: all delivered rows, with exactly the columns, order and types of the contract."""
    con.execute(PREPARE)
    con.execute(ENRICHED)
    select = ",\n".join(f"CAST({EXPRESSIONS.get(r.name, r.name)} AS {contract.SQL_TYPES[r.type]}) AS {r.name}"
                        for r in contract.load().itertuples(index=False))
    con.execute(f"CREATE TABLE fact AS SELECT {select} FROM enriched JOIN ref_country c USING (country_code) {WINDOWS}")


def reconcile(con, log) -> bool:
    """rows read = delivered + excluded ; euros read + sign corrections = delivered + excluded."""
    rows = con.execute("SELECT fate, count(*), coalesce(sum(amt), 0) FROM fated GROUP BY 1 ORDER BY 1").fetchall()
    for fate, n, eur in rows:
        log.info("%-36s %9d rows %18s EUR (as read)", fate, n, f"{eur:,.2f}")
    read_n, read_eur = con.execute("SELECT count(*), sum(amt) FROM t").fetchone()
    fixes = prep.scalar(con, "SELECT coalesce(sum(amount_eur - amt), 0) FROM fated WHERE fate = 'delivered'")
    fact_n, fact_eur = con.execute("SELECT count(*), sum(amount_eur) FROM fact").fetchone()
    out_n, out_eur = con.execute("SELECT count(*), coalesce(sum(amt), 0) FROM fated WHERE fate <> 'delivered'").fetchone()
    gap_n, gap_eur = read_n - fact_n - out_n, read_eur + fixes - fact_eur - out_eur
    log.info("read %s rows, %s EUR | sign corrections %s EUR | delivered %s rows, %s EUR", f"{read_n:,}", f"{read_eur:,.2f}",
             f"{fixes:,.2f}", f"{fact_n:,}", f"{fact_eur:,.2f}")
    log.info("gap: %d rows, %s EUR", gap_n, f"{gap_eur:.2f}")
    return gap_n == 0 and gap_eur == 0


def main() -> int:
    log = get_logger("build_sample_delivery")
    con = prep.connect()
    prep.load_raw(con)
    prep.typed_transactions(con)
    build_fact(con)
    checks = contract.validate(con, "fact") + [("reconciliation: 0 row and 0.00 EUR", reconcile(con, log))]
    for name, sql in KPIS.items():
        log.info("KPI on all rows | %-26s %12.4f", name, prep.scalar(con, f"SELECT {sql} FROM fact"))

    pick = f"is_fraud = 1 OR CAST(substr(transaction_id, 3) AS BIGINT) * 7919 % 1000003 % {SAMPLE_ONE_IN} = 0"
    SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    contract.export_csv(con, f"SELECT * FROM fact WHERE {pick} ORDER BY tx_datetime, transaction_id", SAMPLE)
    columns = ", ".join(f"'{r.name}': '{contract.SQL_TYPES[r.type]}'" for r in contract.load().itertuples(index=False))
    con.execute(f"CREATE TABLE sample AS SELECT * FROM read_csv('{SAMPLE.as_posix()}', header=true, columns={{{columns}}})")
    checks += [(f"sample file read back: {label}", ok) for label, ok in contract.validate(con, "sample")]
    text = contract.to_markdown()
    (DOCS / "02_deliverables" / "data_dictionary_delivery.md").write_text(text, encoding="utf-8", newline="\n")
    for label, ok in checks:
        (log.info if ok else log.error)("CHECK %-4s | %s", "OK" if ok else "FAIL", label)
    n, fraud = con.execute("SELECT count(*), sum(is_fraud) FROM sample").fetchone()
    log.info("sample: %d rows, %d frauds, %.1f MB -> %s", n, fraud, SAMPLE.stat().st_size / 1e6, SAMPLE.relative_to(ROOT))
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
