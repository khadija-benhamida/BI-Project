"""Fictional bank rule engine [DESIGN]: interpretable rules -> score in [0, 1] -> real-time block / alert.
The rules are deliberately imperfect (no rule on tech & cultural merchants: the W1 wave slips through)."""
import numpy as np
import pandas as pd

from . import config as C

RULES = {  # rule_id: (label, weight). Graded rules: weight x grade (grade explained in features()).
    "R01_AMOUNT_VS_HABIT": ("Amount at least 2x the customer's usual amount for this kind of payment", 0.8),
    "R02_NIGHT": ("Transaction between 00:00 and 05:59", 1.8),
    "R03_COUNTRY_SWITCH": ("Card used abroad less than 24 h after a use in another country", 1.6),
    "R04_CROSS_BORDER_EEA": ("Remote payment to an EEA merchant", 0.8),
    "R05_CROSS_BORDER_INTL": ("Remote payment to a merchant outside the EEA", 1.2),
    "R06_NO_SCA": ("Remote payment without strong authentication (non 3-D Secure)", 1.0),
    "R07_SCA_EXEMPT": ("Remote payment exempted from strong authentication", 0.4),
    "R08_HIGH_RISK_SECTOR": ("Top-up / peer-to-peer or online gaming merchant", 0.8),
    "R09_VELOCITY": ("Other card transactions in the previous 30 minutes", 1.6),
    "R10_MICRO_TEST": ("Remote micro-payment below 2 EUR (card testing)", 2.5),
    "R11_ATM_HIGH": ("ATM withdrawal of 400 EUR or more", 2.0),
    "R12_MOTO": ("Mail/telephone order (no authentication)", 2.0),
}
# Weights [DESIGN]: roughly log(likelihood ratio) shrunk by ~0.7, chosen on a debug run so that at the 1.5 %
# alert budget the rules catch about half of the frauds (precision ~1 %), like real rule engines do.
VELOCITY_WINDOW_S = 30 * 60
AUTH_CREDIT = {"sca_3ds": -1.2, "pin": -0.6, "cdcvm": -0.8}


def customer_medians(tx: pd.DataFrame) -> pd.Series:
    legit = tx[~tx["is_fraud"] & (tx["tx_type"] != "refund")]
    grp = np.where(legit["channel"] == "atm", "atm", np.where(legit["channel"].isin(["internet", "moto"]), "remote", "proximity"))
    key = legit["customer_id"].astype(str) + "|" + pd.Series(grp, index=legit.index)
    return legit.groupby(key)["amount"].median()


def features(tx: pd.DataFrame, medians: pd.Series) -> pd.DataFrame:
    """Rule hits (0/1 or graded) for every row. tx needs: customer_id, velocity_key, ts, channel, amount,
    country, zone, auth_mode, osmp_sector, tx_type."""
    f = pd.DataFrame(index=tx.index)
    grp = np.where(tx["channel"] == "atm", "atm", np.where(tx["channel"].isin(["internet", "moto"]), "remote", "proximity"))
    med = (tx["customer_id"].astype(str) + "|" + pd.Series(grp, index=tx.index)).map(medians).fillna(40.0).to_numpy()
    ratio = tx["amount"].abs().to_numpy() / np.maximum(med, 1.0)
    f["R01_AMOUNT_VS_HABIT"] = np.clip(np.log2(np.maximum(ratio, 1.0)) - 1, 0, 3.0)   # grade: 0 at 2x, 1 at 4x, 3 at 16x
    f["R02_NIGHT"] = (tx["ts"].dt.hour < 6).astype(float)
    remote = tx["channel"].isin(["internet", "moto"]).to_numpy()
    # country switch: previous proximity/ATM use of the same customer in another country less than 24 h before
    px = tx.loc[~remote, ["customer_id", "ts", "country"]].sort_values(["customer_id", "ts"])
    prev_c = px.groupby("customer_id")["country"].shift()
    prev_t = px.groupby("customer_id")["ts"].shift()
    sw = (px["country"] != "FR") & prev_c.notna() & (prev_c != px["country"]) & ((px["ts"] - prev_t) < pd.Timedelta(hours=24))
    f["R03_COUNTRY_SWITCH"] = 0.0
    f.loc[sw[sw].index, "R03_COUNTRY_SWITCH"] = 1.0
    f["R04_CROSS_BORDER_EEA"] = (remote & (tx["zone"] == "eea").to_numpy()).astype(float)
    f["R05_CROSS_BORDER_INTL"] = (remote & (tx["zone"] == "international").to_numpy()).astype(float)
    f["R06_NO_SCA"] = (tx["auth_mode"] == "non_3ds").astype(float)
    f["R07_SCA_EXEMPT"] = (tx["auth_mode"] == "3ds_exempt").astype(float)
    f["R08_HIGH_RISK_SECTOR"] = tx["osmp_sector"].isin(C.HIGH_RISK_SECTORS_IN_RULES).astype(float)
    # velocity: number of earlier transactions with the same key in the previous 30 minutes (grade capped at 3)
    codes = pd.factorize(tx["velocity_key"])[0].astype(np.int64)
    t_all = tx["ts"].values.astype("datetime64[s]").astype("int64")
    order = np.lexsort((t_all, codes))
    t = t_all[order]
    composite = codes[order] * 10**10 + (t - t.min())                   # sorted: key first, then time
    left = np.searchsorted(composite, composite - VELOCITY_WINDOW_S, side="left")
    prior = np.arange(len(composite)) - left
    vel = np.empty(len(tx))
    vel[order] = prior
    f["R09_VELOCITY"] = np.minimum(vel, 3.0)
    f["R10_MICRO_TEST"] = (remote & (tx["amount"].abs() < 2).to_numpy()).astype(float)
    f["R11_ATM_HIGH"] = ((tx["channel"] == "atm") & (tx["amount"] >= 400)).astype(float)
    f["R12_MOTO"] = (tx["channel"] == "moto").astype(float)
    return f


def score(tx: pd.DataFrame, medians: pd.Series) -> pd.DataFrame:
    """Linear predictor -> logistic score. The intercept is set so that ALERT_SHARE_TARGET of rows reach 0.5."""
    f = features(tx, medians)
    lp = np.zeros(len(tx))
    for rid, (_, w) in RULES.items():
        lp += f[rid].to_numpy() * w
    lp += tx["auth_mode"].map(AUTH_CREDIT).fillna(0.0).to_numpy()
    lp += tx["rule_noise"].to_numpy()
    scored = tx["tx_type"].to_numpy() != "refund"
    c = np.quantile(lp[scored], 1 - C.ALERT_SHARE_TARGET)
    s = 1 / (1 + np.exp(-(lp - c)))
    s[~scored] = 0.0
    return pd.DataFrame({"score": np.round(s, 4)}, index=tx.index), f


def rule_ids(f: pd.DataFrame, idx) -> pd.Series:
    """List of rules that fired, only for the given rows (alerts)."""
    names = np.array(list(RULES))
    hits = f.loc[idx].gt(0).to_numpy()
    return pd.Series([list(names[h]) for h in hits], index=idx)


def responses(tx: pd.DataFrame) -> pd.DataFrame:
    """approved / declined and decline reason from the score (+ random technical declines, fixed per row)."""
    blocked = tx["score"].to_numpy() >= C.BLOCK_SCORE
    tech = (tx["tech_u"].to_numpy() < C.TECHNICAL_DECLINE_RATE) & (tx["tx_type"].to_numpy() != "refund")
    resp = np.where(blocked | tech, "declined", "approved")
    reason = np.where(blocked, "fraud_rule", np.where(tech, "technical", ""))
    return pd.DataFrame({"response": resp, "decline_reason": reason}, index=tx.index)
