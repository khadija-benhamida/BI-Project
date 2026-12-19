"""Calibration report: every official figure of targets.py next to the value obtained in the generated data.

Conventions (written in the report):
- Only APPROVED purchases and withdrawals count as payment flows and fraud (OSMP counts executed fraud).
- 2024 and 2025 have their own overall fraud-rate targets. The fictional wave W1 is EXTRA fraud on top of 2025
  (our bank is hit harder than the national average in Q4 2025); structural checks exclude it.
- Structural fraud figures are pooled over 2024-2025 (more frauds, less noise). Rate targets of 2025 are then scaled
  by k = pooled overall target / 2025 overall target, since the allocation of fraud is the same in both years.
- Status: OK if |relative gap| <= 15 %, WARN if <= 30 % or if fewer than 30 fraudulent transactions support the
  figure (sampling noise), FAIL otherwise.
"""
import numpy as np
import pandas as pd


TOL = 0.15
MIN_N = 30
PROX = ["proximity_chip", "contactless", "mobile"]


def _status(target, obtained, n):
    if target in (None, 0) or obtained is None or (isinstance(obtained, float) and np.isnan(obtained)):
        return np.nan, "INFO"
    gap = obtained / target - 1
    if abs(gap) <= TOL:
        return gap, "OK"
    if abs(gap) <= 2 * TOL or (n is not None and n < MIN_N):
        return gap, "WARN"
    return gap, "FAIL"


def report(tx: pd.DataFrame, cust: pd.DataFrame, targets: dict) -> pd.DataFrame:
    tv = lambda k: targets[k]["value"]  # noqa: E731
    src = lambda k: targets[k]["source"]  # noqa: E731
    rows = []

    def add(group, metric, target, obtained, n=None, source="", scope=""):
        gap, status = _status(target, obtained, n)
        rows.append({"group": group, "metric": metric, "scope": scope, "target": target, "obtained": obtained,
                     "relative_gap": gap, "n_fraud_tx": n, "status": status, "source": source})

    t = tx[(tx["response"] == "approved") & tx["tx_type"].isin(["purchase", "withdrawal"])].copy()
    t["year"] = t["ts"].dt.year
    t["cg"] = np.where(t["channel"].isin(PROX), "proximity", t["channel"])
    fraud_all = t["is_fraud"]
    base = t["scenario_id"].fillna("BASE") == "BASE"              # legit rows and BASE fraud (W1 excluded)
    fv = lambda d: d.loc[d["is_fraud"], "amount"].sum()  # noqa: E731

    # ---------------- overall rates per year
    official = {2024: tv("fraud_rate_value_2024"), 2025: tv("fraud_rate_value")}
    for y in (2024, 2025):
        d = t[t["year"] == y]
        add("overall", f"fraud_rate_value_{y}" + ("_excl_W1" if y == 2025 else ""),
            official[y], fv(d[base[d.index]]) / d["amount"].sum(), int((d["is_fraud"] & base[d.index]).sum()),
            "OSMP 2025 p.17 (2025), G11 bis PDF p.16 (2024)", str(y))
    d = t[t["year"] == 2025]
    add("overall", "fraud_rate_value_2025_incl_W1", None, fv(d) / d["amount"].sum(), int(d["is_fraud"].sum()),
        "[DESIGN] national rate + fictional wave W1", "2025")

    P = t[base]                                                       # pooled 2024-2025 without W1
    tgt_pool = sum(official[y] * t.loc[t["year"] == y, "amount"].sum() for y in (2024, 2025)) / t["amount"].sum()
    k = tgt_pool / tv("fraud_rate_value")
    pool = "2024-25 excl. W1"
    F = P[P["is_fraud"]]
    pay = P[P["tx_type"] == "purchase"]
    add("overall", "fraud_rate_count_payments", tv("fraud_rate_count_payments") * k,
        pay["is_fraud"].mean(), int(pay["is_fraud"].sum()), src("fraud_rate_count_payments"), pool + " (target x k)")
    y25 = t[t["year"] == 2025]
    add("overall", "avg_card_payment_eur", tv("avg_card_payment_eur"),
        y25.loc[y25["tx_type"] == "purchase", "amount"].mean(), None, src("avg_card_payment_eur"), "2025")
    for metric, mask in (("avg_fraud_payment_eur", F["tx_type"] == "purchase"),
                         ("avg_fraud_withdrawal_eur", F["channel"] == "atm"),
                         ("avg_fraud_contactless_eur", F["channel"] == "contactless"),
                         ("avg_fraud_mobile_eur", F["channel"] == "mobile")):
        add("overall", metric, tv(metric), F.loc[mask, "amount"].mean(), int(mask.sum()), src(metric), pool)

    # ---------------- channels
    tot25 = y25["amount"].sum()
    for ch, target in tv("value_share").items():
        add("channel", f"value_share_{ch}", target, y25.loc[y25["channel"] == ch, "amount"].sum() / tot25, None,
            src("value_share"), "2025")
    for cg, target in tv("fraud_value_share").items():
        m = F["cg"] == cg
        add("channel", f"fraud_value_share_{cg}", target, F.loc[m, "amount"].sum() / F["amount"].sum(), int(m.sum()),
            src("fraud_value_share"), pool)
    for ch, target in tv("fraud_rate_channel").items():
        d = P[P["cg"] == ch] if ch == "proximity" else P[P["channel"] == ch]
        add("channel", f"fraud_rate_{ch}", target * k, fv(d) / d["amount"].sum(), int(d["is_fraud"].sum()),
            src("fraud_rate_channel"), pool + " (target x k)")

    # ---------------- geography
    for z, target in tv("zone_value_share").items():
        add("zone", f"value_share_{z}", target, y25.loc[y25["zone"] == z, "amount"].sum() / tot25, None,
            src("zone_value_share"), "2025")
    for z, target in tv("zone_fraud_share").items():
        m = F["zone"] == z
        add("zone", f"fraud_share_{z}", target, F.loc[m, "amount"].sum() / F["amount"].sum(), int(m.sum()),
            src("zone_fraud_share"), pool)
    for z, target in tv("zone_fraud_rate").items():
        d = P[P["zone"] == z]
        add("zone", f"fraud_rate_{z}", target * k, fv(d) / d["amount"].sum(), int(d["is_fraud"].sum()),
            src("zone_fraud_rate"), pool + " (target x k)")
    dom = P[P["zone"] == "domestic"]
    dom_f = dom[dom["is_fraud"]]
    remote = dom_f["channel"].isin(["internet", "moto"])
    add("zone", "domestic_remote_share_of_domestic_fraud", tv("domestic_remote_share_of_domestic_fraud"),
        dom_f.loc[remote, "amount"].sum() / dom_f["amount"].sum(), int(len(dom_f)),
        src("domestic_remote_share_of_domestic_fraud"), pool)
    d25 = y25[y25["zone"] == "domestic"]
    add("zone", "domestic_remote_share_of_domestic_value", tv("domestic_remote_share_of_domestic_value"),
        d25.loc[d25["channel"].isin(["internet", "moto"]), "amount"].sum() / d25["amount"].sum(), None,
        src("domestic_remote_share_of_domestic_value"), "2025")
    ls = dom_f["fraud_type"] == "lost_stolen"
    add("zone", "domestic_lost_stolen_share_of_domestic_fraud", tv("domestic_lost_stolen_share_of_domestic_fraud"),
        dom_f.loc[ls, "amount"].sum() / dom_f["amount"].sum(), int(ls.sum()),
        src("domestic_lost_stolen_share_of_domestic_fraud"), pool)
    dr = dom[dom["channel"].isin(["internet", "moto"])]
    add("zone", "domestic_remote_fraud_rate", tv("domestic_remote_fraud_rate") * k, fv(dr) / dr["amount"].sum(),
        int(dr["is_fraud"].sum()), src("domestic_remote_fraud_rate"), pool + " (target x k)")

    # ---------------- fraud type
    ftype = F["fraud_type"].replace({"not_received": "other", "counterfeit": "other"})
    for ty, target in tv("fraud_type_share").items():
        m = ftype == ty
        add("fraud_type", f"type_share_{ty}", target, F.loc[m, "amount"].sum() / F["amount"].sum(), int(m.sum()),
            src("fraud_type_share"), pool)

    # ---------------- authentication (domestic internet)
    di = dom[dom["channel"] == "internet"]
    for a, target in tv("domestic_internet_rate_by_auth").items():
        d = di[di["auth_mode"] == a]
        add("authentication", f"domestic_internet_rate_{a}", target * k, fv(d) / d["amount"].sum(),
            int(d["is_fraud"].sum()), src("domestic_internet_rate_by_auth"), pool + " (target x k)")
    add("authentication", "domestic_internet_fraud_rate", tv("domestic_internet_fraud_rate") * k,
        fv(di) / di["amount"].sum(), int(di["is_fraud"].sum()), src("domestic_internet_fraud_rate"), pool + " (target x k)")

    # ---------------- sectors
    dif = di[di["is_fraud"]]
    for s, target in tv("sector_fraud_share_domestic_internet").items():
        m = dif["osmp_sector"] == s
        add("sector", f"fraud_share_{s}", target, dif.loc[m, "amount"].sum() / dif["amount"].sum(), int(m.sum()),
            src("sector_fraud_share_domestic_internet"), pool + ", domestic internet")
    for s, target in tv("sector_fraud_rate_domestic_remote").items():
        d = dr[dr["osmp_sector"] == s]
        add("sector", f"fraud_rate_{s}", target * k, fv(d) / d["amount"].sum(), int(d["is_fraud"].sum()),
            src("sector_fraud_rate_domestic_remote"), pool + ", domestic remote (target x k)")

    # ---------------- normal behaviour (2025, all customer attempts, approved or not)
    a25 = tx[(tx["ts"].dt.year == 2025) & ~tx["is_fraud"] & tx["tx_type"].isin(["purchase", "withdrawal"])]
    n_cards = len(cust)
    purch = a25[a25["tx_type"] == "purchase"]
    add("behaviour", "payments_per_card_year", tv("payments_per_card_year"), len(purch) / n_cards, None,
        src("payments_per_card_year"), "2025")
    wd = a25[a25["tx_type"] == "withdrawal"]
    add("behaviour", "withdrawals_per_card_year", tv("withdrawals_per_card_year"), len(wd) / n_cards, None,
        src("withdrawals_per_card_year"), "2025")
    add("behaviour", "avg_withdrawal_eur", tv("avg_withdrawal_eur"), wd["amount"].mean(), None, src("avg_withdrawal_eur"), "2025")
    tap = purch["channel"].isin(["contactless", "mobile"])
    add("behaviour", "avg_contactless_eur (incl. mobile)", tv("avg_contactless_eur"), purch.loc[tap, "amount"].mean(), None,
        src("avg_contactless_eur"), "2025 (target 2024)")
    add("behaviour", "contactless_share_count (incl. mobile)", tv("contactless_share_count"), tap.mean(), None,
        src("contactless_share_count"), "2025 (target 2024)")
    for ch, key in (("internet", "avg_internet_eur"), ("moto", "avg_moto_eur")):
        add("behaviour", key, tv(key), purch.loc[purch["channel"] == ch, "amount"].mean(), None, src(key), "2025 (target 2024)")
    mix = cust["card_type"].value_counts(normalize=True)
    for ct, target in tv("card_type_mix").items():
        add("behaviour", f"card_type_share_{ct}", target, float(mix.get(ct, 0.0)), None, src("card_type_mix"), "customers")
    out = pd.DataFrame(rows)
    out.attrs["k"] = k
    return out


def to_markdown(rep: pd.DataFrame) -> str:
    lines = [f"Pooled-rate scaling factor k = {rep.attrs.get('k', float('nan')):.4f}", "",
             "| group | metric | scope | target | obtained | gap | n fraud tx | status |", "|---|---|---|---|---|---|---|---|"]
    for r in rep.itertuples(index=False):
        def f(x):
            if x is None or (isinstance(x, float) and np.isnan(x)):
                return ""
            return f"{x:.6g}"
        gap = "" if pd.isna(r.relative_gap) else f"{r.relative_gap:+.1%}"
        n = "" if pd.isna(r.n_fraud_tx) else str(int(r.n_fraud_tx))
        lines.append(f"| {r.group} | {r.metric} | {r.scope} | {f(r.target)} | {f(r.obtained)} | {gap} | {n} | {r.status} |")
    counts = rep["status"].value_counts().to_dict()
    lines += ["", "Status counts: " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))]
    return "\n".join(lines)
