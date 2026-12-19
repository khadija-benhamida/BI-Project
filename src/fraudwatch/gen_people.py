"""Customers (calibrated on INSEE population and Filosofi income) and their card history."""
import unicodedata
from datetime import date

import numpy as np
import pandas as pd
from faker import Faker

from . import config as C
from .paths import REFERENCE
from .sampling import fake_pan, french_iban, french_nir
from .targets import value as target


def _ascii(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if ch.isalnum() and ord(ch) < 128).lower()


def _age_table(pop: pd.DataFrame) -> pd.DataFrame:
    """Adults only: the 15-19 group keeps 2/5 of its people (ages 18-19)."""
    t = pop[pop["age_max"] >= 18].copy()
    t.loc[t["age_min"] == 15, "population"] = (t.loc[t["age_min"] == 15, "population"] * 0.4).round()
    t.loc[t["age_min"] == 15, "age_min"] = 18
    t.loc[t["age_min"] == 95, "age_max"] = 99
    return t


def generate_customers(rng: np.random.Generator) -> pd.DataFrame:
    pop = pd.read_csv(REFERENCE / "population_dep_sex_age_2023.csv", dtype={"department_code": str})
    communes = pd.read_csv(REFERENCE / "communes_metro.csv", dtype={"commune_insee": str, "postcode": str,
                                                                     "department_code": str, "region_code": str})
    income = pd.read_csv(REFERENCE / "income_deciles_metro_2020.csv", dtype={"department_code": str}).set_index("department_code")
    ages = _age_table(pop)
    n = C.N_CUSTOMERS
    fake = Faker("fr_FR")
    fake.seed_instance(C.SEED)

    # 1. department proportional to adult population, then age x sex inside the department (INSEE 2023)
    dep_pop = ages.groupby("department_code")["population"].sum()
    deps = rng.choice(dep_pop.index.to_numpy(), size=n, p=(dep_pop / dep_pop.sum()).to_numpy())
    ages_by_dep = {k: (g.reset_index(drop=True), (g["population"] / g["population"].sum()).to_numpy())
                   for k, g in ages.groupby("department_code")}
    com_by_dep = {k: (g.reset_index(drop=True), (g["population"] / g["population"].sum()).to_numpy())
                  for k, g in communes.groupby("department_code")}
    rows = []
    ref_day = date(2025, 1, 1)
    for i, dep in enumerate(deps):
        a, pa = ages_by_dep[dep]
        g = a.iloc[rng.choice(len(a), p=pa)]
        age = int(rng.integers(g["age_min"], g["age_max"] + 1))
        c, pc = com_by_dep[dep]
        cm = c.iloc[rng.choice(len(c), p=pc)]
        birth = pd.Timestamp(ref_day) - pd.DateOffset(years=age) - pd.Timedelta(days=int(rng.integers(0, 365)))
        # 2. income: decile class uniform (by definition), value inside the department's decile bounds (Filosofi 2020)
        d = income.loc[dep] if dep in income.index else income.median()
        bounds = [0.55 * d["d1"]] + [d[f"d{j}"] for j in range(1, 10)] + [1.7 * d["d9"]]
        cls = int(rng.integers(0, 10))
        level = rng.uniform(bounds[cls], bounds[cls + 1])                  # EUR / year / consumption unit
        uc = rng.uniform(1.0, 2.1)                                          # [DESIGN] household consumption units
        monthly_income = round(level * uc / 12, -1)
        sex = g["sex"]
        first = fake.first_name_male() if sex == "M" else fake.first_name_female()
        last = fake.last_name()
        since_start = max(pd.Timestamp("1990-01-01"), birth + pd.DateOffset(years=18))
        since = since_start + (pd.Timestamp("2023-12-31") - since_start) * rng.uniform(0, 1)
        rows.append({
            "customer_id": f"CU{i + 1:06d}",
            "first_name": first, "last_name": last, "sex": sex,
            "birth_date": birth.strftime("%Y-%m-%d"), "age_2025": age,
            "email": f"{_ascii(first)}.{_ascii(last)}{int(rng.integers(1, 99))}@example.com",
            "address_line": fake.street_address(),
            "postcode": cm["postcode"], "commune_insee": cm["commune_insee"], "commune_name": cm["commune_name"],
            "department_code": dep, "region_code": cm["region_code"], "region_name": cm["region_name"],
            "lat": round(cm["lat"], 4), "lon": round(cm["lon"], 4),
            "iban": french_iban(rng, C.BANK_CODE),
            "nir": french_nir(rng, sex, birth.year, birth.month, dep, cm["commune_insee"]),
            "monthly_income_eur": monthly_income,
            "customer_since": since.strftime("%Y-%m-%d"),
        })
    cust = pd.DataFrame(rows)
    # income band = decile of the generated population (D01 lowest .. D10 highest)
    cust["income_band"] = "D" + (pd.qcut(cust["monthly_income_eur"].rank(method="first"), 10, labels=False) + 1).astype(int).map("{:02d}".format)
    cust["segment"] = np.select(
        [cust["age_2025"] <= 25, cust["income_band"].isin(["D09", "D10"]), cust["age_2025"] >= 65],
        ["young", "premium", "senior"], default="standard")
    # card product: ECB 2025 mix (debit / deferred debit / credit), credit & deferred more likely for higher incomes [DESIGN tilt]
    mix = target("card_type_mix")
    band = cust["income_band"].str[1:].astype(int).to_numpy()
    tilt = np.c_[np.ones(n) * mix["debit"] * (1.3 - band * 0.05), np.ones(n) * mix["deferred_debit"] * (0.4 + band * 0.12),
                 np.ones(n) * mix["credit"] * (0.6 + band * 0.08)]
    tilt /= tilt.sum(axis=1, keepdims=True)
    cust["card_type"] = np.array(["debit", "deferred_debit", "credit"])[(rng.uniform(size=(n, 1)) > tilt.cumsum(axis=1)).sum(axis=1)]
    cust["contactless_enabled"] = rng.uniform(size=n) < 0.97          # [DESIGN]
    return cust


# ------------------------------------------------------------------ cards (history of card numbers per customer)

def build_cards(cust: pd.DataFrame, events: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Card history. Each customer starts with one card (issued 2021-2023, valid 3 years). A card ends by
    routine renewal at expiry, or by opposition after a fraud report (replacement after a delivery gap).
    events: customer_id, end_time (opposition), reason, intercepted_card (bool), event_start.
    Returns one row per card with the period during which the CUSTOMER can use it (use_from, use_to)."""
    start = pd.Timestamp(C.START_DATE)
    ev_by_cust = {k: g.sort_values("end_time") for k, g in events.groupby("customer_id")} if len(events) else {}
    rows = []
    seq = 0

    def new_card(cid, ctype, issue, use_from, reason, used=True):
        nonlocal seq
        seq += 1
        expiry = (issue + pd.DateOffset(years=C.CARD_VALIDITY_YEARS)) + pd.offsets.MonthEnd(0)
        return {"card_id": f"CA{seq:07d}", "customer_id": cid, "pan": fake_pan(rng, C.CARD_BIN), "card_type": ctype,
                "issue_date": issue.normalize(), "expiry_date": expiry.normalize(), "use_from": use_from,
                "use_to": None, "end_reason": None, "issue_reason": reason, "used_by_customer": used}

    for c in cust.itertuples(index=False):
        issue0 = start - pd.Timedelta(days=int(rng.integers(1, 3 * 365)))
        cur = new_card(c.customer_id, c.card_type, issue0, pd.Timestamp("1900-01-01"), "initial")
        evs = ev_by_cust.get(c.customer_id)
        ev_list = list(evs.itertuples(index=False)) if evs is not None else []
        k = 0
        while True:
            next_ev = ev_list[k] if k < len(ev_list) else None
            exp_end = cur["expiry_date"] + pd.Timedelta(hours=23, minutes=59)
            if next_ev is not None and next_ev.end_time <= exp_end:
                if next_ev.intercepted_card:
                    # a replacement card was stolen in the mail: it exists, is used by the fraudster only
                    ghost = new_card(c.customer_id, c.card_type, next_ev.event_start - pd.Timedelta(days=2),
                                     next_ev.event_start, "renewal_sent", used=False)
                    ghost["use_from"] = pd.NaT
                    ghost["use_to"] = pd.NaT
                    ghost["end_reason"] = "not_received_opposed"
                    ghost["fraud_window_start"] = next_ev.event_start
                    ghost["fraud_window_end"] = next_ev.end_time
                    ghost["case_id"] = next_ev.case_id
                    rows.append(ghost)
                cur["use_to"] = next_ev.end_time
                cur["end_reason"] = "opposition_" + next_ev.reason
                rows.append(cur)
                gap = pd.Timedelta(days=C.REPLACEMENT_CARD_DELAY_DAYS)
                cur = new_card(c.customer_id, c.card_type, next_ev.end_time + pd.Timedelta(days=1),
                               next_ev.end_time + gap, "replacement")
                k += 1
                continue
            if cur["expiry_date"] <= pd.Timestamp(C.END_DATE):
                cur["use_to"] = exp_end
                cur["end_reason"] = "expired_renewed"
                rows.append(cur)
                nxt = new_card(c.customer_id, c.card_type, cur["expiry_date"] - pd.Timedelta(days=25),
                               exp_end + pd.Timedelta(minutes=1), "renewal")
                cur = nxt
                continue
            cur["use_to"] = pd.Timestamp("2099-12-31")
            cur["end_reason"] = "active"
            rows.append(cur)
            break
    cards = pd.DataFrame(rows)
    for col in ("fraud_window_start", "fraud_window_end", "case_id"):
        if col not in cards:
            cards[col] = None
    return cards


def assign_cards(tx: pd.DataFrame, cards: pd.DataFrame) -> pd.Series:
    """Card used by the customer at each transaction time (NaN when the customer had no usable card: gap)."""
    usable = cards[cards["used_by_customer"]].sort_values("use_from")[["customer_id", "card_id", "use_from", "use_to"]].copy()
    for col in ("use_from", "use_to"):                                  # same time unit on both sides (pandas 3)
        usable[col] = pd.to_datetime(usable[col]).astype("datetime64[ns]")
    left = tx[["customer_id", "ts"]].reset_index().sort_values("ts")
    left["ts"] = left["ts"].astype("datetime64[ns]")
    m = pd.merge_asof(left, usable, left_on="ts", right_on="use_from", by="customer_id", direction="backward")
    m.loc[m["ts"] > m["use_to"], "card_id"] = None
    return m.set_index("index")["card_id"].reindex(tx.index)
