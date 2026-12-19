"""Account balance before each card transaction (the semi-additive measure of the project).
Monthly salary credit (last business day), fixed monthly debits (rent, bills: 5th), approved card debits,
merchant refunds and fraud refunds (next business day after the report, CMF L133-18). [DESIGN]"""
import numpy as np
import pandas as pd

from . import config as C


def compute_balances(tx: pd.DataFrame, cust: pd.DataFrame, bdays: np.ndarray, rng) -> pd.Series:
    """tx: final transactions with customer_id, ts, amount, tx_type, response, fraud_refund_ts (NaT if none).
    Returns balance_before aligned with tx.index."""
    approved = tx["response"] == "approved"
    flow = np.where(approved, -tx["amount"].to_numpy(), 0.0)          # refunds have negative amounts -> credit
    legit_spend = tx[approved & ~tx["is_fraud"]].groupby("customer_id")["amount"].sum()
    months = (pd.Timestamp(C.END_DATE).to_period("M") - pd.Timestamp(C.START_DATE).to_period("M")).n + 1
    spend_m = (legit_spend / months).reindex(cust["customer_id"]).fillna(0).to_numpy()
    income = cust["monthly_income_eur"].to_numpy()
    fixed = np.maximum(0.0, income - spend_m - 0.08 * income)            # what is left after card spend and savings
    start_bal = np.round(rng.lognormal(np.log(np.maximum(income, 300) * 0.8), 0.8), 2)

    bd = pd.DatetimeIndex(bdays.astype("datetime64[ns]"))
    month_starts = pd.date_range(C.START_DATE, C.END_DATE, freq="MS")
    salary_days = np.array([bd[bd.to_period("M") == m.to_period("M")].max() + pd.Timedelta(hours=6)
                            for m in month_starts], dtype="datetime64[ns]")
    fixed_days = np.array([bd[(bd >= m + pd.Timedelta(days=4))].min() + pd.Timedelta(hours=6)
                           for m in month_starts], dtype="datetime64[ns]")
    cid = cust["customer_id"].to_numpy()
    ev = [pd.DataFrame({"customer_id": np.repeat(cid, len(salary_days)), "t": np.tile(salary_days, len(cid)),
                        "delta": np.repeat(income, len(salary_days)), "row": -1}),
          pd.DataFrame({"customer_id": np.repeat(cid, len(fixed_days)), "t": np.tile(fixed_days, len(cid)),
                        "delta": -np.repeat(fixed, len(fixed_days)), "row": -1})]
    fr = tx[tx["fraud_refund_ts"].notna() & approved]
    ev.append(pd.DataFrame({"customer_id": fr["customer_id"].to_numpy(), "t": fr["fraud_refund_ts"].to_numpy(),
                            "delta": fr["amount"].to_numpy(), "row": -1}))
    ev.append(pd.DataFrame({"customer_id": tx["customer_id"].to_numpy(), "t": tx["ts"].to_numpy(),
                            "delta": flow, "row": tx.index.to_numpy()}))
    e = pd.concat(ev, ignore_index=True).sort_values(["customer_id", "t", "row"], kind="stable")
    start = pd.Series(start_bal, index=cid)
    e["after"] = e.groupby("customer_id")["delta"].cumsum() + e["customer_id"].map(start)
    card = e[e["row"] >= 0]
    before = (card["after"] - card["delta"]).round(2)
    return pd.Series(before.to_numpy(), index=card["row"].to_numpy()).reindex(tx.index)
