"""Deliberate data-quality defects. Every injected defect is logged in an answer key
that is stored apart from the raw zone and must never be read by the cleaning pipeline."""
import numpy as np
import pandas as pd

from . import config as C

PARIS = "Europe/Paris"


def _pick(rng, candidates: np.ndarray, rate: float, n_total: int) -> np.ndarray:
    k = int(round(rate * n_total))
    k = min(k, len(candidates))
    return rng.choice(candidates, size=k, replace=False) if k else np.array([], dtype=int)


def _fr_amount(x: float, style: int) -> str:
    s = f"{abs(x):,.2f}"                     # 1,234.50
    intpart, dec = s.split(".")
    if style == 0:
        out = intpart.replace(",", " ") + "," + dec + " €"      # 1 234,50 €
    elif style == 1:
        out = intpart.replace(",", ".") + "," + dec             # 1.234,50
    else:
        out = intpart.replace(",", "") + "," + dec              # 1234,50
    return ("-" if x < 0 else "") + out


def transactions(df: pd.DataFrame, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    """df: clean raw-layout transactions (string columns). Returns (defective copy, answer key rows)."""
    d = df.copy()
    n = len(d)
    key = []
    log = lambda idx, fam, det, orig: key.extend(  # noqa: E731
        {"transaction_id": d.at[i, "transaction_id"], "defect_family": fam, "defect_detail": det,
         "original_value": str(o)} for i, o in zip(idx, orig))
    R = C.DEFECTS
    all_idx = np.arange(n)
    touched_amount = np.zeros(n, bool)
    touched_ts = np.zeros(n, bool)

    # missing values
    i = _pick(rng, all_idx, R["missing_merchant"], n)
    log(i, "missing_value", "merchant_id empty", d.loc[i, "merchant_id"]); d.loc[i, "merchant_id"] = ""
    i = _pick(rng, all_idx, R["missing_country"], n)
    log(i, "missing_value", "country empty", d.loc[i, "country"]); d.loc[i, "country"] = ""
    i = _pick(rng, all_idx, R["missing_amount"], n)
    log(i, "missing_value", "amount empty", d.loc[i, "amount"]); d.loc[i, "amount"] = ""; touched_amount[i] = True

    # unreadable formats: dates
    i = _pick(rng, all_idx, R["date_format"], n)
    ts = pd.to_datetime(d.loc[i, "timestamp"])
    style = rng.integers(0, 3, size=len(i))
    utc = ts.dt.tz_localize(PARIS, ambiguous=np.zeros(len(ts), dtype=bool),
                            nonexistent="shift_forward").dt.tz_convert("UTC")
    new = np.where(style == 0, ts.dt.strftime("%d/%m/%Y %H:%M"),
                   np.where(style == 1, ts.dt.strftime("%m-%d-%y %H:%M:%S"), utc.dt.strftime("%Y-%m-%dT%H:%M:%SZ")))
    det = np.where(style == 0, "date DD/MM/YYYY HH:MM (seconds lost)",
                   np.where(style == 1, "date MM-DD-YY", "date ISO in UTC (Z), not Paris local time"))
    for j, (ii, dd) in enumerate(zip(i, det)):
        key.append({"transaction_id": d.at[ii, "transaction_id"], "defect_family": "unreadable_format",
                    "defect_detail": dd, "original_value": d.at[ii, "timestamp"]})
    d.loc[i, "timestamp"] = new
    touched_ts[i] = True
    # amounts
    i = _pick(rng, np.flatnonzero(~touched_amount), R["amount_format"], n)
    style = rng.integers(0, 3, size=len(i))
    orig = d.loc[i, "amount"].to_numpy()
    d.loc[i, "amount"] = [_fr_amount(float(v), s) for v, s in zip(orig, style)]
    log(i, "unreadable_format", "amount in French notation", orig)
    touched_amount[i] = True

    # out of range
    purchases = np.flatnonzero((d["tx_type"].to_numpy() == "purchase") & ~touched_amount)
    i = _pick(rng, purchases, R["negative_non_refund"], n)
    log(i, "out_of_range", "negative amount on a purchase", d.loc[i, "amount"])
    d.loc[i, "amount"] = ["-" + v for v in d.loc[i, "amount"]]; touched_amount[i] = True
    big_enough = pd.to_numeric(d["amount"], errors="coerce").to_numpy() >= 50.01
    i = _pick(rng, np.flatnonzero(~touched_amount & big_enough), R["amount_too_large"], n)
    log(i, "out_of_range", "amount x1000 (above 50,000 EUR plausibility limit)", d.loc[i, "amount"])
    d.loc[i, "amount"] = [f"{float(v) * 1000:.2f}" for v in d.loc[i, "amount"]]; touched_amount[i] = True
    i = _pick(rng, np.flatnonzero(~touched_ts), R["future_date"], n)
    log(i, "out_of_range", "timestamp after the extraction date", d.loc[i, "timestamp"])
    fut = pd.Timestamp(C.EXTRACTION_DATE) + pd.to_timedelta(rng.integers(2, 400, size=len(i)), unit="D")
    d.loc[i, "timestamp"] = [f.strftime("%Y-%m-%d") + t[10:] for f, t in zip(fut, d.loc[i, "timestamp"])]
    touched_ts[i] = True
    i = _pick(rng, np.flatnonzero(~touched_ts), R["impossible_date"], n)
    log(i, "out_of_range", "impossible calendar date", d.loc[i, "timestamp"])
    bad = ["2025-02-30", "2024-02-31", "2025-04-31", "2025-13-05", "2024-06-31"]
    d.loc[i, "timestamp"] = [bad[k % len(bad)] + t[10:] for k, t in enumerate(d.loc[i, "timestamp"])]
    touched_ts[i] = True

    # spelling variants (country or channel). Vectorised: one assignment per column (setting cells one by one in an
    # Arrow-backed string column copies the whole column each time).
    i = _pick(rng, all_idx, R["spelling_variant"], n)
    u = rng.uniform(size=len(i))
    ctry = d["country"].to_numpy(dtype=object)
    chan = d["channel"].to_numpy(dtype=object)
    tid = d["transaction_id"].to_numpy(dtype=object)
    on_country = np.array([(uu < 0.5) and (ctry[ii] in C.SPELLING_VARIANTS["country"]) for ii, uu in zip(i, u)], dtype=bool)
    on_channel = ~on_country & np.array([chan[ii] in C.SPELLING_VARIANTS["channel"] for ii in i], dtype=bool)
    for mask, col, arr, label in ((on_country, "country", ctry, "country variant"),
                                  (on_channel, "channel", chan, "channel variant")):
        idx = i[mask]
        orig = arr[idx]
        new = [str(rng.choice(C.SPELLING_VARIANTS[col][o])) for o in orig]
        d.loc[idx, col] = new
        key.extend({"transaction_id": tid[ii], "defect_family": "spelling_variant", "defect_detail": label,
                    "original_value": o} for ii, o in zip(idx, orig))

    # duplicates (inserted right after their original, as a double export would do)
    i_exact = _pick(rng, all_idx, R["exact_duplicate"], n)
    i_near = _pick(rng, np.setdiff1d(all_idx, i_exact), R["near_duplicate"], n)
    ex = d.loc[i_exact].copy()
    ex["_order"] = i_exact + 0.5
    nr = d.loc[i_near].copy()
    nr["_order"] = i_near + 0.6
    shift = pd.to_timedelta(rng.integers(1, 60, size=len(nr)), unit="s")
    parsed = pd.to_datetime(nr["timestamp"], format="%Y-%m-%dT%H:%M:%S", errors="coerce")
    ok = parsed.notna().to_numpy()
    nr.loc[ok, "timestamp"] = (parsed[ok] + shift[ok]).dt.strftime("%Y-%m-%dT%H:%M:%S")
    log(i_exact, "duplicate", "exact duplicate row (double export)", d.loc[i_exact, "timestamp"])
    log(i_near, "duplicate", "same transaction_id re-exported with a shifted timestamp (<60 s)", d.loc[i_near, "timestamp"])
    d["_order"] = np.arange(n, dtype=float)
    out = pd.concat([d, ex, nr]).sort_values("_order", kind="stable").drop(columns="_order").reset_index(drop=True)
    return out, pd.DataFrame(key)


def customers(df: pd.DataFrame, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    d = df.copy()
    n = len(d)
    key = []
    i = _pick(rng, np.arange(n), C.DEFECTS["customer_bad_birthdate"], n)
    for ii in i:
        o = d.at[ii, "birth_date"]
        d.at[ii, "birth_date"] = str(rng.choice(["1875-03-12", "2026-05-01", "1900-01-01"]))
        key.append({"record_id": d.at[ii, "customer_id"], "defect_family": "out_of_range", "defect_detail": "impossible birth date", "original_value": o})
    i = _pick(rng, np.arange(n), C.DEFECTS["customer_missing_postcode"], n)
    for ii in i:
        key.append({"record_id": d.at[ii, "customer_id"], "defect_family": "missing_value", "defect_detail": "postcode empty", "original_value": d.at[ii, "postcode"]})
        d.at[ii, "postcode"] = ""
    i = _pick(rng, np.arange(n), C.DEFECTS["customer_duplicate"], n)
    dup = d.loc[i].copy()
    new_ids = [f"CU{900000 + k:06d}" for k in range(len(dup))]
    for (ii, row), nid in zip(dup.iterrows(), new_ids):
        key.append({"record_id": nid, "defect_family": "duplicate",
                    "defect_detail": f"same person as {row['customer_id']} re-created in the CRM (name case changed)",
                    "original_value": row["customer_id"]})
    dup["customer_id"] = new_ids
    dup["last_name"] = dup["last_name"].str.upper()
    dup["email"] = dup["email"].str.replace("@", ".old@", regex=False)
    return pd.concat([d, dup], ignore_index=True), pd.DataFrame(key)


def merchants(df: pd.DataFrame, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    d = df.copy()
    n = len(d)
    key = []
    i = _pick(rng, np.arange(n), C.DEFECTS["merchant_name_variant"], n)
    for k, ii in enumerate(i):
        o = d.at[ii, "merchant_name"]
        v = [o.upper(), o.lower(), o + " SAS", "  " + o + " ", o.replace(" ", "  ")][k % 5]
        d.at[ii, "merchant_name"] = v
        key.append({"record_id": d.at[ii, "merchant_id"], "defect_family": "spelling_variant", "defect_detail": "merchant name variant", "original_value": o})
    i = _pick(rng, np.arange(n), C.DEFECTS["merchant_missing_mcc"], n)
    for ii in i:
        key.append({"record_id": d.at[ii, "merchant_id"], "defect_family": "missing_value", "defect_detail": "mcc empty", "original_value": d.at[ii, "mcc"]})
        d.at[ii, "mcc"] = ""
        d.at[ii, "mcc_description"] = ""
    return d, pd.DataFrame(key)


def confirmations(df: pd.DataFrame, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    n = len(df)
    i = _pick(rng, np.arange(n), C.DEFECTS["confirmation_duplicate"], n)
    dup = df.loc[i]
    key = pd.DataFrame({"record_id": dup["transaction_id"], "defect_family": "duplicate",
                        "defect_detail": "dispute line entered twice", "original_value": dup["dispute_id"]})
    out = pd.concat([df, dup]).sort_values(["report_date", "dispute_id", "transaction_id"], kind="stable")
    return out.reset_index(drop=True), key
