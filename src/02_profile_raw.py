"""Step 02 - Profile the raw files: measure every defect family BEFORE any cleaning (brief 5.3).

Reads   data/raw/ (never modified) and config/ (mapping tables). Never reads data/_generator.
Writes  docs/02_deliverables/quality/defects_before.csv      one line per defect: rows, %, euros
        docs/02_deliverables/quality/indicators_before.csv   completeness, uniqueness, validity, consistency
        docs/02_deliverables/quality/columns_before.csv      every column of the six files
        the "before" tables of docs/02_deliverables/03_quality_and_preparation.md
        logs/02_profile_raw_<date>.log                       automatic checks OK / FAIL

    python -W ignore src/02_profile_raw.py
"""
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fraudwatch import prep  # noqa: E402
from fraudwatch.io_utils import sha256  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import DOCS, RAW  # noqa: E402

OUT = DOCS / "02_deliverables" / "quality"
DOC = DOCS / "02_deliverables" / "03_quality_and_preparation.md"
TX, CU, ME, CF = "transactions_raw.csv", "customers_raw.csv", "merchants_raw.csv", "fraud_confirmations.csv"
AFTER = f"CAST(ts AS DATE) > DATE '{prep.EXTRACTION_DATE}'"
BAD_BIRTH = (f"(try_cast(birth_date AS DATE) IS NULL OR birth_date < '{prep.MIN_BIRTH_DATE}' "
             f"OR try_cast(birth_date AS DATE) > DATE '{prep.EXTRACTION_DATE}' - INTERVAL {prep.ADULT_AGE} YEAR)")

# family, defect, condition on the typed transactions `t`, decision (document 03)
TX_DEFECTS = [
    ("1 Duplicates", "same transaction_id, exact copy", "copy_no > 1 AND same_row", "reject"),
    ("1 Duplicates", "same transaction_id, other columns differ (time shifted by less than 60 s, or other format)",
     "copy_no > 1 AND NOT same_row", "reject"),
    ("2 Missing values", "merchant_id empty", "merchant_id IS NULL", "keep and flag"),
    ("2 Missing values", "country empty, merchant known", "country IS NULL AND merchant_id IS NOT NULL", "correct"),
    ("2 Missing values", "country empty, merchant unknown", "country IS NULL AND merchant_id IS NULL", "keep and flag"),
    ("2 Missing values", "amount empty", "amt_fmt = 'missing'", "quarantine"),
    ("3 Unreadable formats", "date DD/MM/YYYY HH:MM", "ts_fmt = 'day_first'", "correct"),
    ("3 Unreadable formats", "date MM-DD-YY HH:MM:SS", "ts_fmt = 'month_first'", "correct"),
    ("3 Unreadable formats", "date in UTC (Z) instead of Paris time", "ts_fmt = 'iso_utc'", "correct"),
    ("3 Unreadable formats", "amount in French notation", "amt_fmt = 'french'", "correct"),
    ("4 Out of range", "negative amount on a purchase", "tx_type = 'purchase' AND amt < 0", "correct"),
    ("4 Out of range", f"amount above {prep.MAX_AMOUNT_EUR:,} EUR", f"abs(amt) > {prep.MAX_AMOUNT_EUR}", "quarantine"),
    ("4 Out of range", "date that does not exist", "ts_fmt <> 'missing' AND ts IS NULL", "quarantine"),
    ("4 Out of range", "date after the extraction date", AFTER, "quarantine"),
    ("5 Spelling variants", "channel written differently", "channel <> channel_clean", "correct"),
    ("5 Spelling variants", "country written differently", "country <> country_clean", "correct"),
]
# file, family, defect, table, condition, decision
OTHER_DEFECTS = [
    (CU, "1 Duplicates", "same person created twice (same NIR and birth date)", "customers", "copy_no > 1", "reject"),
    (CF, "1 Duplicates", "dispute line entered twice", "confirmations", "copy_no > 1", "reject"),
    (CU, "2 Missing values", "postcode empty", "customers", "postcode IS NULL", "keep and flag"),
    (ME, "2 Missing values", "mcc empty", "raw_merchants", "mcc IS NULL", "keep and flag"),
    (CU, "4 Out of range", "impossible birth date", "customers", BAD_BIRTH, "keep and flag"),
    (ME, "5 Spelling variants", "merchant name: case, extra spaces or SAS suffix", "raw_merchants",
     "merchant_name <> clean_name(merchant_name) OR merchant_name = upper(merchant_name) "
     "OR merchant_name = lower(merchant_name)", "correct"),
]


def prepare(con) -> None:
    """Typed transactions with a flag 'exact copy of the first row', and ranked customers and disputes."""
    prep.load_raw(con)
    prep.typed_transactions(con)
    cols = [r[0] for r in con.execute(f"DESCRIBE {prep.TRANSACTIONS}").fetchall() if r[0] != "source_row"]
    same = " AND ".join(f"t.{c} IS NOT DISTINCT FROM f.{c}" for c in cols)
    con.execute(f"""CREATE TABLE copies AS SELECT t.source_row, ({same}) AS same_row
                    FROM t JOIN t f ON f.transaction_id = t.transaction_id AND f.copy_no = 1 WHERE t.copy_no > 1""")
    con.execute("CREATE VIEW tx AS SELECT t.*, coalesce(c.same_row, false) AS same_row FROM t LEFT JOIN copies c USING (source_row)")
    con.execute("""CREATE TABLE customers AS SELECT *, row_number() OVER (PARTITION BY nir, birth_date ORDER BY source_row) AS copy_no
                   FROM raw_customers""")
    con.execute("""CREATE TABLE confirmations AS SELECT *, row_number() OVER (PARTITION BY transaction_id ORDER BY source_row) AS copy_no
                   FROM raw_confirmations""")


def measure_defects(con) -> pd.DataFrame:
    """One line per defect. amount_involved_eur = sum of the absolute amounts of the rows concerned."""
    rows = []
    n_tx = prep.scalar(con, "SELECT count(*) FROM t")
    for family, defect, cond, decision in TX_DEFECTS:
        n, eur = con.execute(f"SELECT count(*), coalesce(sum(abs(amt)), 0) FROM tx WHERE {cond}").fetchone()
        rows.append((TX, family, defect, n, n_tx, 100 * n / n_tx, None if "amount empty" in defect else float(eur), decision))
    for file, family, defect, table, cond, decision in OTHER_DEFECTS:
        n = prep.scalar(con, f"SELECT count(*) FROM {table} WHERE {cond}")
        total = prep.scalar(con, f"SELECT count(*) FROM {table}")
        rows.append((file, family, defect, n, total, 100 * n / total, None, decision))
    return pd.DataFrame(rows, columns=["file", "family", "defect", "rows", "rows_in_file", "pct", "amount_involved_eur", "decision"])


def measure_indicators(con) -> pd.DataFrame:
    """Quality indicators of the transactions. Step 09 recomputes the same list after cleaning."""
    validity_date = f"ts_fmt = 'iso_local' AND ts IS NOT NULL AND NOT {AFTER}"
    validity_amount = f"amt_fmt = 'plain' AND abs(amt) <= {prep.MAX_AMOUNT_EUR} AND NOT (tx_type = 'purchase' AND amt < 0)"
    consistent_ch, consistent_co = "channel = channel_clean", "country = country_clean"
    spec = [
        ("Completeness", "merchant_id filled", "merchant_id IS NOT NULL"),
        ("Completeness", "country filled", "country IS NOT NULL"),
        ("Completeness", "amount filled", "amount IS NOT NULL"),
        ("Uniqueness", "rows with a first-seen transaction_id", "copy_no = 1"),
        ("Validity", "date readable, real and inside the period", validity_date),
        ("Validity", "amount readable, plausible, right sign", validity_amount),
        ("Consistency", "channel in the reference list", consistent_ch),
        ("Consistency", "country in the reference list (filled rows)", consistent_co),
        ("Overall", "rows without any defect", f"copy_no = 1 AND merchant_id IS NOT NULL AND {validity_date} "
                                               f"AND {validity_amount} AND {consistent_ch} AND {consistent_co}"),
    ]
    rows = []
    for ind, label, cond in spec:
        base = "country IS NOT NULL" if "filled rows" in label else "true"
        good, total = con.execute(f"SELECT count(*) FILTER (WHERE coalesce({cond}, false)), count(*) FROM t WHERE {base}").fetchone()
        rows.append((ind, label, good, total, 100 * good / total))
    return pd.DataFrame(rows, columns=["indicator", "measure", "rows_ok", "rows_total", "before_pct"])


def profile_columns(con) -> pd.DataFrame:
    """Every column of the six files: missing values, distinct values, smallest and largest text."""
    frames = []
    for table, file in {**prep.CSV_FILES, "raw_alerts": "alerts_raw.json"}.items():
        for col, typ, *_ in con.execute(f"DESCRIBE {table}").fetchall():
            if col == "source_row":
                continue
            txt = f"CAST({col} AS VARCHAR)"
            n, miss, dist, lo, hi = con.execute(
                f"SELECT count(*), count(*) - count({col}), count(DISTINCT {txt}), min({txt}), max({txt}) FROM {table}").fetchone()
            personal = col in {"first_name", "last_name", "email", "address_line", "iban", "nir", "pan", "birth_date", "siret"}
            frames.append((file, col, n, miss, 100 * miss / n, dist, *(("(hidden)",) * 2 if personal else (str(lo)[:40], str(hi)[:40]))))
    return pd.DataFrame(frames, columns=["file", "column", "rows", "missing", "missing_pct", "distinct", "min_text", "max_text"])


def run_checks(con, defects: pd.DataFrame, log) -> bool:
    """Automatic controls. A FAIL stops the pipeline: the rules no longer cover the data."""
    expected = dict(reversed(line.split()) for line in (RAW / "CHECKSUMS.txt").read_text(encoding="utf-8").splitlines())
    one = lambda sql: prep.scalar(con, sql)  # noqa: E731
    with open(RAW / TX, "rb") as f:
        lines = sum(block.count(b"\n") for block in iter(lambda: f.read(1 << 20), b"")) - 1
    orphan = lambda child, key, parent, pk="": one(  # noqa: E731
        f"SELECT count(*) FROM {child} WHERE {key} IS NOT NULL AND {key} NOT IN (SELECT {pk or key} FROM {parent})")
    dup = defects[(defects["file"] == TX) & defects["family"].str.startswith("1")]["rows"].sum()
    checks = [
        ("raw files identical to CHECKSUMS.txt", all(sha256(RAW / f) == h for f, h in expected.items())),
        ("rows loaded = lines of the file", one("SELECT count(*) FROM t") == lines),
        ("rows - duplicates = distinct transaction_id", one("SELECT count(*) - count(DISTINCT transaction_id) FROM t") == dup),
        ("every date format is known", one("SELECT count(*) FROM t WHERE ts_fmt IN ('unknown', 'missing')") == 0),
        ("every amount format is known", one("SELECT count(*) FROM t WHERE amt_fmt = 'unknown'") == 0),
        ("every channel is mapped", one("SELECT count(*) FROM t WHERE channel_clean IS NULL") == 0),
        ("every filled country is mapped", one("SELECT count(*) FROM t WHERE country IS NOT NULL AND country_clean IS NULL") == 0),
        ("country = merchant country when both are filled", one(
            "SELECT count(*) FROM t JOIN raw_merchants m USING (merchant_id) WHERE t.country_clean <> m.country") == 0),
        ("no orphan card, merchant, customer, alert, dispute", sum((
            orphan("t", "card_id", "raw_cards"), orphan("t", "merchant_id", "raw_merchants"),
            orphan("raw_cards", "customer_id", "raw_customers"), orphan("raw_alerts", "transaction_id", "t"),
            orphan("raw_confirmations", "transaction_id", "t"),
            orphan("t", "original_transaction_id", "t", "transaction_id"))) == 0),
        ("only one currency (EUR)", one("SELECT count(*) FROM t WHERE currency IS DISTINCT FROM 'EUR'") == 0),
        ("refunds are negative, withdrawals positive", one(
            "SELECT count(*) FROM t WHERE (tx_type = 'refund' AND amt > 0) OR (tx_type = 'withdrawal' AND amt < 0)") == 0),
        ("at least 4 defect families measured", defects[defects["rows"] > 0]["family"].nunique() >= 4),
    ]
    for label, ok in checks:
        (log.info if ok else log.error)("CHECK %-4s | %s", "OK" if ok else "FAIL", label)
    return all(ok for _, ok in checks)


def write_document(defects: pd.DataFrame, indicators: pd.DataFrame) -> None:
    """Refresh the two generated tables of document 03 (between the PROFILE markers)."""
    eur = lambda x: "not known" if pd.isna(x) else f"{x:,.2f}"  # noqa: E731
    lines = ["| File | Family | Defect | Rows | % of file | Amount involved (€) | Decision |", "|---|---|---|---|---|---|---|"]
    for r in defects.itertuples():
        amount = eur(r.amount_involved_eur) if r.file == TX else "–"
        lines.append(f"| {r.file.split('.')[0]} | {r.family} | {r.defect} | {r.rows:,} | {r.pct:.3f} | {amount} | {r.decision} |")
    table_ind = ["| Indicator | Measure | Before (%) | After (%) |", "|---|---|---|---|"]
    table_ind += [f"| {r.indicator} | {r.measure} | {r.before_pct:.2f} | TODO (step 09) |" for r in indicators.itertuples()]
    text = DOC.read_text(encoding="utf-8")
    for tag, block in (("DEFECTS", lines), ("INDICATORS", table_ind)):
        pattern = rf"<!-- {tag} -->.*?<!-- /{tag} -->"
        if not re.search(pattern, text, flags=re.S):
            raise RuntimeError(f"marker {tag} not found in {DOC.name}")
        body = f"<!-- {tag} -->\n" + "\n".join(block) + f"\n<!-- /{tag} -->"
        text = re.sub(pattern, lambda _: body, text, flags=re.S)
    DOC.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    log = get_logger("02_profile_raw")
    con = prep.connect()
    prepare(con)
    defects, indicators = measure_defects(con), measure_indicators(con)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, df in (("defects", defects), ("indicators", indicators), ("columns", profile_columns(con))):
        df.to_csv(OUT / f"{name}_before.csv", index=False, encoding="utf-8", float_format="%.4f", lineterminator="\n")
    for r in defects.itertuples():
        log.info("%-24s | %-20s | %-60.60s | %9d rows | %7.3f %%", r.file, r.family, r.defect, r.rows, r.pct)
    for r in indicators.itertuples():
        log.info("%-12s | %-48s | %6.2f %%", r.indicator, r.measure, r.before_pct)
    ok = run_checks(con, defects, log)
    if ok and DOC.exists():          # document 03 is kept outside the repository
        write_document(defects, indicators)
    log.info("result: %s", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
