"""Reconcile raw records, exclusions and the actual Tableau CSV using exact cents."""
import csv

from fraudwatch import contract, prep
from fraudwatch.paths import DELIVERY, DOCS, QUARANTINE, RAW, REJECTS, ROOT, STAGING

REPORT = DOCS / "02_deliverables/quality/final_reconciliation.csv"


def differences(con, left, right, fields):
    """Count missing IDs and changed values, including changes to or from NULL."""
    changed = " OR ".join(f"a.{name} IS DISTINCT FROM b.{name}" for name in fields)
    return prep.scalar(con, f"""
        SELECT count(*) FROM {left} a FULL JOIN {right} b USING (transaction_id)
        WHERE a.transaction_id IS NULL OR b.transaction_id IS NULL OR {changed}
    """)


def reconcile(con):
    con.execute("CREATE TABLE raw AS SELECT row_number() OVER () AS source_row, "
                "transaction_id, tx_type, parse_amount(amount) AS amt "
                "FROM read_csv(?, header=true, all_varchar=true, delim=',')",
                [str(RAW / "transactions_raw.csv")])
    for name, folder in (("rejected", REJECTS), ("quarantine", QUARANTINE)):
        con.execute(f"""CREATE TABLE {name} AS SELECT source_row::BIGINT AS source_row,
            transaction_id, reason, amount_read_eur::DECIMAL(14,2) AS amt
            FROM read_csv(?, header=true, all_varchar=true)""", [str(folder / "transactions.csv")])
    for name, number in (("clean", "05"), ("enriched", "06")):
        con.read_parquet(str(STAGING / f"{number}_transactions.parquet")).create_view(name)
    db = (DELIVERY / "fraudwatch.duckdb").as_posix().replace("'", "''")
    con.execute(f"ATTACH '{db}' AS warehouse (READ_ONLY)")
    con.execute("SET search_path='memory.main,warehouse.main'")
    con.execute("CREATE VIEW projected AS " + (ROOT / "sql/04_delivery.sql").read_text(encoding="utf-8"))
    spec = contract.load()
    path = DELIVERY / "fact_delivery.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        if next(csv.reader(stream)) != list(spec.name):
            raise ValueError("CSV header differs from the delivery contract")
    types = {r.name: contract.SQL_TYPES[r.type] for r in spec.itertuples(index=False)}
    con.execute(f"CREATE TABLE delivered AS SELECT * FROM read_csv(?, header=true, columns={types})",
                [str(path)])

    # source_row distinguishes copies sharing the same transaction_id.
    con.execute("""CREATE TABLE decisions AS
        SELECT source_row, transaction_id, amount_eur AS amt, 'clean' AS kind FROM clean
        UNION ALL SELECT source_row, transaction_id, amt, 'rejected' FROM rejected
        UNION ALL SELECT source_row, transaction_id, amt, 'quarantine' FROM quarantine""")
    errors = con.execute(f"""
        WITH expected AS (SELECT *, CASE WHEN {prep.SIGN_FIX} THEN -amt ELSE amt END AS corrected FROM raw)
        SELECT count(*) FROM expected r FULL JOIN decisions d USING (source_row)
        WHERE r.source_row IS NULL OR d.source_row IS NULL
           OR r.transaction_id IS DISTINCT FROM d.transaction_id
           OR d.amt IS DISTINCT FROM (CASE WHEN kind='clean' THEN corrected ELSE r.amt END)
    """).fetchall()[0][0]
    errors += prep.scalar(con, "SELECT count(*) - count(DISTINCT source_row) FROM decisions")
    n, eur = con.execute("SELECT count(*), sum(amt) FROM raw").fetchall()[0]
    fix = prep.scalar(con, f"""SELECT coalesce(sum(-2 * amt), 0)
        FROM raw SEMI JOIN clean USING (source_row) WHERE {prep.SIGN_FIX}""")
    rows = [("raw", n, eur, 0), ("sign_correction", 0, fix, 0)]
    eur += fix
    for name in ("rejected", "quarantine"):
        for reason, count, value in con.execute(f"""SELECT reason, count(*), coalesce(sum(amt), 0)
                FROM {name} GROUP BY reason ORDER BY reason""").fetchall():
            rows.append((f"{name}: {reason}", -count, -value, int(not reason)))
            n -= count
            eur -= value
    rows.append(("expected", n, eur, errors + int(n <= 0)))

    previous = None
    for table in ("clean", "enriched", "fact_transaction", "projected", "delivered"):
        size, ids, amount = con.execute(f"""
            SELECT count(*), count(DISTINCT transaction_id), sum(amount_eur) FROM {table}
        """).fetchall()[0]
        fields = list(spec.name[1:]) if table == "delivered" else ["amount_eur"]
        if table == "fact_transaction":
            fields += ["is_fraud", "is_alert", "response", "tx_type", "fraud_case_id"]
        changed = differences(con, previous, table, fields) if previous else 0
        rows.append((table, size, amount, changed + size - ids + int((size, amount) != (n, eur))))
        previous = table
    rows.append(("gap", n - size, eur - (amount or 0), sum(r[3] for r in rows)))
    return rows


def main():
    with prep.connect() as con:
        rows = reconcile(con)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["stage", "rows", "amount_eur", "issues"])
        writer.writerows(rows)
    print(REPORT, rows[-1])
    if any(rows[-1][1:]):
        raise SystemExit("Reconciliation failed")


if __name__ == "__main__":
    main()
