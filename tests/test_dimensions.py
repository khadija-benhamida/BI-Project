"""Dimension checks using tiny Parquet inputs and the project reference files."""
import importlib
import sys
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
star = importlib.import_module("07_build_star")


def test_dimensions(tmp_path):
    with duckdb.connect() as con:
        def save(name, query):
            con.sql(query).write_parquet(str(tmp_path / star.SOURCES[name]))

        customers = """SELECT 'C1' customer_pseudo_id, 'F' sex, 'Bretagne' customer_region,
                       'A' income_band, 'B' segment"""
        save("customers", customers)
        save("cards", "SELECT 'K1' card_pseudo_id, 'debit' card_type")
        save("merchants", """SELECT 'M1' merchant_id, 'Shop' merchant_name,
                             'retail' category, NULL osmp_sector""")
        tx = """SELECT 'C1' customer_pseudo_id, 'K1' card_pseudo_id, merchant_id,
                  'FR' country_code, TIMESTAMP '2024-02-29 12:00:00' tx_datetime,
                  'contactless' channel, auth_mode
                FROM (VALUES ('M1','pin'), ('M1','none'), ('UNKNOWN','none')) v(merchant_id,auth_mode)"""
        tx = f"""SELECT *, row_number() OVER ()::VARCHAR transaction_id,
            'purchase' tx_type, '25-34' age_band, NULL fraud_case_id, NULL fraud_report_date,
            'NONE' alert_action, 'pending' analyst_decision, 'test' fraud_type,
            false is_country_repaired, false is_sign_corrected, 100.00 amount_eur,
            500.00 balance_before_eur, NULL rule_score, NULL amount_ratio_usual,
            0 tx_count_prev_24h, true is_new_merchant, merchant_id='M1' is_fraud,
            auth_mode='none' is_alert, if(auth_mode='pin','approved','declined') response,
            if(auth_mode='pin',NULL,'fraud_rule') decline_reason FROM ({tx})"""
        save("transactions", tx)
        counts, totals = star.build_star(con, tmp_path)
        assert totals == (3, 3, 300)
        assert con.execute("""SELECT sum(paid_amount_eur), sum(fraud_attempt_eur),
            sum(fraud_loss_eur), sum(fraud_declined_eur), sum(fraud_alerted_eur),
            sum(is_legit_blocked::INT) FROM fact_transaction""").fetchall() == [(100,200,100,100,100,1)]
        assert con.execute("""SELECT count(*) FROM duckdb_constraints()
            WHERE table_name='fact_transaction' AND constraint_type='FOREIGN KEY'""").fetchall() == [(6,)]
        assert counts["date"] == 731
        assert counts["channel"] == counts["merchant"] == 2
        assert con.execute("SELECT DISTINCT channel_group FROM dim_channel").fetchall() == [("proximity",)]
        assert con.execute("SELECT is_holiday FROM dim_date WHERE date_key=20240714").fetchall()[0] == (True,)
        assert con.execute("SELECT merchant_key FROM dim_merchant WHERE merchant_id='UNKNOWN'").fetchall()[0] == (-1,)
        assert star.build_star(con, tmp_path) == (counts, totals)

        save("transactions", tx.replace("'K1'", "'K2'"))
        with pytest.raises(ValueError, match="dim_card: 3 unmatched"):
            star.build_star(con, tmp_path)
        save("customers", customers + " UNION ALL " + customers)
        with pytest.raises(duckdb.ConstraintException):
            star.build_star(con, tmp_path)
        assert con.execute("SELECT count(*) FROM dim_customer").fetchall()[0] == (1,)

        # Failed rebuilds must preserve both the dimension and its facts.
        assert con.execute("SELECT count(*) FROM fact_transaction").fetchall() == [(3,)]
        with pytest.raises(duckdb.ConstraintException):
            con.execute("UPDATE fact_transaction SET card_key=999 WHERE transaction_id='1'")
        save("customers", customers)
        save("transactions", tx.replace("row_number() OVER ()::VARCHAR", "'duplicate'"))
        with pytest.raises(duckdb.ConstraintException):
            star.build_star(con, tmp_path)
        refund = tx.replace("'purchase'", "'refund'").replace("100.00 amount_eur", "-25.00 amount_eur")
        save("transactions", refund + " WHERE auth_mode='pin'")
        star.build_star(con, tmp_path)
        assert con.execute("SELECT amount_eur, paid_amount_eur FROM fact_transaction").fetchall() == [(-25, 0)]


def test_source_folder(tmp_path):
    staging, clean = tmp_path / "staging", tmp_path / "clean"
    staging.mkdir()
    clean.mkdir()
    with pytest.raises(FileNotFoundError, match="FraudWatch_clean_data.zip"):
        star.source_paths(staging, clean)
    for name in star.SOURCES:
        (clean / f"{name}.parquet").touch()
    # An incomplete staging folder is never mixed with the downloaded files.
    (staging / star.SOURCES["merchants"]).touch()
    assert {p.parent for p in star.source_paths(staging, clean).values()} == {clean}
    for filename in star.SOURCES.values():
        (staging / filename).touch()
    assert {p.parent for p in star.source_paths(staging, clean).values()} == {staging}
