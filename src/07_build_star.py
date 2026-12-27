"""Step 07 - Build and validate the star schema in DuckDB.

Run after step 06 with python src/07_build_star.py, or after unzipping
FraudWatch_clean_data.zip in data/clean/.
"""


import duckdb

from fraudwatch.paths import CLEAN, DELIVERY, REFERENCE, ROOT, STAGING

SQL = ROOT / "sql" / "01_create_dimensions.sql"
SOURCES = {
    "customers": "06_customers.parquet",
    "cards": "06_cards.parquet",
    "merchants": "05_merchants.parquet",
    "transactions": "06_transactions.parquet",
}
# One lookup per dimension. PRIMARY KEY and UNIQUE prevent multiple matches.
LOOKUPS = {
    "customer": "t.customer_pseudo_id = d.customer_pseudo_id",
    "card": "t.card_pseudo_id = d.card_pseudo_id",
    "merchant": "t.merchant_id = d.merchant_id",
    "country": "t.country_code = d.country_code",
    "date": "t.tx_datetime::DATE = d.full_date",
    "channel": "t.channel = d.channel AND t.auth_mode = d.auth_mode",
}


def source_paths(staging, clean=CLEAN):
    """Use the output of steps 01-06, or else the downloaded clean data.

    The four files always come from the same folder: the customer and card
    codes of two different runs do not match.
    """
    for folder, names in ((staging, SOURCES), (clean, {name: name + ".parquet" for name in SOURCES})):
        paths = {name: folder / filename for name, filename in names.items()}
        if all(path.is_file() for path in paths.values()):
            return paths
    raise FileNotFoundError(f"No complete input data. Unzip FraudWatch_clean_data.zip in {clean}, "
                            f"or run steps 01-06 to fill {staging}")


def build_star(con, staging=STAGING):
    paths = source_paths(staging)
    # Temporary views let SQL read the files without copying the source tables.
    for name, path in paths.items():
        con.read_parquet(str(path)).create_view("src_" + name, replace=True)
    con.read_csv(str(ROOT / "config/ref_country.csv"), header=True).create_view("src_countries", replace=True)
    con.read_csv(str(REFERENCE / "holidays_fr_metro.csv"), header=True).create_view("src_holidays", replace=True)

    # Rebuild all dimensions together. Never renumber keys under existing facts.
    con.execute("BEGIN")
    try:
        con.execute("DROP TABLE IF EXISTS fact_transaction")
        con.execute(SQL.read_text(encoding="utf-8"))
        counts = {}
        for name, condition in LOOKUPS.items():
            counts[name] = con.execute(f"SELECT count(*) FROM dim_{name}").fetchall()[0][0]
            unmatched = con.execute(f"""
                SELECT count(*) FROM src_transactions t
                ANTI JOIN dim_{name} d ON {condition}
            """).fetchall()[0][0]
            if unmatched:
                raise ValueError(f"dim_{name}: {unmatched} unmatched transactions")
        if counts["date"] != 731:
            raise ValueError("Expected 731 days for 2024-2025")
        if not con.execute("SELECT 1 FROM dim_country WHERE country_code='UNKNOWN'").fetchall():
            raise ValueError("Missing UNKNOWN country")
        con.execute((ROOT / "sql/02_create_fact.sql").read_text(encoding="utf-8"))
        totals = con.execute((ROOT / "sql/03_check_star.sql").read_text(encoding="utf-8")).fetchall()
        if len(set(totals)) != 1 or totals[0][0] != totals[0][1]:
            raise ValueError(f"Grain or amount mismatch: {totals}")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return counts, totals[0]


def main():
    print("Input folder:", source_paths(STAGING)["transactions"].parent)
    DELIVERY.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(DELIVERY / "fraudwatch.duckdb")) as con:
        counts, (n, ids, amount) = build_star(con)
    print(f"fact_transaction: {n:,} rows, {ids:,} distinct IDs, {amount} EUR")
    for name, rows in counts.items():
        print(f"dim_{name:<10} {rows:>7,} rows | unmatched transactions: 0")


if __name__ == "__main__":
    main()
