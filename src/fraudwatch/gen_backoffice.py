"""Back-office: analyst review of alerts, case report dates (customer claim or bank detection),
fraud confirmations file and refunds (next business day, CMF L133-18). [DESIGN except the legal rules]"""
import numpy as np
import pandas as pd

from . import config as C
from .gen_calendar import next_business_day

EXTRACTION_END = pd.Timestamp(C.EXTRACTION_DATE) + pd.Timedelta(hours=23, minutes=59, seconds=59)


def analyst_reviews(tx: pd.DataFrame, rng) -> pd.DataFrame:
    """One alert per transaction whose score reaches ALERT_SCORE."""
    a = tx[tx["score"] >= C.ALERT_SCORE].copy()
    a["created_at"] = a["ts"] + pd.Timedelta(seconds=1)
    a["action"] = np.where(a["decline_reason"] == "fraud_rule", "real_time_block", "review")
    hours = rng.lognormal(np.log(3.0), 1.0, size=len(a))
    a["decided_at"] = a["created_at"] + pd.to_timedelta(hours * 3600, unit="s")
    u = rng.uniform(size=len(a))
    fraud = a["is_fraud"].to_numpy()
    decision = np.where(fraud, np.where(u < C.ANALYST_DETECTS_FRAUD, "confirmed_fraud", "false_positive"),
                        np.where(u < C.ANALYST_WRONG_CONFIRM, "confirmed_fraud", "false_positive"))
    decision = np.where(a["decided_at"] > EXTRACTION_END, "pending", decision)
    a["decision"] = decision
    a.loc[a["decision"] == "pending", "decided_at"] = pd.NaT
    a["analyst_team"] = np.where(a["created_at"].dt.hour.between(8, 19), "FRAUD_OPS_DAY", "FRAUD_OPS_NIGHT")
    return a


def case_reports(cases: pd.DataFrame, tx: pd.DataFrame, alerts: pd.DataFrame) -> pd.DataFrame:
    """Report time of each case = earliest of the customer's claim and the bank's own confirmation."""
    conf = alerts[(alerts["decision"] == "confirmed_fraud") & alerts["is_fraud"]]
    bank = conf.groupby("case_id")["decided_at"].min()
    c = cases.set_index("case_id").copy()
    c["report_bank"] = bank.reindex(c.index)
    c["report_time"] = c[["report_customer", "report_bank"]].min(axis=1)
    c["report_source"] = np.where(c["report_bank"].notna() & ((c["report_customer"].isna()) |
                                                                (c["report_bank"] <= c["report_customer"])),
                                  "bank_detection", np.where(c["report_customer"].notna(), "customer_claim", ""))
    return c.reset_index()


def fraud_refund_times(tx: pd.DataFrame, cases: pd.DataFrame, bdays) -> pd.Series:
    """Refund of approved fraudulent debits: next business day after the report (CMF L133-18)."""
    rep = tx["case_id"].map(cases.set_index("case_id")["report_time"])
    out = pd.Series(pd.NaT, index=tx.index, dtype="datetime64[ns]")
    ok = rep.notna() & (tx["response"] == "approved") & tx["is_fraud"]
    out[ok] = next_business_day(rep[ok], bdays) + pd.Timedelta(hours=6, minutes=30)
    return out


def confirmations(tx: pd.DataFrame, cases: pd.DataFrame) -> pd.DataFrame:
    """Disputes back-office export: only cases reported on or before the extraction date are known."""
    c = cases.set_index("case_id")
    f = tx[tx["is_fraud"]].copy()
    f["report_time"] = f["case_id"].map(c["report_time"])
    f["report_source"] = f["case_id"].map(c["report_source"])
    f = f[f["report_time"].notna() & (f["report_time"] <= EXTRACTION_END)]
    out = pd.DataFrame({
        "dispute_id": "DP" + f["case_id"].str[2:],
        "transaction_id": f["transaction_id"],
        "report_date": f["report_time"].dt.strftime("%Y-%m-%d"),
        "fraud_type": f["fraud_type"],
        "source": f["report_source"],
        "amount_claimed": np.where(f["response"] == "approved", f["amount"], 0.0).round(2),
        "refund_date": f["fraud_refund_ts"].dt.strftime("%Y-%m-%d").where(f["fraud_refund_ts"] <= EXTRACTION_END, ""),
    })
    return out.sort_values(["report_date", "dispute_id", "transaction_id"]).reset_index(drop=True)
