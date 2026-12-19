"""Tests of the shared preparation rules and of the delivery contract."""
import logging
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fraudwatch import contract, prep, pseudonym  # noqa: E402


@pytest.fixture(scope="module")
def con():
    return prep.connect()


@pytest.mark.parametrize("text, expected", [
    ("2025-12-31T14:05:09", datetime(2025, 12, 31, 14, 5, 9)),
    ("2025-12-31T13:05:09Z", datetime(2025, 12, 31, 14, 5, 9)),     # UTC, winter: +1 h
    ("2025-07-01T22:30:00Z", datetime(2025, 7, 2, 0, 30)),          # UTC, summer: +2 h, next day
    ("05/12/2025 14:05", datetime(2025, 12, 5, 14, 5)),             # slash = day first
    ("12-05-25 14:05:09", datetime(2025, 12, 5, 14, 5, 9)),         # dash and 2-digit year = month first
    ("2025-02-30T10:00:00", None), ("2025-13-05T10:00:00", None), ("hello", None), (None, None),
])
def test_parse_ts(con, text, expected):
    assert con.execute("SELECT parse_ts(CAST(? AS VARCHAR))", [text]).fetchone()[0] == expected


@pytest.mark.parametrize("text, expected", [
    ("1234.50", "1234.50"), ("-13.82", "-13.82"), ("1234,50", "1234.50"), ("1 234,50 €", "1234.50"),
    ("1.234,50", "1234.50"), ("-69,99 €", "-69.99"), ("12abc", None), ("1,2,3", None), (None, None),
])
def test_parse_amount(con, text, expected):
    got = con.execute("SELECT parse_amount(CAST(? AS VARCHAR))", [text]).fetchone()[0]
    assert got == (None if expected is None else Decimal(expected))


def test_mappings_are_consistent(con):
    assert prep.scalar(con, "SELECT count(*) - count(DISTINCT raw_value) FROM map_channel") == 0
    assert prep.scalar(con, "SELECT count(*) - count(DISTINCT raw_value) FROM map_country") == 0
    assert prep.scalar(con, "SELECT count(*) FROM map_country WHERE country_code NOT IN (SELECT country_code FROM ref_country)") == 0


def test_pipeline_never_reads_the_answer_key():
    for path in (*sorted((ROOT / "src").glob("0[2-9]_*.py")), ROOT / "src/fraudwatch/quality.py", ROOT / "src/fraudwatch/prep.py", ROOT / "src/fraudwatch/contract.py",
                 ROOT / "src/fraudwatch/pseudonym.py"):
        code = path.read_text(encoding="utf-8")
        assert "GENERATOR" not in code and "_answer_key" not in code and "truth" not in code, path.name


def test_sample_respects_the_contract_and_errors_are_detected(con):
    sample = ROOT / "data/sample/sample_fact_delivery.csv"
    if not sample.exists():
        pytest.skip("run src/08_delivery_file.py first")
    columns = ", ".join(f"'{r.name}': '{contract.SQL_TYPES[r.type]}'" for r in contract.load().itertuples(index=False))
    con.execute(f"CREATE TABLE s AS SELECT * FROM read_csv('{sample.as_posix()}', header=true, columns={{{columns}}})")
    assert [label for label, ok in contract.validate(con, "s") if not ok] == []
    # deliberate failures: the validator must see them
    for change in ("channel = 'e-com'", "merchant_name = 'x@example.com'", "age_band = ' '", "fraud_loss_eur = fraud_loss_eur + 1",
                   "transaction_id = 'TX000000001'"):
        con.execute("CREATE OR REPLACE TABLE bad AS SELECT * FROM s LIMIT 100")
        con.execute(f"UPDATE bad SET {change}")
        assert not all(ok for _, ok in contract.validate(con, "bad")), change


@pytest.mark.parametrize("row, expected", [
    ("1, 'plain', 20.0, TIMESTAMP '2025-03-01 10:00:00'", "delivered"),
    ("2, 'plain', 20.0, TIMESTAMP '2025-03-01 10:00:00'", "rejected: duplicate"),
    ("2, 'plain', 99990.0, NULL", "rejected: duplicate"),                                 # the first reason wins
    ("1, 'missing', NULL, TIMESTAMP '2025-03-01 10:00:00'", "quarantine: amount missing"),
    ("1, 'plain', 50000.0, TIMESTAMP '2025-03-01 10:00:00'", "delivered"),                # the limit itself is accepted
    ("1, 'plain', -50000.01, TIMESTAMP '2025-03-01 10:00:00'", "quarantine: amount not plausible"),
    ("1, 'plain', 20.0, NULL", "quarantine: date does not exist"),
    ("1, 'plain', 20.0, TIMESTAMP '2026-01-10 23:59:59'", "delivered"),                   # the day of the export
    ("1, 'plain', 20.0, TIMESTAMP '2026-01-11 00:00:00'", "quarantine: date after extraction"),
])
def test_each_row_has_one_fate(con, row, expected):
    sql = f"SELECT {prep.FATE} FROM (SELECT * FROM (VALUES ({row})) v(copy_no, amt_fmt, amt, ts))"
    assert prep.scalar(con, sql) == expected


@pytest.mark.parametrize("raw, shown", [
    ("  brasserie   du port ", "Brasserie Du Port"), ("BOULANGERIE MARTIN SAS", "Boulangerie Martin"),
    ("DAB LYON", "DAB Lyon"), ("Café de la Gare", "Café de la Gare"),
])
def test_merchant_names(con, raw, shown):
    assert con.execute("SELECT display_name(CAST(? AS VARCHAR))", [raw]).fetchone()[0] == shown


def test_a_failed_control_stops_the_pipeline():
    log = logging.getLogger("test")
    assert prep.report([("fine", True)], log) == 0
    assert prep.report([("fine", True), ("deliberate failure", False)], log) == 1


def test_pseudonyms_are_stable_and_need_the_key():
    a = pseudonym.table(["CU000001", "CU000002"], "CUS", b"key one")
    assert a.equals(pseudonym.table(["CU000001", "CU000002"], "CUS", b"key one"))
    assert a["pseudo_id"].str.fullmatch(r"CUS_[0-9a-f]{16}").all()
    assert not set(a["pseudo_id"]) & set(pseudonym.table(["CU000001", "CU000002"], "CUS", b"key two")["pseudo_id"])
