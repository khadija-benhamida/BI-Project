"""Reconciliation must detect differences hidden by aggregate totals."""
import importlib
from pathlib import Path
import sys

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
differences = importlib.import_module("09_reconcile").differences


def test_changes_with_equal_totals():
    with duckdb.connect() as con:
        con.execute("CREATE TABLE a AS SELECT * FROM (VALUES (1, 10), (2, 20)) t(transaction_id, amount_eur)")
        con.execute("CREATE TABLE b AS SELECT * FROM a")
        assert differences(con, "a", "b", ["amount_eur"]) == 0
        con.execute("UPDATE b SET amount_eur = 30 - amount_eur")
        assert differences(con, "a", "b", ["amount_eur"]) == 2


def test_missing_replaced_and_null_values():
    with duckdb.connect() as con:
        con.execute("CREATE TABLE a AS SELECT * FROM (VALUES (1, NULL), (2, 20)) t(transaction_id, score)")
        con.execute("CREATE TABLE b AS SELECT * FROM (VALUES (1, 0), (3, 20)) t(transaction_id, score)")
        assert differences(con, "a", "b", ["score"]) == 3
