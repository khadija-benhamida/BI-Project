"""Merchants: French in-store shops and ATMs (located where customers live), French and foreign online
shops (by OSMP sector), and in-store shops / ATMs in the countries customers travel to.
Names are generic and generated (no real brand); any resemblance to a real business is coincidental."""
import numpy as np
import pandas as pd
from faker import Faker

from . import config as C
from .paths import REFERENCE
from .sampling import choice_by_group  # noqa: F401  (re-exported for callers)

INSTORE_NAME = {
    "grocery": ["Supérette {last}", "Épicerie {last}", "Marché de {city}", "Halles {last}"],
    "bakery": ["Boulangerie {last}", "Au Fournil de {city}", "Pâtisserie {last}"],
    "restaurant": ["Restaurant {last}", "Le Bistrot de {city}", "Brasserie {last}"],
    "fast_food": ["Snack {last}", "{city} Burger", "Kebab {last}"],
    "bar_cafe": ["Café {last}", "Bar de {city}", "Le Comptoir {last}"],
    "fuel": ["Station {city}", "Relais {last}", "Garage {last}"],
    "pharmacy": ["Pharmacie {last}", "Pharmacie de {city}"],
    "clothing": ["Boutique {last}", "Mode {last}", "Atelier {first}"],
    "department_store": ["Galeries {last}", "Bazar de {city}"],
    "home_diy": ["Bricolage {last}", "Maison {last}", "Quincaillerie {last}"],
    "electronics": ["Hifi {last}", "Électro {city}", "Informatique {last}"],
    "tobacco_press": ["Tabac Presse {last}", "Le Diplomate {city}"],
    "health_practitioner": ["Cabinet {last}", "Kiné {last}", "Dentiste {last}"],
    "beauty_salon": ["Coiffure {first}", "Institut {first}", "Salon {last}"],
    "sports": ["Sport {last}", "Cycles {last}"],
    "books": ["Librairie {last}", "Livres de {city}"],
    "hotel": ["Hôtel {last}", "Hôtel de {city}"],
    "parking_transport": ["Parking {city}", "Taxi {last}", "Transports {last}"],
    "misc_retail": ["Comptoir {last}", "Cadeaux {first}", "Fleurs {first}"],
}
SYL_A = ["Vo", "Ka", "Ze", "Lu", "Mi", "Ta", "Bo", "Ri", "Sa", "No", "Fi", "Pa", "Gal", "Ori", "Vel", "Tri"]
SYL_B = ["lia", "rex", "tix", "mo", "nea", "vio", "zen", "lab", "ka", "ro", "lys", "nova", "dex", "pix"]
SECTOR_SUFFIX = {"general_retail": ["Shop", "Store", "Market"], "services": ["Services", "Pro", "Conseil"],
                 "travel_transport": ["Voyages", "Travel", "Billets"], "topup_p2p": ["Pay", "Cash", "Wallet"],
                 "telephony": ["Mobile", "Telecom"], "home_equipment": ["Maison", "Home", "Déco"],
                 "miscellaneous": ["Direct", "Club"], "tech_cultural": ["Tech", "Games", "Media", "Livres"],
                 "online_gaming": ["Bet", "Jeux", "Play"], "health_beauty": ["Beauté", "Santé", "Care"],
                 "insurance": ["Assur", "Protect"], "food": ["Food", "Gourmet", "Livraison"]}
FOREIGN_INSTORE_CATS = ["restaurant", "grocery", "hotel", "fuel", "bar_cafe", "clothing", "parking_transport", "misc_retail"]
FOREIGN_GENERIC = {"restaurant": "Restaurant", "grocery": "Market", "hotel": "Hotel", "fuel": "Fuel",
                   "bar_cafe": "Café", "clothing": "Fashion", "parking_transport": "Transport", "misc_retail": "Shop"}


def _faker(locale: str, seed: int) -> Faker:
    try:
        f = Faker(locale)
    except Exception:  # locale not available in this Faker version
        f = Faker("en_US")
    f.seed_instance(seed)
    return f


def _domestic_sector_flow_shares(targets) -> dict:
    """Legit flow share of each OSMP sector in domestic remote payments, derived so that the generated
    fraud shares (G21) and fraud rates (T11) are both respected: flow ~ fraud share / fraud rate [COMPUTED]."""
    share = targets["sector_fraud_share_domestic_internet"]["value"]
    rate = targets["sector_fraud_rate_domestic_remote"]["value"]
    raw = {k: share[k] / rate[k] for k in share}
    tot = sum(raw.values())
    return {k: v / tot for k, v in raw.items()}


def generate_merchants(rng: np.random.Generator, cust: pd.DataFrame, targets) -> pd.DataFrame:
    communes = pd.read_csv(REFERENCE / "communes_metro.csv", dtype={"commune_insee": str, "postcode": str,
                                                                     "department_code": str, "region_code": str})
    mcc = pd.read_csv(REFERENCE / "mcc_codes.csv", dtype=str).set_index("mcc")["mcc_description"]
    fr = _faker("fr_FR", C.SEED + 1)
    rows = []

    def add(**kw):
        kw["merchant_id"] = kw.pop("mid")
        rows.append(kw)

    # ---- French in-store merchants and ATMs: departments in proportion to customers (min 4 per department)
    cust_per_dep = cust["department_code"].value_counts()
    def spread(total, minimum):
        w = cust_per_dep / cust_per_dep.sum()
        n = np.maximum(minimum, np.round(w * total)).astype(int)
        return n

    com_by_dep = {k: g for k, g in communes.groupby("department_code")}
    cat_names = list(C.INSTORE_CATEGORIES)
    cat_w = np.array([C.INSTORE_CATEGORIES[c][1] + C.INSTORE_CATEGORIES[c][2] for c in cat_names])
    cat_w = cat_w / cat_w.sum()
    k = 0
    for dep, n in spread(C.N_INSTORE_MERCHANTS_FR, 4).items():
        g = com_by_dep[dep]
        p = (g["population"] / g["population"].sum()).to_numpy()
        for _ in range(n):
            cm = g.iloc[rng.choice(len(g), p=p)]
            cat = rng.choice(cat_names, p=cat_w)
            name = rng.choice(INSTORE_NAME[cat]).format(last=fr.last_name(), first=fr.first_name(), city=cm["commune_name"])
            k += 1
            code = C.INSTORE_CATEGORIES[cat][0]
            add(mid=f"M{k:05d}", merchant_name=name, siret=fr.siret().replace(" ", ""), mcc=code,
                mcc_description=mcc.get(code), category=cat, osmp_sector=None, channel_type="instore", country="FR",
                commune_insee=cm["commune_insee"], commune_name=cm["commune_name"], department_code=dep,
                lat=round(cm["lat"] + rng.normal(0, 0.01), 5), lon=round(cm["lon"] + rng.normal(0, 0.01), 5),
                popularity=rng.lognormal(0, 1.0))
    a = 0
    for dep, n in spread(C.N_ATM_FR, 2).items():
        g = com_by_dep[dep]
        p = (g["population"] / g["population"].sum()).to_numpy()
        for _ in range(n):
            cm = g.iloc[rng.choice(len(g), p=p)]
            a += 1
            add(mid=f"ATM{a:04d}", merchant_name=f"DAB {cm['commune_name']}", siret=None, mcc="6011",
                mcc_description=mcc.get("6011"), category="atm", osmp_sector=None, channel_type="atm", country="FR",
                commune_insee=cm["commune_insee"], commune_name=cm["commune_name"], department_code=dep,
                lat=round(cm["lat"], 5), lon=round(cm["lon"], 5), popularity=rng.lognormal(0, 0.5))

    # ---- online merchants: French (by OSMP sector) and foreign (EEA / international)
    flow = _domestic_sector_flow_shares(targets)
    sectors = list(flow)
    n_sector = {s: max(8, int(round(C.N_ONLINE_MERCHANTS_FR * np.sqrt(flow[s]) / sum(np.sqrt(list(flow.values())))))) for s in sectors}
    used = set()

    def brand(sector):
        for _ in range(100):
            nm = f"{rng.choice(SYL_A)}{rng.choice(SYL_B)} {rng.choice(SECTOR_SUFFIX[sector])}"
            if nm not in used:
                used.add(nm)
                return nm
        return f"{nm} {len(used)}"

    for s in sectors:
        for _ in range(n_sector[s]):
            k += 1
            code = str(rng.choice(C.ONLINE_SECTOR_MCC[s]))
            add(mid=f"M{k:05d}", merchant_name=brand(s), siret=fr.siret().replace(" ", ""), mcc=code,
                mcc_description=mcc.get(code), category="online", osmp_sector=s, channel_type="online", country="FR",
                commune_insee=None, commune_name=None, department_code=None, lat=None, lon=None,
                popularity=rng.lognormal(0, 1.2))
    for zone, countries in C.ONLINE_FOREIGN_COUNTRIES.items():
        n_zone = int(C.N_ONLINE_MERCHANTS_FOREIGN * (C.EEA_SHARE_OF_CROSS_BORDER if zone == "eea" else 1 - C.EEA_SHARE_OF_CROSS_BORDER))
        for _ in range(n_zone):
            ctry = rng.choice(list(countries), p=np.array(list(countries.values())) / sum(countries.values()))
            s = rng.choice(sectors, p=np.array([flow[x] for x in sectors]))
            k += 1
            code = str(rng.choice(C.ONLINE_SECTOR_MCC[s]))
            add(mid=f"M{k:05d}", merchant_name=brand(s), siret=None, mcc=code, mcc_description=mcc.get(code),
                category="online", osmp_sector=s, channel_type="online", country=str(ctry), commune_insee=None,
                commune_name=None, department_code=None, lat=None, lon=None, popularity=rng.lognormal(0, 1.2))

    # ---- in-store merchants and ATMs abroad (travel destinations)
    for ctry in list(C.EEA_COUNTRIES) + list(C.INTL_COUNTRIES):
        fk = _faker(C.FAKER_LOCALE.get(ctry, "en_US"), C.SEED + sum(map(ord, ctry)))  # deterministic (no hash())
        for _ in range(C.N_INSTORE_MERCHANTS_PER_FOREIGN_COUNTRY):
            cat = str(rng.choice(FOREIGN_INSTORE_CATS))
            k += 1
            code = C.INSTORE_CATEGORIES[cat][0]
            # fixed city list (Faker's city() is not reproducible across runs for some locales: hash randomisation)
            city = str(rng.choice(C.TRIP_CITIES[ctry]))
            add(mid=f"M{k:05d}", merchant_name=f"{FOREIGN_GENERIC[cat]} {fk.last_name()}", siret=None, mcc=code,
                mcc_description=mcc.get(code), category=cat, osmp_sector=None, channel_type="instore", country=ctry,
                commune_insee=None, commune_name=city, department_code=None, lat=None, lon=None,
                popularity=rng.lognormal(0, 0.8))
        for _ in range(C.N_ATM_PER_FOREIGN_COUNTRY):
            a += 1
            add(mid=f"ATM{a:04d}", merchant_name=f"ATM {C.COUNTRY_NAMES[ctry]} {a}", siret=None, mcc="6011",
                mcc_description=mcc.get("6011"), category="atm", osmp_sector=None, channel_type="atm", country=ctry,
                commune_insee=None, commune_name=None, department_code=None, lat=None, lon=None,
                popularity=rng.lognormal(0, 0.5))
    m = pd.DataFrame(rows)
    cols = ["merchant_id", "merchant_name", "siret", "mcc", "mcc_description", "category", "osmp_sector",
            "channel_type", "country", "commune_insee", "commune_name", "department_code", "lat", "lon", "popularity"]
    return m[cols]
