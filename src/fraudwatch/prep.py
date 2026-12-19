"""Shared rules of the preparation pipeline (steps 02 to 09). One rule is written once, here, and reused everywhere.

It reads data/raw only. It must NEVER read data/_generator (the answer key).
Rules and decisions: docs/02_deliverables/03_quality_and_preparation.md.
"""
import duckdb

from .paths import RAW, ROOT, STAGING

CONFIG = ROOT / "config"
PERIOD_START, PERIOD_END = "2024-01-01", "2025-12-31"   # period covered by the export
EXTRACTION_DATE = "2026-01-10"                          # day of the export: nothing can happen after it
MAX_AMOUNT_EUR = 50_000                                 # plausibility limit; the largest amount below it is 5,079.17 EUR
MIN_BIRTH_DATE, ADULT_AGE = "1915-01-01", 18            # a card holder older than 110 or under 18 is an error

TRANSACTIONS = "raw_transactions"
CSV_FILES = {TRANSACTIONS: "transactions_raw.csv", "raw_customers": "customers_raw.csv", "raw_cards": "cards_raw.csv",
             "raw_merchants": "merchants_raw.csv", "raw_confirmations": "fraud_confirmations.csv"}

MACROS = r"""
CREATE OR REPLACE MACRO ts_format(s) AS CASE
    WHEN s IS NULL THEN 'missing'
    WHEN regexp_full_match(s, '\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d')  THEN 'iso_local'
    WHEN regexp_full_match(s, '\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ') THEN 'iso_utc'
    WHEN regexp_full_match(s, '\d\d/\d\d/\d{4} \d\d:\d\d')       THEN 'day_first'
    WHEN regexp_full_match(s, '\d\d-\d\d-\d\d \d\d:\d\d:\d\d')   THEN 'month_first'
    ELSE 'unknown' END;

-- Paris local time, or NULL when the date does not exist (2025-02-30)
CREATE OR REPLACE MACRO parse_ts(s) AS CASE ts_format(s)
    WHEN 'iso_local'   THEN try_strptime(s, '%Y-%m-%dT%H:%M:%S')
    WHEN 'iso_utc'     THEN timezone('Europe/Paris', timezone('UTC', try_strptime(s, '%Y-%m-%dT%H:%M:%SZ')))
    WHEN 'day_first'   THEN try_strptime(s, '%d/%m/%Y %H:%M')
    WHEN 'month_first' THEN try_strptime(s, '%m-%d-%y %H:%M:%S') END;

CREATE OR REPLACE MACRO amount_format(s) AS CASE
    WHEN s IS NULL THEN 'missing'
    WHEN regexp_full_match(s, '-?\d+(\.\d{1,2})?') THEN 'plain'
    WHEN regexp_full_match(s, '-?\d{1,3}([ .\x{00A0}\x{202F}]?\d{3})*,\d{2}([ \x{00A0}\x{202F}]?€)?') THEN 'french'
    ELSE 'unknown' END;

CREATE OR REPLACE MACRO parse_amount(s) AS CASE amount_format(s)
    WHEN 'plain'  THEN CAST(s AS DECIMAL(14,2))
    WHEN 'french' THEN CAST(replace(regexp_replace(s, '[^0-9,\-]', '', 'g'), ',', '.') AS DECIMAL(14,2)) END;

-- canonical form of a merchant name, used to detect writing variants
CREATE OR REPLACE MACRO clean_name(s) AS
    regexp_replace(regexp_replace(trim(s), '\s+', ' ', 'g'), ' SAS$', '');

-- name shown to the reader: a name written all in capitals or all in lower case gets normal capitals
CREATE OR REPLACE MACRO display_name(s) AS regexp_replace(
    CASE WHEN clean_name(s) = upper(clean_name(s)) OR clean_name(s) = lower(clean_name(s))
         THEN array_to_string(list_transform(string_split(lower(clean_name(s)), ' '), lambda w: upper(w[1]) || w[2:]), ' ')
         ELSE clean_name(s) END, '^Dab ', 'DAB ');
"""

# every reason to exclude a transaction, in order of priority (document 03)
EXCLUSIONS = [
    ("rejected: duplicate", "copy_no > 1"),
    ("quarantine: amount missing", "amt_fmt = 'missing'"),
    ("quarantine: amount not plausible", f"abs(amt) > {MAX_AMOUNT_EUR}"),
    ("quarantine: date does not exist", "ts IS NULL"),
    ("quarantine: date after extraction", f"CAST(ts AS DATE) > DATE '{EXTRACTION_DATE}'"),
]
# fate of each raw row: the first matching reason wins
FATE = "CASE " + " ".join(f"WHEN {cond} THEN '{reason}'" for reason, cond in EXCLUSIONS) + " ELSE 'delivered' END"
SIGN_FIX = "coalesce(tx_type = 'purchase' AND amt < 0, false)"                  # a purchase is never negative
VALID_BIRTH_DATE = (f"CASE WHEN try_cast(birth_date AS DATE) BETWEEN DATE '{MIN_BIRTH_DATE}' AND DATE '{EXTRACTION_DATE}' "
                    f"- INTERVAL {ADULT_AGE} YEAR THEN CAST(birth_date AS DATE) END")


def connect() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with the shared macros and the mapping tables of config/."""
    con = duckdb.connect()
    con.execute(MACROS)
    for name in ("map_channel", "map_country", "ref_country"):
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_csv('{(CONFIG / name).as_posix()}.csv', all_varchar=true, "
                    "header=true, delim=',', quote='\"')")
    return con


def load_raw(con: duckdb.DuckDBPyConnection) -> None:
    """Load the six raw files as text, without any conversion. `source_row` = position of the row in its file."""
    for table, file in CSV_FILES.items():
        con.execute(f"CREATE TABLE {table} AS SELECT row_number() OVER () AS source_row, * "
                    f"FROM read_csv('{(RAW / file).as_posix()}', all_varchar=true, header=true, quote='\"', "
                    f"delim='{';' if file == 'customers_raw.csv' else ','}')")
    con.execute(f"CREATE TABLE raw_alerts AS SELECT row_number() OVER () AS source_row, * "
                f"FROM read_json('{(RAW / 'alerts_raw.json').as_posix()}', format='newline_delimited')")


def typed_transactions(con: duckdb.DuckDBPyConnection) -> None:
    """View `t`: each raw row + its parsed values + its rank inside the same transaction_id (1 = first in the file)."""
    con.execute(f"""CREATE OR REPLACE TABLE t AS
        SELECT r.*, ts_format(r.timestamp) AS ts_fmt, parse_ts(r.timestamp) AS ts,
               amount_format(r.amount) AS amt_fmt, parse_amount(r.amount) AS amt,
               mc.channel AS channel_clean, mk.country_code AS country_clean,
               row_number() OVER (PARTITION BY r.transaction_id ORDER BY r.source_row) AS copy_no
        FROM {TRANSACTIONS} r
        LEFT JOIN map_channel mc ON mc.raw_value = r.channel
        LEFT JOIN map_country mk ON mk.raw_value = r.country
        ORDER BY r.source_row""")


def scalar(con, sql: str):
    return con.execute(sql).fetchone()[0]


def read_staging(con, table: str, name: str) -> None:
    """Open a staging file written by an earlier step."""
    path = STAGING / f"{name}.parquet"
    if not path.exists():
        raise SystemExit(f"{path.name} is missing: run the earlier steps first (python -W ignore run_pipeline.py --from 1)")
    con.execute(f"CREATE OR REPLACE VIEW {table} AS SELECT * FROM read_parquet('{path.as_posix()}')")


def write_staging(con, relation: str, name: str) -> None:
    STAGING.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({relation}) TO '{(STAGING / f'{name}.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)")


def report(checks: list[tuple[str, bool]], log) -> int:
    """Print every control as OK or FAIL. Exit code: 0 when all are OK, 1 otherwise (the pipeline then stops)."""
    for label, ok in checks:
        (log.info if ok else log.error)("CHECK %-4s | %s", "OK" if ok else "FAIL", label)
    ok = all(ok for _, ok in checks)
    log.info("result: %s", "OK" if ok else "FAIL")
    return 0 if ok else 1
