"""Fraud generation.

1. fraud_allocation(): share of total fraud VALUE for each (zone, channel group, fraud type), derived only from
   OSMP 2025 figures (zone shares, channel shares, type shares, domestic remote 64 %, domestic lost/stolen 33 %).
2. CaseFactory: fraud cases that look like the official fraud types:
   number_misappropriation (remote), lost_stolen (contactless taps until the legal limit, mobile, chip+PIN, ATM),
   not_received (card stolen in the mail), counterfeit (cloned card used abroad), plus the fictional wave W1.
3. Budgets: fraud value per year = official rate x generated legitimate value; each cell is filled with
   cases filled up to the cell budget (see _fill).
"""
from collections import defaultdict

import numpy as np
import pandas as pd

from . import config as C
from .gen_legit import TRIP_COUNTRIES, _pools, zone_of
from .sampling import sample_lognormal

PX_MODE_AUTH = {"contactless": "none", "mobile": "cdcvm", "proximity_chip": "pin"}


def fraud_allocation(targets) -> pd.DataFrame:
    v = lambda k: targets[k]["value"]  # noqa: E731
    fz, fv, ft = v("zone_fraud_share"), v("fraud_value_share"), v("fraud_type_share")
    dom = fz["domestic"]
    dom_remote = v("domestic_remote_share_of_domestic_fraud") * dom
    dom_ls = v("domestic_lost_stolen_share_of_domestic_fraud") * dom
    dom_other_px = dom - dom_remote - dom_ls
    remote_total = fv["internet"] + fv["moto"]
    moto_frac = fv["moto"] / remote_total
    atm_frac = fv["atm"] / (fv["proximity"] + fv["atm"])
    nr_frac_remote = (remote_total - ft["number_misappropriation"]) / remote_total
    xb_remote = remote_total - dom_remote
    xb_ls = ft["lost_stolen"] - dom_ls
    xb_cf = (1 - dom) - xb_remote - xb_ls
    eea_px = xb_ls * C.EEA_SHARE_OF_CROSS_BORDER + xb_cf * 0.3
    intl_px = xb_ls * (1 - C.EEA_SHARE_OF_CROSS_BORDER) + xb_cf * 0.7
    remote_by_zone = {"domestic": dom_remote, "eea": fz["eea"] - eea_px, "international": fz["international"] - intl_px}
    rows = []
    for z, r in remote_by_zone.items():
        for cg, frac in (("internet", 1 - moto_frac), ("moto", moto_frac)):
            rows.append((z, cg, "number_misappropriation", r * frac * (1 - nr_frac_remote)))
            rows.append((z, cg, "not_received", r * frac * nr_frac_remote))
    px_cells = [("domestic", "lost_stolen", dom_ls), ("domestic", "not_received", dom_other_px),
                ("eea", "lost_stolen", xb_ls * C.EEA_SHARE_OF_CROSS_BORDER), ("eea", "counterfeit", xb_cf * 0.3),
                ("international", "lost_stolen", xb_ls * (1 - C.EEA_SHARE_OF_CROSS_BORDER)),
                ("international", "counterfeit", xb_cf * 0.7)]
    for z, t, s in px_cells:
        rows.append((z, "proximity", t, s * (1 - atm_frac)))
        rows.append((z, "atm", t, s * atm_frac))
    df = pd.DataFrame(rows, columns=["zone", "cgroup", "fraud_type", "share"])
    assert abs(df["share"].sum() - 1) < 1e-9
    return df


def fraud_auth_mix(targets) -> dict:
    """Fraud share by authentication mode = official rate x flow share (per zone)."""
    rate = targets["domestic_internet_rate_by_auth"]["value"]
    out = {}
    for z, flow in (("domestic", C.AUTH_FLOW_DOMESTIC_INTERNET), ("eea", C.AUTH_FLOW_EEA_INTERNET),
                    ("international", C.AUTH_FLOW_INTL_INTERNET)):
        w = {k: rate[k] * flow[k] for k in flow}
        tot = sum(w.values())
        out[z] = {k: x / tot for k, x in w.items()}
    return out


class CaseFactory:
    def __init__(self, cust, merchants, cal, abroad, prop, targets, rng):
        self.rng = rng
        self.cust_id = cust["customer_id"].to_numpy()
        self.dep = cust["department_code"].to_numpy()
        self.cal = cal
        self.days = cal["date"].to_numpy()
        self.year = cal["year"].to_numpy()
        self.abroad = abroad
        self.pools, self.weights = _pools(merchants, cust)
        mi = merchants.set_index("merchant_id")
        self.m_country = mi["country"].to_dict()
        self.m_category = mi["category"].to_dict()
        self.m_sector = mi["osmp_sector"].to_dict()
        self.auth_mix = fraud_auth_mix(targets)
        g21 = targets["sector_fraud_share_domestic_internet"]["value"]
        self.sectors = list(g21)
        # g21 is a VALUE share; divide by the sector amount multiplier so the drawn COUNT gives that value share
        self.sector_p = np.array([g21[s] / C.ONLINE_SECTOR_AMOUNT_MULT.get(s, 1.0) for s in self.sectors])
        self.sector_p /= self.sector_p.sum()
        online = merchants[merchants["channel_type"] == "online"]
        self.online_foreign = {}
        for z, ctrs in C.ONLINE_FOREIGN_COUNTRIES.items():
            sub = online[online["country"].isin(list(ctrs))]
            sec = sub["osmp_sector"]
            w = (sub["popularity"].to_numpy() * sec.map(g21).fillna(0.01).to_numpy()
                 / sec.map(C.ONLINE_SECTOR_AMOUNT_MULT).fillna(1.0).to_numpy())
            self.online_foreign[z] = (sub["merchant_id"].to_numpy(), w / w.sum())
        P, pay = prop["P"], prop["pay"]
        young = np.where(cust["age_2025"].to_numpy() <= 29, 1.4, 1.0)
        self.w_online = self._norm(P[:, 3] * pay)
        self.w_prox = self._norm(P[:, :3].sum(axis=1) * pay * young)
        self.w_any = self._norm(pay)
        self.dep_p = cust["department_code"].value_counts(normalize=True)
        self.trip_cells = {}
        ci, di = np.nonzero(abroad >= 0)
        tz = zone_of(pd.Series(np.array(TRIP_COUNTRIES)[abroad[ci, di]]))
        for z in ("eea", "international"):
            m = tz == z
            self.trip_cells[z] = (ci[m], di[m])
        g = lambda k: np.array(C.HOUR_WEIGHTS[k], dtype=float) / sum(C.HOUR_WEIGHTS[k])  # noqa: E731
        self.hw = {k: g(k) for k in C.HOUR_WEIGHTS}
        self.case_seq = 0
        tap_cats = list(C.INSTORE_CATEGORIES)
        self.cats = tap_cats
        self.w_tap = np.array([C.INSTORE_CATEGORIES[c][2] for c in tap_cats])
        self.w_tap /= self.w_tap.sum()
        self.w_chip = np.array([C.INSTORE_CATEGORIES[c][1] for c in tap_cats])
        self.w_chip /= self.w_chip.sum()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _norm(w):
        w = np.asarray(w, dtype=float)
        return w / w.sum()

    def _day(self, year, group="remote"):
        idx = np.flatnonzero(self.year == year)
        w = self.cal[f"mult_{group}"].to_numpy()[idx]
        return int(self.rng.choice(idx, p=w / w.sum()))

    def _ts(self, didx, hour_key):
        h = int(self.rng.choice(24, p=self.hw[hour_key]))
        return pd.Timestamp(self.days[didx]) + pd.Timedelta(seconds=h * 3600 + int(self.rng.integers(0, 3600)))

    def _pick(self, key):
        return str(self.rng.choice(self.pools[key], p=self.weights[key]))

    def _report(self, ftype, t0, t_last, total):
        med, sig = C.REPORT_DELAY[ftype]
        delay = pd.Timedelta(days=float(self.rng.lognormal(np.log(med), sig)))
        rep = max(t_last + pd.Timedelta(minutes=10), t0 + delay)
        rep = min(rep, t_last + pd.Timedelta(days=395))                 # 13-month legal limit (CMF L133-24)
        if total < 15 and self.rng.uniform() < C.UNREPORTED_SHARE_SMALL_CASES:
            return pd.NaT                                               # never noticed by the customer
        return rep

    def _new_case(self, ftype, cidx, zone, cgroup, scenario, intercepted=False):
        self.case_seq += 1
        return {"case_id": f"FC{self.case_seq:05d}", "fraud_type": ftype, "cidx": int(cidx),
                "customer_id": self.cust_id[cidx], "zone": zone, "cgroup": cgroup, "scenario_id": scenario,
                "intercepted": intercepted}

    def _row(self, case, ts, channel, amount, merchant, auth, group):
        return {"cidx": case["cidx"], "customer_id": case["customer_id"], "ts": ts, "channel": channel,
                "group": group, "amount": round(float(amount), 2), "merchant_id": merchant,
                "country": self.m_country[merchant], "category": self.m_category[merchant],
                "osmp_sector": self.m_sector[merchant], "auth_mode": auth,
                "tx_type": "withdrawal" if channel == "atm" else "purchase", "is_fraud": True,
                "case_id": case["case_id"], "fraud_type": case["fraud_type"], "scenario_id": case["scenario_id"],
                "intercepted": case["intercepted"], "on_trip": False, "contactless_rule_applied": False}

    def _gap(self, short_mean_min=12, long_p=0.2):
        if self.rng.uniform() < long_p:
            return pd.Timedelta(minutes=float(self.rng.uniform(120, 72 * 60)))
        return pd.Timedelta(minutes=float(self.rng.exponential(short_mean_min)) + 1)

    # ------------------------------------------------------------------ case types
    def remote_case(self, zone, cgroup, ftype, year, scenario="BASE", wave=None):
        intercepted = ftype == "not_received"
        w = self.w_online if cgroup == "internet" else self.w_any
        cidx = int(self.rng.choice(len(w), p=w))
        case = self._new_case(ftype, cidx, zone, cgroup, scenario, intercepted)
        if wave is not None:
            span = (wave["end"] - wave["start"]).days
            didx = int(np.flatnonzero(self.days == np.datetime64(wave["start"]))[0]) + int(self.rng.integers(0, span + 1))
        else:
            didx = self._day(year, "remote")
        t = self._ts(didx, "fraud_remote" if cgroup == "internet" else "moto")
        n_att = 1 + min(int(self.rng.poisson(1.2 if wave else 1.8)), 7)
        testing = (ftype == "number_misappropriation") and wave is None and self.rng.uniform() < C.CARD_TESTING_SHARE
        rows = []
        for a in range(n_att):
            if a:
                t = t + self._gap()
            if wave is not None:
                merchant = str(self.rng.choice(wave["merchants"][zone]))
                amount = sample_lognormal(self.rng, np.array([120.0]), 0.6, 1500.0)[0]
                auth = str(self.rng.choice(list(wave["auth_mix"]), p=list(wave["auth_mix"].values())))
            else:
                if zone == "domestic":
                    s = str(self.rng.choice(self.sectors, p=self.sector_p))
                    merchant = self._pick(f"O|{s}")
                else:
                    ids, p = self.online_foreign[zone]
                    merchant = str(self.rng.choice(ids, p=p))
                s = self.m_sector[merchant]
                if testing and a == 0:
                    amount = float(self.rng.uniform(0.5, 1.99))
                else:
                    mult = C.ONLINE_SECTOR_AMOUNT_MULT.get(s, 1.0)
                    amount = sample_lognormal(self.rng, np.array([C.FRAUD_REMOTE_MEAN_EUR * mult]), 0.9, 3000.0)[0]
                if cgroup == "moto":
                    auth = "none"
                else:
                    mix = self.auth_mix[zone]
                    auth = str(self.rng.choice(list(mix), p=list(mix.values())))
            if auth == "3ds_exempt" and amount > 500:
                auth = "sca_3ds"
            rows.append(self._row(case, t, cgroup, amount, merchant, auth, "remote"))
        case["t0"] = rows[0]["ts"]
        case["report_customer"] = self._report(ftype, case["t0"], rows[-1]["ts"], sum(r["amount"] for r in rows))
        return case, rows

    def _location_case(self, zone, ftype, year, group):
        """Victim, start time and where the fraudster uses the card (department or foreign country)."""
        if zone == "domestic":
            w = self.w_prox if ftype == "lost_stolen" else self.w_any
            cidx = int(self.rng.choice(len(w), p=w))
            didx = self._day(year, "proximity" if group == "proximity" else "atm")
            dep = self.dep[cidx] if ftype == "lost_stolen" else str(self.rng.choice(self.dep_p.index, p=self.dep_p.values))
            return cidx, didx, ("dep", dep)
        if ftype == "lost_stolen":                       # stolen during a trip, used in the trip country
            ci, di = self.trip_cells[zone]
            yr = self.year[di] == year
            k = int(self.rng.choice(np.flatnonzero(yr)))
            cidx, didx = int(ci[k]), int(di[k])
            return cidx, didx, ("ctry", TRIP_COUNTRIES[self.abroad[cidx, didx]])
        # counterfeit: card skimmed earlier, clone used abroad while the customer is at home
        for _ in range(50):
            cidx = int(self.rng.choice(len(self.w_any), p=self.w_any))
            didx = self._day(year, "atm")
            if self.abroad[cidx, didx] < 0:
                break
        pool = C.EEA_COUNTRIES if zone == "eea" else C.INTL_COUNTRIES
        ctry = str(self.rng.choice(list(pool), p=np.array(list(pool.values())) / sum(pool.values())))
        return cidx, didx, ("ctry", ctry)

    def proximity_case(self, zone, mode, ftype, year):
        cidx, didx, (kind, where) = self._location_case(zone, ftype, year, "proximity")
        case = self._new_case(ftype, cidx, zone, "proximity", "BASE", ftype == "not_received")
        t = self._ts(didx, "proximity")
        if ftype == "not_received":
            t = t + pd.Timedelta(days=int(self.rng.integers(0, 4)))       # same shopping hours, a few days later
        rows, cum = [], 0.0
        if mode == "contactless":                         # taps until the legal limit (5 taps or 150 EUR)
            n_max = 5
        else:
            n_max = 1 + min(int(self.rng.poisson(1.5 if mode == "mobile" else 1.2)), 6)
        mean = {"contactless": 30.0, "mobile": 65.0, "proximity_chip": C.FRAUD_CHIP_MEAN_EUR}[mode]
        for a in range(n_max):
            if mode == "contactless":
                amount = sample_lognormal(self.rng, np.array([30.0]), 0.55, 50.0)[0]
                if cum + amount > 150 or (a > 0 and self.rng.uniform() < 0.15):
                    break
            else:
                amount = sample_lognormal(self.rng, np.array([mean]), 0.8, 2000.0)[0]
            cum += amount
            if a:
                t = t + pd.Timedelta(minutes=float(self.rng.exponential(12)) + 2)  # thieves spend fast
            cats_w = self.w_tap if mode != "proximity_chip" else self.w_chip
            cat = str(self.rng.choice(self.cats, p=cats_w))
            key = f"I|{where}|{cat}" if kind == "dep" else f"IX|{where}"
            merchant = self._pick(key)
            auth = "none" if ftype == "counterfeit" else PX_MODE_AUTH[mode]   # cloned card: magnetic-stripe fallback
            rows.append(self._row(case, t, mode, amount, merchant, auth, "proximity"))
        if not rows:
            return case, rows
        case["t0"] = rows[0]["ts"]
        case["report_customer"] = self._report(ftype, case["t0"], rows[-1]["ts"], cum)
        return case, rows

    def atm_case(self, zone, ftype, year):
        cidx, didx, (kind, where) = self._location_case(zone, ftype, year, "atm")
        case = self._new_case(ftype, cidx, zone, "atm", "BASE", ftype == "not_received")
        t = self._ts(didx, "atm")
        rows, cum = [], 0.0
        for a in range(1 + int(self.rng.uniform() < 0.35)):
            if a:
                t = t + pd.Timedelta(minutes=float(self.rng.uniform(10, 120)))
            amount = float(self.rng.choice(C.ATM_FRAUD_AMOUNTS, p=C.ATM_FRAUD_PROBS))
            merchant = self._pick(f"A|{where}" if kind == "dep" else f"AX|{where}")
            rows.append(self._row(case, t, "atm", amount, merchant, "pin", "atm"))
            cum += amount
        case["t0"] = rows[0]["ts"]
        case["report_customer"] = self._report(ftype, case["t0"], rows[-1]["ts"], cum)
        return case, rows

    # ------------------------------------------------------------------ budget filling
    def _fill(self, budget, make, pilot=60):
        """Sequential fill: draw cases until the budget is used. When the remaining budget is smaller than a mean
        case, the next case is drawn with probability remaining / mean BEFORE its value is known, so the total
        is unbiased and the size of the cases is not biased (the mean comes from discarded pilot cases)."""
        if budget <= 0:
            return [], []
        seq0 = self.case_seq
        vals = []
        for _ in range(pilot):
            _, r = make()
            if r:
                vals.append(sum(x["amount"] for x in r))
        self.case_seq = seq0
        mean = float(np.mean(vals))
        cases, rows, acc = [], [], 0.0
        while acc < budget:
            rem = budget - acc
            if rem < mean and self.rng.uniform() > rem / mean:
                break
            case, r = make()
            if r:
                cases.append(case)
                rows.extend(r)
                acc += sum(x["amount"] for x in r)
        return cases, rows

    def generate(self, alloc, budget_by_year, inflate, wave_budget, wave_merchants):
        cases, rows = [], []
        for year, F in budget_by_year.items():
            for r in alloc.itertuples(index=False):
                key = (r.zone, r.cgroup)
                B = F * r.share * inflate[key]
                if r.cgroup == "proximity":
                    # a cloned card is a plastic card read in fallback mode: chip channel only
                    split = {"proximity_chip": 1.0} if r.fraud_type == "counterfeit" else C.PROX_FRAUD_CHANNEL_SPLIT
                    for mode, s in split.items():
                        c, x = self._fill(B * s, lambda: self.proximity_case(r.zone, mode, r.fraud_type, year))
                        cases += c
                        rows += x
                elif r.cgroup == "atm":
                    c, x = self._fill(B, lambda: self.atm_case(r.zone, r.fraud_type, year))
                    cases += c
                    rows += x
                else:
                    c, x = self._fill(B, lambda: self.remote_case(r.zone, r.cgroup, r.fraud_type, year))
                    cases += c
                    rows += x
        wave = dict(C.WAVE)
        wave["merchants"] = wave_merchants
        for zone, share in (("domestic", 1 - wave["eea_share"]), ("eea", wave["eea_share"])):
            c, x = self._fill(wave_budget * share * inflate[("W1", "internet")],
                              lambda: self.remote_case(zone, "internet", "number_misappropriation", 2025,
                                                       scenario=wave["id"], wave=wave))
            cases += c
            rows += x
        return pd.DataFrame(cases), pd.DataFrame(rows)


def wave_merchants(merchants: pd.DataFrame) -> dict:
    """The few tech & cultural online merchants where the W1 stolen numbers are spent (drill-down target)."""
    on = merchants[(merchants["channel_type"] == "online") & (merchants["osmp_sector"] == C.WAVE["sector"])]
    dom = on[on["country"] == "FR"].nlargest(4, "popularity")["merchant_id"].to_list()
    eea = on[on["country"].isin(list(C.ONLINE_FOREIGN_COUNTRIES["eea"]))].nlargest(2, "popularity")["merchant_id"].to_list()
    if not eea:
        eea = dom[:2]
    return {"domestic": dom, "eea": eea}


def empty_inflate(initial=1 / (1 - 0.25)):
    return defaultdict(lambda: initial)
