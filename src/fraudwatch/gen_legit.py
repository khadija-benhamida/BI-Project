"""Legitimate card activity: daily Poisson counts per customer and channel group, trips abroad,
merchant choice, amounts, authentication mode, contactless cumulative rule (RTS art. 11) and refunds."""
import numpy as np
import pandas as pd

from . import config as C
from .gen_merchants import _domestic_sector_flow_shares
from .sampling import categorical, choice_by_group, sample_lognormal
from .targets import value as target

PAY_CHANNELS = ["proximity_chip", "contactless", "mobile", "internet", "moto"]
EEA = set(C.EEA_COUNTRIES) | {"FR"} | set(C.ONLINE_FOREIGN_COUNTRIES["eea"])
TRIP_COUNTRIES = list(C.EEA_COUNTRIES) + list(C.INTL_COUNTRIES)


def zone_of(country: pd.Series) -> pd.Series:
    return np.where(country == "FR", "domestic", np.where(country.isin(EEA), "eea", "international"))


def _age_band(ages: np.ndarray) -> list:
    return [next(b for b in C.AGE_BANDS if b[0] <= a <= b[1]) for a in ages]


def customer_propensities(cust: pd.DataFrame, rng) -> dict:
    n = len(cust)
    bands = _age_band(cust["age_2025"].to_numpy())
    act = np.array([C.ACTIVITY_BY_AGE[b] for b in bands])
    pay = rng.gamma(C.ACTIVITY_GAMMA_SHAPE, 1.0, n) * act
    pay *= target("payments_per_card_year") / pay.mean()                 # 2025 level, mean 201 / card / year
    atm_tilt = np.array([C.CHANNEL_TILT_BY_AGE[b]["atm"] for b in bands])
    atm = rng.gamma(C.ATM_GAMMA_SHAPE, 1.0, n) * atm_tilt
    atm *= target("withdrawals_per_card_year") / atm.mean()
    T = np.array([[C.CHANNEL_TILT_BY_AGE[b][ch] for ch in PAY_CHANNELS] for b in bands])
    T[~cust["contactless_enabled"].to_numpy(), 1] = 0.0                  # no contactless on this card
    goal = np.array([C.PAYMENT_COUNT_SHARE[ch] for ch in PAY_CHANNELS])
    goal = goal / goal.sum()
    base = goal.copy()
    for _ in range(50):                                                   # iterative proportional fitting
        P = base * T
        P /= P.sum(axis=1, keepdims=True)
        got = (P * pay[:, None]).sum(axis=0) / pay.sum()
        base *= goal / got
    band = cust["income_band"].str[1:].astype(int).to_numpy()
    inc = 0.8 + 0.05 * (band - 1)
    return {"pay": pay, "atm": atm, "P": P, "income_mult": inc / inc.mean()}


def generate_trips(n: int, cal: pd.DataFrame, rng) -> np.ndarray:
    """Matrix (customers x days) of trip-country index (-1 = at home)."""
    n_days = len(cal)
    abroad = np.full((n, n_days), -1, dtype=np.int16)
    propensity = rng.gamma(0.8, 1 / 0.8, n)
    n_years = cal["year"].nunique()
    n_trips = rng.poisson(C.TRIPS_PER_YEAR * n_years * propensity)
    w = np.array([C.TRIP_START_MONTH_WEIGHT[m - 1] for m in cal["month"]])
    w = w / w.sum()
    eea_c = list(C.EEA_COUNTRIES)
    eea_p = np.array(list(C.EEA_COUNTRIES.values()))
    intl_c = list(C.INTL_COUNTRIES)
    intl_p = np.array(list(C.INTL_COUNTRIES.values()))
    for i in np.flatnonzero(n_trips):
        for _ in range(n_trips[i]):
            s = rng.choice(n_days, p=w)
            dur = int(rng.integers(C.TRIP_DAYS_MIN, C.TRIP_DAYS_MAX + 1))
            if rng.uniform() < C.EEA_SHARE_OF_CROSS_BORDER:
                ctry = rng.choice(eea_c, p=eea_p / eea_p.sum())
            else:
                ctry = rng.choice(intl_c, p=intl_p / intl_p.sum())
            abroad[i, s:s + dur] = TRIP_COUNTRIES.index(ctry)
    return abroad


def _pools(merchants: pd.DataFrame, cust: pd.DataFrame):
    """Merchant pools (ids + popularity probabilities) used to draw merchants for each transaction."""
    def pool(df):
        w = df["popularity"].to_numpy()
        return df["merchant_id"].to_numpy(), w / w.sum()

    pools, weights = {}, {}
    inst = merchants[(merchants["channel_type"] == "instore") & (merchants["country"] == "FR")]
    atm = merchants[(merchants["channel_type"] == "atm") & (merchants["country"] == "FR")]
    dep_region = cust.drop_duplicates("department_code").set_index("department_code")["region_code"]
    inst = inst.assign(region_code=inst["department_code"].map(dep_region))
    atm = atm.assign(region_code=atm["department_code"].map(dep_region))
    for dep, reg in dep_region.items():
        for cat in C.INSTORE_CATEGORIES:
            for sub in (inst[(inst["department_code"] == dep) & (inst["category"] == cat)],
                        inst[(inst["region_code"] == reg) & (inst["category"] == cat)],
                        inst[inst["category"] == cat]):
                if len(sub):
                    pools[f"I|{dep}|{cat}"], weights[f"I|{dep}|{cat}"] = pool(sub)
                    break
        for sub in (atm[atm["department_code"] == dep], atm[atm["region_code"] == reg], atm):
            if len(sub):
                pools[f"A|{dep}"], weights[f"A|{dep}"] = pool(sub)
                break
    for ctry in TRIP_COUNTRIES:
        sub = merchants[(merchants["channel_type"] == "instore") & (merchants["country"] == ctry)]
        pools[f"IX|{ctry}"], weights[f"IX|{ctry}"] = pool(sub)
        sub = merchants[(merchants["channel_type"] == "atm") & (merchants["country"] == ctry)]
        pools[f"AX|{ctry}"], weights[f"AX|{ctry}"] = pool(sub)
    online = merchants[merchants["channel_type"] == "online"]
    for s in C.ONLINE_SECTOR_MCC:
        pools[f"O|{s}"], weights[f"O|{s}"] = pool(online[(online["country"] == "FR") & (online["osmp_sector"] == s)])
    for zone, countries in C.ONLINE_FOREIGN_COUNTRIES.items():
        pools[f"OX|{zone}"], weights[f"OX|{zone}"] = pool(online[online["country"].isin(list(countries))])
    return pools, weights


def generate_legit(cust, merchants, cal, rng, targets) -> pd.DataFrame:
    n = len(cust)
    prop = customer_propensities(cust, rng)
    abroad = generate_trips(n, cal, rng)
    P = prop["P"]
    daily = prop["pay"] / 365 / C.VOLUME_GROWTH_2025         # 2024 base; calendar multipliers add 2025 growth
    frames = []
    for group, lam_c, mult in (
        ("proximity", daily * P[:, :3].sum(axis=1), cal["mult_proximity"]),
        ("remote", daily * P[:, 3:].sum(axis=1), cal["mult_remote"]),
        ("atm", prop["atm"] / 365 / C.VOLUME_GROWTH_2025, cal["mult_atm"]),
    ):
        counts = rng.poisson(lam_c[:, None] * mult.to_numpy()[None, :])
        ci, di = np.nonzero(counts)
        rep = counts[ci, di]
        frames.append(pd.DataFrame({"cidx": np.repeat(ci, rep).astype(np.int32),
                                    "didx": np.repeat(di, rep).astype(np.int32), "group": group}))
    tx = pd.concat(frames, ignore_index=True)
    N = len(tx)
    ci = tx["cidx"].to_numpy()
    di = tx["didx"].to_numpy()
    g = tx["group"].to_numpy()

    # ---- channel
    channel = np.empty(N, dtype=object)
    m = g == "proximity"
    pp = P[ci[m], :3]
    channel[m] = np.array(PAY_CHANNELS[:3])[categorical(rng, pp / pp.sum(axis=1, keepdims=True))]
    m = g == "remote"
    pr = P[ci[m], 3:]
    channel[m] = np.array(PAY_CHANNELS[3:])[categorical(rng, pr / pr.sum(axis=1, keepdims=True))]
    channel[g == "atm"] = "atm"
    tx["channel"] = channel

    # ---- timestamp
    hour = np.empty(N, dtype=np.int64)
    for key, mask in (("proximity", g == "proximity"), ("remote", channel == "internet"),
                      ("moto", channel == "moto"), ("atm", g == "atm")):
        w = np.array(C.HOUR_WEIGHTS[key], dtype=float)
        hour[mask] = rng.choice(24, size=mask.sum(), p=w / w.sum())
    secs = hour * 3600 + rng.integers(0, 3600, size=N)
    tx["ts"] = cal["date"].to_numpy()[di] + pd.to_timedelta(secs, unit="s")

    # ---- location: trips (proximity/ATM abroad), cross-border online shopping
    trip = abroad[ci, di]
    on_trip = (trip >= 0) & (g != "remote")
    country = np.full(N, "FR", dtype=object)
    country[on_trip] = np.array(TRIP_COUNTRIES, dtype=object)[trip[on_trip]]
    remote = g == "remote"
    cross = remote & (rng.uniform(size=N) < C.REMOTE_CROSS_BORDER_SHARE)
    online_zone = np.where(rng.uniform(size=N) < C.EEA_SHARE_OF_CROSS_BORDER, "eea", "international")
    tx["on_trip"] = on_trip

    # ---- category / sector and merchant
    pools, weights = _pools(merchants, cust)
    dep = cust["department_code"].to_numpy()[ci]
    cats = list(C.INSTORE_CATEGORIES)
    w_chip = np.array([C.INSTORE_CATEGORIES[c][1] for c in cats])
    w_tap = np.array([C.INSTORE_CATEGORIES[c][2] for c in cats])
    category = np.full(N, "online", dtype=object)
    prox_home = (g == "proximity") & ~on_trip
    is_chip = channel == "proximity_chip"
    for mask, w in ((prox_home & is_chip, w_chip), (prox_home & ~is_chip, w_tap)):
        category[mask] = rng.choice(cats, size=mask.sum(), p=w / w.sum())
    category[g == "atm"] = "atm"
    key = np.empty(N, dtype=object)
    key[prox_home] = ["I|" + d + "|" + c for d, c in zip(dep[prox_home], category[prox_home])]
    mk = (g == "proximity") & on_trip
    key[mk] = ["IX|" + c for c in country[mk]]
    mk = (g == "atm") & ~on_trip
    key[mk] = ["A|" + d for d in dep[mk]]
    mk = (g == "atm") & on_trip
    key[mk] = ["AX|" + c for c in country[mk]]
    flow = _domestic_sector_flow_shares(targets)
    sectors = list(flow)
    sector = np.full(N, None, dtype=object)
    mk = remote & ~cross
    sector[mk] = rng.choice(sectors, size=mk.sum(), p=np.array([flow[s] for s in sectors]))
    key[mk] = ["O|" + s for s in sector[mk]]
    key[cross] = ["OX|" + z for z in online_zone[cross]]
    tx["merchant_id"] = choice_by_group(rng, key, pools, weights)
    mi = merchants.set_index("merchant_id")
    tx["country"] = np.where(remote | on_trip, tx["merchant_id"].map(mi["country"]), "FR")
    cat_of_m = tx["merchant_id"].map(mi["category"]).to_numpy()
    category[on_trip & (g == "proximity")] = cat_of_m[on_trip & (g == "proximity")]
    tx["category"] = category
    sector[remote] = tx.loc[remote, "merchant_id"].map(mi["osmp_sector"]).to_numpy()
    tx["osmp_sector"] = sector
    tx["zone"] = zone_of(tx["country"])

    # ---- amounts
    inc = prop["income_mult"][ci]
    amount = np.zeros(N)
    cat_mult = {c: C.INSTORE_CATEGORIES[c][3] for c in cats}
    for ch, w in (("proximity_chip", w_chip), ("contactless", w_tap), ("mobile", w_tap)):
        mask = channel == ch
        norm = (w * np.array([cat_mult[c] for c in cats])).sum() / w.sum()
        mult = np.array([cat_mult.get(c, 1.0) for c in category[mask]]) / norm
        mean = C.CHANNEL_MEAN_EUR[ch] * mult * (inc[mask] if ch != "contactless" else np.sqrt(inc[mask]))
        if ch == "contactless":
            mean = np.minimum(mean, 42.0)
        amount[mask] = sample_lognormal(rng, mean, C.CHANNEL_SIGMA[ch], C.CHANNEL_UPPER_EUR[ch])
    sec_mult = C.ONLINE_SECTOR_AMOUNT_MULT
    norm_s = sum(flow[s] * sec_mult[s] for s in sectors)
    for ch in ("internet", "moto"):
        mask = channel == ch
        mult = np.array([sec_mult[s] for s in sector[mask]]) / norm_s
        amount[mask] = sample_lognormal(rng, C.CHANNEL_MEAN_EUR[ch] * mult * inc[mask], C.CHANNEL_SIGMA[ch],
                                        C.CHANNEL_UPPER_EUR[ch])
    mask = g == "atm"
    amount[mask] = rng.choice(C.ATM_AMOUNTS, size=mask.sum(), p=np.array(C.ATM_PROBS) / sum(C.ATM_PROBS))
    amount = np.maximum(np.round(amount, 2), 0.5)
    ends99 = remote & (rng.uniform(size=N) < C.PRICE_ENDING_99_SHARE) & (amount > 2)
    amount[ends99] = np.floor(amount[ends99]) + 0.99
    tx["amount"] = amount

    # ---- authentication mode
    auth = np.select([channel == "proximity_chip", channel == "contactless", channel == "mobile",
                      channel == "atm", channel == "moto"], ["pin", "none", "cdcvm", "pin", "none"], default="").astype(object)
    inet = channel == "internet"
    zone = tx["zone"].to_numpy()
    for z, mix in (("domestic", C.AUTH_FLOW_DOMESTIC_INTERNET), ("eea", C.AUTH_FLOW_EEA_INTERNET),
                   ("international", C.AUTH_FLOW_INTL_INTERNET)):
        mask = inet & (zone == z)
        auth[mask] = rng.choice(list(mix), size=mask.sum(), p=np.array(list(mix.values())))
    auth[(auth == "3ds_exempt") & (amount > 500)] = "sca_3ds"     # TRA exemption impossible above 500 EUR
    tx["auth_mode"] = auth
    tx["tx_type"] = np.where(g == "atm", "withdrawal", "purchase")
    tx = apply_contactless_rule(tx)
    tx = add_refunds(tx, rng)
    tx["customer_id"] = cust["customer_id"].to_numpy()[tx["cidx"].to_numpy()]
    tx["is_fraud"] = False
    return tx.drop(columns=["didx"]).reset_index(drop=True), prop, abroad


def apply_contactless_rule(tx: pd.DataFrame) -> pd.DataFrame:
    """RTS 2018/389 art. 11: after 5 consecutive contactless payments or 150 EUR cumulated since the last strong
    authentication, the next contactless payment requires the PIN (it becomes a chip & PIN payment)."""
    lim_n = target("contactless_consecutive_limit")
    lim_eur = target("contactless_cumulative_limit_eur")
    sub = tx[tx["channel"].isin(["contactless", "proximity_chip", "atm"])].sort_values(["cidx", "ts"])
    idx = sub.index.to_list()
    ch = sub["channel"].to_list()
    amt = sub["amount"].to_list()
    cu = sub["cidx"].to_list()
    convert = []
    cnt, cum, last = 0, 0.0, -1
    for j in range(len(idx)):
        if cu[j] != last:
            cnt, cum, last = 0, 0.0, cu[j]
        if ch[j] == "contactless":
            if cnt + 1 > lim_n or cum + amt[j] > lim_eur:
                convert.append(idx[j])
                cnt, cum = 0, 0.0
            else:
                cnt += 1
                cum += amt[j]
        else:
            cnt, cum = 0, 0.0
    tx.loc[convert, "channel"] = "proximity_chip"
    tx.loc[convert, "auth_mode"] = "pin"
    tx["contactless_rule_applied"] = False
    tx.loc[convert, "contactless_rule_applied"] = True
    return tx


def add_refunds(tx: pd.DataFrame, rng) -> pd.DataFrame:
    inet = tx[(tx["channel"] == "internet")]
    pick = inet.sample(frac=C.REFUND_SHARE_INTERNET, random_state=int(rng.integers(1 << 31)))
    ref = pick.copy()
    ref["ts"] = ref["ts"] + pd.to_timedelta(rng.integers(3 * 86400, 20 * 86400, size=len(ref)), unit="s")
    partial = rng.uniform(size=len(ref)) < 0.2
    ref["amount"] = -np.where(partial, np.round(ref["amount"] * rng.uniform(0.2, 0.8, size=len(ref)), 2), ref["amount"])
    ref["tx_type"] = "refund"
    ref["auth_mode"] = "none"
    ref["refund_of_row"] = pick.index.to_numpy()
    ref = ref[ref["ts"] <= pd.Timestamp(C.END_DATE) + pd.Timedelta(hours=23, minutes=59)]
    return pd.concat([tx, ref], ignore_index=True)
