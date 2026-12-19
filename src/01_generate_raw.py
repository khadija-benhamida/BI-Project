"""Step 1 of the FraudWatch pipeline: generate the synthetic raw files (the "source systems").

Usage, from the project root with the project venv:
    python -W ignore src/01_generate_raw.py                                  # full run -> data/raw
    python -W ignore src/01_generate_raw.py --customers 600 --out <folder>   # quick debug run elsewhere

Outputs
    data/raw/            customers_raw.csv, cards_raw.csv, merchants_raw.csv, transactions_raw.csv,
                         alerts_raw.json, fraud_confirmations.csv (+ CHECKSUMS.txt); read-only after writing
    data/_generator/     ground truth, answer key, calibration report, run manifest.
                         NEVER an input of the cleaning pipeline (it is the teacher's correction sheet).
"""
import argparse
import json
import platform
import sys
import time
from collections import defaultdict
from importlib.metadata import version as pkg_version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from fraudwatch import __version__  # noqa: E402
from fraudwatch import calibration, defects, gen_backoffice, gen_balance, gen_calendar, gen_fraud, gen_legit  # noqa: E402
from fraudwatch import config as C  # noqa: E402
from fraudwatch import gen_merchants, gen_people, rules  # noqa: E402
from fraudwatch.io_utils import freeze, make_writable, sha256, write_checksums  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import DATA, REFERENCE, ensure_dirs  # noqa: E402
from fraudwatch.targets import TARGETS  # noqa: E402

NOISE_SD = 0.6                       # [DESIGN] random part of the rule score (what the rules cannot see)
STREAMS = ["customers", "merchants", "legit", "fraud", "legit_noise", "cards", "balance", "defects"]
EXTRACTION_END = gen_backoffice.EXTRACTION_END


# ---------------------------------------------------------------------------------------------- fraud pass
def cell_of(cases: pd.DataFrame) -> pd.Series:
    """Budget cell of each case: (zone, channel group) for base fraud, ('W1', 'internet') for the wave."""
    c = cases.set_index("case_id")
    return pd.Series([(z, g) if s == "BASE" else ("W1", "internet")
                      for z, g, s in zip(c["zone"], c["cgroup"], c["scenario_id"])], index=c.index)


def give_up(tx: pd.DataFrame, rng) -> pd.DataFrame:
    """After a real-time block, half of the fraudsters stop trying with that card."""
    f = tx[tx["is_fraud"]]
    first_block = f[f["decline_reason"] == "fraud_rule"].groupby("case_id")["ts"].min()
    quit_cases = first_block.index[rng.uniform(size=len(first_block)) < C.ATTACKER_GIVE_UP_AFTER_DECLINE]
    fb = f["case_id"].map(first_block[first_block.index.isin(quit_cases)])
    drop = f.index[(f["ts"] > fb).fillna(False).to_numpy(dtype=bool)]
    return tx.drop(index=drop)


def opposition(tx: pd.DataFrame, cases: pd.DataFrame) -> pd.DataFrame:
    """Once a case is reported (customer claim or bank detection) the card is opposed: the next attempt is
    declined 'card_opposed' and the fraudster stops."""
    f = tx[tx["is_fraud"]]
    rep = f["case_id"].map(cases.set_index("case_id")["report_time"])
    after = (f["ts"] > rep).fillna(False).to_numpy(dtype=bool)
    if after.any():
        fa = f[after].sort_values(["case_id", "ts"])
        first = ~fa["case_id"].duplicated().to_numpy()
        tx.loc[fa.index[first], "response"] = "declined"
        tx.loc[fa.index[first], "decline_reason"] = "card_opposed"
        tx = tx.drop(index=fa.index[~first])
    return tx


def fraud_pass(ctx: dict, inflate, log):
    rng = np.random.default_rng(ctx["ss_fraud"])
    fac = gen_fraud.CaseFactory(ctx["cust"], ctx["merchants"], ctx["cal"], ctx["abroad"], ctx["prop"], TARGETS, rng)
    cases, fr = fac.generate(ctx["alloc"], ctx["budget"], inflate, ctx["wave_budget"], ctx["wave_m"])
    legit = ctx["legit"]
    fr.index = np.arange(len(legit), len(legit) + len(fr))
    fr["rule_noise"] = rng.normal(0, NOISE_SD, len(fr))
    fr["tech_u"] = rng.uniform(size=len(fr))
    fr["velocity_key"] = np.where(fr["intercepted"], "G" + fr["case_id"], fr["customer_id"])
    cells = cell_of(cases)
    gen_value = fr.groupby(fr["case_id"].map(cells))["amount"].sum()
    tx = pd.concat([legit, fr])
    tx["zone"] = gen_legit.zone_of(tx["country"])
    sc, feats = rules.score(tx, ctx["medians"])
    tx["score"] = sc["score"]
    resp = rules.responses(tx)
    tx["response"] = resp["response"]
    tx["decline_reason"] = resp["decline_reason"]
    tx = give_up(tx, rng)
    alerts = gen_backoffice.analyst_reviews(tx, rng)
    cases = gen_backoffice.case_reports(cases, tx, alerts)
    tx = opposition(tx, cases)
    alerts = alerts[alerts.index.isin(tx.index)]
    log.info("  fraud pass: %d cases, %d fraud rows kept, %d alerts", len(cases), int(tx["is_fraud"].sum()), len(alerts))
    return tx, cases, alerts, feats, gen_value, cells


def new_inflate(tx, gen_value, cells):
    """Generated value / approved value per budget cell (declines and give-ups are compensated in pass 2)."""
    f = tx[tx["is_fraud"] & (tx["response"] == "approved")]
    appr = f.groupby(f["case_id"].map(cells))["amount"].sum()
    by_group = defaultdict(lambda: [0.0, 0.0])
    for cell, g in gen_value.items():
        by_group[cell[1]][0] += g
        by_group[cell[1]][1] += appr.get(cell, 0.0)
    inflate = defaultdict(lambda: 1.25)
    for cell, g in gen_value.items():
        if g >= 1500 and appr.get(cell, 0) > 0:
            ratio = appr[cell] / g
        else:
            gg, aa = by_group[cell[1]]
            ratio = aa / gg if gg and aa else 0.8
        inflate[cell] = float(np.clip(1 / ratio, 1.0, 4.0))
    return inflate


# ---------------------------------------------------------------------------------------------- after the passes
def lost_stolen_windows(tx: pd.DataFrame, cases: pd.DataFrame) -> pd.Index:
    """Legit rows while the customer's card is in a thief's hands (theft -> opposition): they cannot exist."""
    ls = cases[cases["fraud_type"] == "lost_stolen"]
    legit = tx[~tx["is_fraud"] & tx["customer_id"].isin(ls["customer_id"])]
    drop = []
    for c in ls.itertuples(index=False):
        end = c.report_time if pd.notna(c.report_time) else c.t0 + pd.Timedelta(days=1)
        sub = legit[legit["customer_id"] == c.customer_id]
        drop.append(sub.index[(sub["ts"] >= c.t0 - pd.Timedelta(minutes=30)) & (sub["ts"] <= end)])
    return pd.Index(np.concatenate(drop)) if drop else pd.Index([])


def card_events(cases: pd.DataFrame) -> pd.DataFrame:
    """Oppositions (also those after the extraction date: card_status() hides them in the export)."""
    ev = cases[cases["report_time"].notna()]
    return pd.DataFrame({"customer_id": ev["customer_id"], "end_time": ev["report_time"], "reason": ev["fraud_type"],
                         "intercepted_card": ev["intercepted"], "event_start": ev["t0"], "case_id": ev["case_id"]})


def assign_all_cards(tx: pd.DataFrame, cards: pd.DataFrame, cases: pd.DataFrame) -> pd.Series:
    out = pd.Series(None, index=tx.index, dtype=object)
    legit = ~tx["is_fraud"]
    out[legit] = gen_people.assign_cards(tx[legit], cards)
    # fraud on the customer's card: the card in use when the case started; stolen renewal: the ghost card
    usable = cards[cards["used_by_customer"]].sort_values("use_from")[["customer_id", "card_id", "use_from"]].copy()
    usable["use_from"] = pd.to_datetime(usable["use_from"]).astype("datetime64[ns]")
    c0 = cases[["case_id", "customer_id", "t0"]].copy()
    c0["t0"] = pd.to_datetime(c0["t0"]).astype("datetime64[ns]")
    c0 = c0.sort_values("t0")
    m = pd.merge_asof(c0, usable, left_on="t0", right_on="use_from", by="customer_id", direction="backward")
    card_of_case = m.set_index("case_id")["card_id"]
    ghost = cards[cards["case_id"].notna()].set_index("case_id")["card_id"]
    card_of_case.update(ghost)
    out[~legit] = tx.loc[~legit, "case_id"].map(card_of_case)
    return out


def card_status(cards: pd.DataFrame) -> pd.DataFrame:
    """Card-management view as of the extraction date."""
    c = cards[cards["issue_date"] <= pd.Timestamp(C.EXTRACTION_DATE)].copy()
    end = c["use_to"].where(c["used_by_customer"], c["fraud_window_end"])
    end = pd.to_datetime(end)
    opposed = c["end_reason"].str.contains("oppos", na=False) & (end <= EXTRACTION_END)
    expired = (c["end_reason"] == "expired_renewed") & (end <= EXTRACTION_END)
    c["status"] = np.where(opposed, "opposed", np.where(expired, "expired", "active"))
    c["status_date"] = np.where(opposed | expired, end.dt.strftime("%Y-%m-%d"), "")
    return c


# ---------------------------------------------------------------------------------------------- raw layouts
def raw_transactions(tx: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "transaction_id": tx["transaction_id"],
        "card_id": tx["card_id"],
        "merchant_id": tx["merchant_id"],
        "timestamp": tx["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "amount": tx["amount"].map("{:.2f}".format),
        "currency": "EUR",
        "tx_type": tx["tx_type"],
        "channel": tx["channel"],
        "auth_mode": tx["auth_mode"],
        "country": tx["country"],
        "response": tx["response"],
        "decline_reason": tx["decline_reason"],
        "original_transaction_id": tx["original_transaction_id"].fillna(""),
        "balance_before": tx["balance_before"].map("{:.2f}".format),
    }).reset_index(drop=True)


def raw_customers(cust: pd.DataFrame) -> pd.DataFrame:
    cols = ["customer_id", "first_name", "last_name", "birth_date", "sex", "email", "address_line", "postcode",
            "commune_insee", "commune_name", "department_code", "region_name", "iban", "nir", "income_band",
            "segment", "customer_since"]
    return cust[cols].copy()


def raw_merchants(m: pd.DataFrame) -> pd.DataFrame:
    out = m.drop(columns=["popularity"]).copy()
    out["is_online"] = out["channel_type"] == "online"
    return out


def raw_cards(c: pd.DataFrame, cust: pd.DataFrame) -> pd.DataFrame:
    cl = cust.set_index("customer_id")["contactless_enabled"]
    return pd.DataFrame({
        "card_id": c["card_id"], "customer_id": c["customer_id"], "pan": c["pan"], "card_type": c["card_type"],
        "contactless_enabled": c["customer_id"].map(cl), "issue_date": c["issue_date"].dt.strftime("%Y-%m-%d"),
        "expiry_date": c["expiry_date"].dt.strftime("%Y-%m-%d"), "issue_reason": c["issue_reason"],
        "status": c["status"], "status_date": c["status_date"]}).reset_index(drop=True)


def alerts_json(alerts: pd.DataFrame, feats: pd.DataFrame, tid: pd.Series) -> list:
    a = alerts.sort_values(["created_at", "transaction_id"]).copy()
    rid = rules.rule_ids(feats, a.index)
    out = []
    iso = lambda t: None if pd.isna(t) else t.strftime("%Y-%m-%dT%H:%M:%S")  # noqa: E731
    for k, (u, r) in enumerate(a.iterrows(), start=1):
        out.append({"alert_id": f"AL{k:07d}", "transaction_id": tid[u], "created_at": iso(r["created_at"]),
                    "score": float(r["score"]), "action": r["action"],
                    "rules": [{"rule_id": x, "label": rules.RULES[x][0]} for x in rid[u]],
                    "analysis": {"team": r["analyst_team"], "decision": r["decision"], "decided_at": iso(r["decided_at"])}})
    return out


def write_csv(df: pd.DataFrame, path: Path, sep=","):
    if path.exists():
        make_writable(path)
    df.to_csv(path, sep=sep, index=False, encoding="utf-8", lineterminator="\n")


# ---------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--customers", type=int, default=C.N_CUSTOMERS)
    ap.add_argument("--out", type=Path, default=DATA, help="root folder: raw/ and _generator/ are created inside")
    ap.add_argument("--no-freeze", action="store_true", help="do not set the raw files read-only")
    args = ap.parse_args()
    C.N_CUSTOMERS = args.customers
    ensure_dirs()
    raw_dir, gen_dir = args.out / "raw", args.out / "_generator"
    raw_dir.mkdir(parents=True, exist_ok=True)
    gen_dir.mkdir(parents=True, exist_ok=True)
    log = get_logger("generate_raw")
    t0 = time.time()
    log.info("FraudWatch generator v%s, seed %d, %d customers -> %s", __version__, C.SEED, C.N_CUSTOMERS, args.out)
    ss = dict(zip(STREAMS, np.random.SeedSequence(C.SEED).spawn(len(STREAMS))))
    R = lambda name: np.random.default_rng(ss[name])  # noqa: E731

    # 1. calendar, customers, merchants
    cal = gen_calendar.build_calendar()
    bdays = gen_calendar.business_days()
    cust = gen_people.generate_customers(R("customers"))
    merchants = gen_merchants.generate_merchants(R("merchants"), cust, TARGETS)
    log.info("customers %d, merchants %d (%.0fs)", len(cust), len(merchants), time.time() - t0)

    # 2. legitimate activity
    legit, prop, abroad = gen_legit.generate_legit(cust, merchants, cal, R("legit"), TARGETS)
    rn = R("legit_noise")
    legit["rule_noise"] = rn.normal(0, NOISE_SD, len(legit))
    legit["tech_u"] = rn.uniform(size=len(legit))
    legit["velocity_key"] = legit["customer_id"]
    for col in ("case_id", "fraud_type", "scenario_id"):
        legit[col] = None
    legit["intercepted"] = False
    log.info("legitimate rows %d (%.0fs)", len(legit), time.time() - t0)

    # 3. fraud budgets: national rate x generated value; W1 is extra fraud in Q4 2025
    flows = legit[legit["tx_type"] != "refund"]
    V = flows.groupby(flows["ts"].dt.year)["amount"].sum()
    budget = {y: C.FRAUD_RATE_BY_YEAR[y] * V[y] / (1 - C.FRAUD_RATE_BY_YEAR[y]) for y in (2024, 2025)}
    m25 = cal[cal["year"] == 2025]
    q4 = m25.loc[m25["month"] >= 10, "mult_remote"].sum() / m25["mult_remote"].sum()
    s = C.WAVE["share_of_quarter_fraud"]
    wave_budget = budget[2025] * q4 * s / (1 - s)
    log.info("fraud budgets: 2024 %.0f EUR, 2025 %.0f EUR, wave W1 %.0f EUR", budget[2024], budget[2025], wave_budget)
    ctx = {"cust": cust, "merchants": merchants, "cal": cal, "abroad": abroad, "prop": prop, "legit": legit,
           "medians": rules.customer_medians(legit), "alloc": gen_fraud.fraud_allocation(TARGETS),
           "budget": budget, "wave_budget": wave_budget, "wave_m": gen_fraud.wave_merchants(merchants),
           "ss_fraud": ss["fraud"]}

    # 4. two passes: pass 1 measures how much fraud the rules decline, pass 2 compensates it
    inflate = gen_fraud.empty_inflate(1.25)
    tx, cases, alerts, feats, gen_value, cells = fraud_pass(ctx, inflate, log)
    inflate = new_inflate(tx, gen_value, cells)
    log.info("inflation factors after pass 1: %s", {f"{k[0]}|{k[1]}": round(v, 2) for k, v in sorted(inflate.items())})
    tx, cases, alerts, feats, gen_value, cells = fraud_pass(ctx, inflate, log)
    log.info("scoring done (%.0fs)", time.time() - t0)

    # 5. cards: history with oppositions and replacements; drop activity the customer could not have
    cards = gen_people.build_cards(cust, card_events(cases), R("cards"))
    tx = tx.drop(index=lost_stolen_windows(tx, cases))
    tx["card_id"] = assign_all_cards(tx, cards, cases)
    no_card = tx["card_id"].isna()
    log.info("legit rows dropped (no usable card: replacement gap): %d", int(no_card.sum()))
    tx = tx[~no_card]

    # 6. ids, refunds, balances
    tx = tx.sort_values("ts", kind="stable")
    tx["transaction_id"] = [f"TX{i:09d}" for i in range(1, len(tx) + 1)]
    tid = tx["transaction_id"]
    orig = tx["refund_of_row"].astype("Int64")
    tx["original_transaction_id"] = orig.map(tid)
    orphan = orig.notna() & tx["original_transaction_id"].isna()
    tx = tx[~orphan]
    tid = tx["transaction_id"]
    alerts = alerts[alerts.index.isin(tx.index)].copy()
    alerts["transaction_id"] = tid.reindex(alerts.index)
    tx["fraud_refund_ts"] = gen_backoffice.fraud_refund_times(tx, cases, bdays)
    tx["balance_before"] = gen_balance.compute_balances(tx, cust, bdays, R("balance"))
    log.info("final transactions %d, fraud rows %d (%.0fs)", len(tx), int(tx["is_fraud"].sum()), time.time() - t0)

    # 7. calibration on the clean truth
    rep = calibration.report(tx, cust, TARGETS)
    rep.to_csv(gen_dir / "calibration_report.csv", index=False)
    (gen_dir / "calibration_report.md").write_text(calibration.to_markdown(rep), encoding="utf-8")
    log.info("calibration: %s", rep["status"].value_counts().to_dict())

    # 8. raw layouts (clean), then defects
    conf = gen_backoffice.confirmations(tx, cases)
    cards_v = card_status(cards)
    rng_d = R("defects")
    t_raw, k_tx = defects.transactions(raw_transactions(tx), rng_d)
    c_raw, k_cu = defects.customers(raw_customers(cust), rng_d)
    m_raw, k_me = defects.merchants(raw_merchants(merchants), rng_d)
    f_raw, k_cf = defects.confirmations(conf, rng_d)
    a_json = alerts_json(alerts, feats, tid)

    # 9. write the raw zone (read-only) and the generator zone
    files = {"transactions_raw.csv": (t_raw, ","), "customers_raw.csv": (c_raw, ";"),
             "merchants_raw.csv": (m_raw, ","), "cards_raw.csv": (raw_cards(cards_v, cust), ","),
             "fraud_confirmations.csv": (f_raw, ",")}
    for name, (df, sep) in files.items():
        write_csv(df, raw_dir / name, sep)
    jpath = raw_dir / "alerts_raw.json"
    if jpath.exists():
        make_writable(jpath)
    with open(jpath, "w", encoding="utf-8", newline="\n") as fh:
        for rec in a_json:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    ck = raw_dir / "CHECKSUMS.txt"
    if ck.exists():
        make_writable(ck)
    write_checksums(raw_dir)
    if not args.no_freeze:
        for p in raw_dir.iterdir():
            freeze(p)

    key = pd.concat([k_tx.rename(columns={"transaction_id": "record_id"}).assign(file="transactions_raw.csv"),
                     k_cu.assign(file="customers_raw.csv"), k_me.assign(file="merchants_raw.csv"),
                     k_cf.assign(file="fraud_confirmations.csv")], ignore_index=True)
    key = key[["file", "record_id", "defect_family", "defect_detail", "original_value"]]
    key.to_csv(gen_dir / "defects_answer_key.csv", index=False)
    truth = pd.DataFrame({
        "transaction_id": tx["transaction_id"], "customer_id": tx["customer_id"], "card_id": tx["card_id"],
        "ts": tx["ts"], "amount": tx["amount"], "channel": tx["channel"], "zone": tx["zone"],
        "category": tx["category"], "osmp_sector": tx["osmp_sector"], "on_trip": tx["on_trip"].astype(bool),
        "contactless_rule_applied": tx["contactless_rule_applied"].astype(bool), "score": tx["score"],
        "is_fraud": tx["is_fraud"].astype(bool), "case_id": tx["case_id"], "fraud_type": tx["fraud_type"],
        "scenario_id": tx["scenario_id"], "fraud_refund_ts": tx["fraud_refund_ts"]})
    known = set(conf["transaction_id"])
    truth["label_known_at_extraction"] = truth["transaction_id"].isin(known)
    truth.to_parquet(gen_dir / "truth_transactions.parquet", index=False)
    cs = cases.drop(columns=["cidx"]).copy()
    cs.to_csv(gen_dir / "fraud_cases.csv", index=False)
    cust.to_parquet(gen_dir / "customers_truth.parquet", index=False)
    cards.drop(columns=["pan"]).to_parquet(gen_dir / "cards_history_truth.parquet", index=False)

    vers = {p: pkg_version(p) for p in ("numpy", "pandas", "scipy", "Faker", "pyarrow")}
    fraud_tx = tx[tx["is_fraud"]]
    answer = {
        "generator_version": __version__, "seed": C.SEED, "n_customers": C.N_CUSTOMERS,
        "period": [str(C.START_DATE), str(C.END_DATE)], "extraction_date": str(C.EXTRACTION_DATE),
        "python": platform.python_version(), "packages": vers,
        "reference_files_sha256": {p.name: sha256(p) for p in sorted(REFERENCE.glob("*.csv"))},
        "raw_files_sha256": {p.name: sha256(p) for p in sorted(raw_dir.glob("*")) if p.name != "CHECKSUMS.txt"},
        "rows": {name: int(len(df)) for name, (df, _) in files.items()} | {"alerts_raw.json": len(a_json)},
        "injected_defects": {f"{r.file} | {r.defect_family} | {r.defect_detail}": int(r.n)
                             for r in key.groupby(["file", "defect_family", "defect_detail"]).size()
                             .rename("n").reset_index().itertuples(index=False)},
        "fraud": {"cases": int(len(cases)), "transactions": int(len(fraud_tx)),
                  "approved_value_eur": round(float(fraud_tx.loc[fraud_tx["response"] == "approved", "amount"].sum()), 2),
                  "by_scenario": {k: int(v) for k, v in fraud_tx["scenario_id"].value_counts().items()},
                  "by_type": {k: int(v) for k, v in fraud_tx["fraud_type"].value_counts().items()},
                  "labelled_at_extraction": int(truth.loc[truth["is_fraud"], "label_known_at_extraction"].sum())},
        "pass2_inflation": {f"{k[0]}|{k[1]}": round(v, 3) for k, v in sorted(inflate.items())},
        "calibration_status": {k: int(v) for k, v in rep["status"].value_counts().items()},
        "calibration_k": round(float(rep.attrs["k"]), 6),
        "note": "Answer key of the generator. Never an input of the cleaning pipeline.",
    }
    (gen_dir / "_answer_key.json").write_text(json.dumps(answer, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("done in %.0fs. Raw files in %s", time.time() - t0, raw_dir)
    for name, h in answer["raw_files_sha256"].items():
        log.info("  %-26s %s", name, h)


if __name__ == "__main__":
    main()
