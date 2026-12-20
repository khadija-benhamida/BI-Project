"""Step 08 - Export and verify the Tableau CSV without changing the star."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from fraudwatch import contract
from fraudwatch.paths import DELIVERY, ROOT


def export(con, target):
    spec = contract.load()
    query = (ROOT / "sql/04_delivery.sql").read_text(encoding="utf-8")
    con.execute("CREATE TEMP VIEW ref_country AS SELECT country_code FROM dim_country")
    con.execute("CREATE TEMP TABLE delivery AS " + query)
    checks = contract.validate(con, "delivery")
    failures = [label for label, ok in checks if not ok]
    if failures:
        raise ValueError(f"Delivery contract violations: {failures}")
    totals = "SELECT count(*), sum(amount_eur), sum(fraud_loss_eur) FROM "
    expected = con.execute(totals + "fact_transaction").fetchall()
    if not expected[0][0] or con.execute(totals + "delivery").fetchall() != expected:
        raise ValueError("Empty delivery or mismatch with fact_transaction")

    # Publish only after reading back the complete file with the contractual types.
    with TemporaryDirectory(dir=target.parent) as folder:
        path = Path(folder) / target.name
        contract.export_csv(con, "SELECT * FROM delivery ORDER BY tx_datetime, transaction_id", path)
        with path.open(encoding="utf-8", newline="") as stream:
            if next(csv.reader(stream)) != list(spec.name):
                raise ValueError("Unexpected CSV header")
        types = {r.name: contract.SQL_TYPES[r.type] for r in spec.itertuples(index=False)}
        actual = con.execute(totals + f"read_csv(?, header=true, columns={types})", [str(path)]).fetchall()
        if actual != expected:
            raise ValueError("CSV totals differ from the star")
        path.replace(target)
    print(f"{len(checks)} checks OK, {len(spec)} columns, rows / amount / loss: {expected[0]}")


def main():
    with duckdb.connect(str(DELIVERY / "fraudwatch.duckdb"), read_only=True) as con:
        export(con, DELIVERY / "fact_delivery.csv")


if __name__ == "__main__":
    main()
