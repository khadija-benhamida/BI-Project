"""Open reference data: download (with provenance) and parse into tidy tables.

Downloads go to data/reference/downloads/ (untouched), parsed tables to data/reference/.
SOURCES.csv records url, size, sha256, download date and licence for every file.
"""
import csv
import io
import json
import zipfile
from pathlib import Path

import pandas as pd

from .io_utils import download, make_writable
from .paths import REFERENCE, REFERENCE_DOWNLOADS

SOURCES = [
    {
        "key": "holidays",
        "file": "jours_feries_metropole.csv",
        "url": "https://etalab.github.io/jours-feries-france-data/csv/jours_feries_metropole.csv",
        "publisher": "Etalab (data.gouv.fr)",
        "licence": "Licence Ouverte 2.0 (per data.gouv.fr metadata 'lov2')",
        "use": "French public holidays (date dimension, activity multipliers, business days for refunds)",
    },
    {
        "key": "communes",
        "file": "communes_geo_api.json",
        "url": "https://geo.api.gouv.fr/communes?fields=nom,code,codesPostaux,centre,population,departement,region&format=json",
        "publisher": "Etalab - geo.api.gouv.fr",
        "licence": "Licence Ouverte 2.0 (data.gouv.fr metadata 'lov2' of the source dataset 'Decoupage administratif')",
        "use": "Customer home commune drawn proportionally to population; GPS centre; postcode",
    },
    {
        "key": "population",
        "file": "estim-pop-dep-sexe-aq-1975-2023.xls",
        "url": "https://www.insee.fr/fr/statistiques/fichier/1893198/estim-pop-dep-sexe-aq-1975-2023.xls",
        "publisher": "INSEE - Estimation de la population au 1er janvier 2023",
        "licence": "Licence Ouverte 2.0 (insee.fr legal notice, https://www.insee.fr/fr/information/2008466)",
        "use": "Age x sex distribution of adult customers per department",
    },
    {
        "key": "income",
        "file": "indic-struct-distrib-revenu-2020-SUPRA_csv.zip",
        "url": "https://www.insee.fr/fr/statistiques/fichier/6692220/indic-struct-distrib-revenu-2020-SUPRA_csv.zip",
        "publisher": "INSEE - Filosofi 2020",
        "licence": "Licence Ouverte 2.0 (insee.fr legal notice, https://www.insee.fr/fr/information/2008466)",
        "use": "Income (standard of living) deciles: income band of customers",
    },
    {
        "key": "mcc",
        "file": "mcc_codes.csv",
        "url": "https://raw.githubusercontent.com/greggles/mcc-codes/main/mcc_codes.csv",
        "publisher": "GitHub greggles/mcc-codes",
        "licence": "Unlicense (public domain)",
        "use": "Merchant Category Codes and descriptions",
    },
]


def fetch_all(logger) -> pd.DataFrame:
    """Download every reference file and write data/reference/SOURCES.csv."""
    REFERENCE_DOWNLOADS.mkdir(parents=True, exist_ok=True)
    records = []
    for s in SOURCES:
        rec = download(s["url"], REFERENCE_DOWNLOADS / s["file"])
        rec.update({k: s[k] for k in ("key", "publisher", "licence", "use")})
        logger.info(f"downloaded {s['file']}: {rec['bytes']:,} bytes sha256={rec['sha256'][:12]}...")
        records.append(rec)
    df = pd.DataFrame(records)[["key", "file", "url", "publisher", "licence", "use", "bytes", "sha256", "downloaded_utc"]]
    out = REFERENCE / "SOURCES.csv"
    make_writable(out)
    df.to_csv(out, index=False, encoding="utf-8")
    return df


# ---------------------------------------------------------------- parsers

METRO_DEPTS = {f"{i:02d}" for i in range(1, 96) if i != 20} | {"2A", "2B"}


def parse_holidays() -> pd.DataFrame:
    df = pd.read_csv(REFERENCE_DOWNLOADS / "jours_feries_metropole.csv", dtype=str)
    df = df.rename(columns={"nom_jour_ferie": "holiday_name"})
    df["date"] = pd.to_datetime(df["date"]).dt.date.astype(str)
    return df[["date", "holiday_name"]].sort_values("date").reset_index(drop=True)


def parse_communes() -> pd.DataFrame:
    raw = json.loads((REFERENCE_DOWNLOADS / "communes_geo_api.json").read_text(encoding="utf-8"))
    rows = []
    for c in raw:
        dep = (c.get("departement") or {}).get("code")
        centre = (c.get("centre") or {}).get("coordinates") or [None, None]
        pcs = c.get("codesPostaux") or []
        rows.append({
            "commune_insee": c.get("code"),
            "commune_name": c.get("nom"),
            "postcode": pcs[0] if pcs else None,
            "department_code": dep,
            "department_name": (c.get("departement") or {}).get("nom"),
            "region_code": (c.get("region") or {}).get("code"),
            "region_name": (c.get("region") or {}).get("nom"),
            "population": c.get("population"),
            "lon": centre[0],
            "lat": centre[1],
        })
    df = pd.DataFrame(rows)
    # Metropolitan France only [DESIGN]: overseas departments have other holidays and payment patterns.
    df = df[df["department_code"].isin(METRO_DEPTS)]
    df = df.dropna(subset=["population", "lat", "lon", "postcode"])
    df = df[df["population"] > 0]
    return df.reset_index(drop=True)


def parse_population(year: str = "2023") -> pd.DataFrame:
    """INSEE xls, sheet = year. Layout: department code, name, then 5-year age groups for
    'Ensemble', 'Hommes', 'Femmes'. Returns long table: department_code, sex, age_min, age_max, population."""
    path = REFERENCE_DOWNLOADS / "estim-pop-dep-sexe-aq-1975-2023.xls"
    sheet = pd.read_excel(path, sheet_name=year, header=None, dtype=object)
    # find the header row holding the age-group labels (e.g. '0 à 4 ans')
    hdr_row = None
    for i in range(min(10, len(sheet))):
        vals = [str(v) for v in sheet.iloc[i].tolist()]
        if any("0 à 4 ans" in v for v in vals):
            hdr_row = i
            break
    if hdr_row is None:
        raise ValueError("INSEE population sheet: age header row not found")
    sex_row = sheet.iloc[hdr_row - 1].ffill().tolist()
    age_row = sheet.iloc[hdr_row].tolist()
    records = []
    for _, r in sheet.iloc[hdr_row + 1:].iterrows():
        code = str(r.iloc[0]).strip()
        if code not in METRO_DEPTS:
            continue
        for j in range(2, len(age_row)):
            sex_label = str(sex_row[j])
            age_label = str(age_row[j])
            if "à" not in age_label and "plus" not in age_label:
                continue
            if sex_label.startswith("Hommes"):
                sex = "M"
            elif sex_label.startswith("Femmes"):
                sex = "F"
            else:
                continue
            nums = [int(t) for t in age_label.replace("ans", "").replace("et plus", "").split() if t.isdigit()]
            age_min = nums[0]
            age_max = nums[1] if len(nums) > 1 else 100
            pop = r.iloc[j]
            if pop is None or pd.isna(pop):
                continue
            records.append({"department_code": code, "sex": sex, "age_min": age_min, "age_max": age_max,
                            "population": int(pop)})
    df = pd.DataFrame(records)
    if df.empty:
        raise ValueError("INSEE population sheet parsed to an empty table")
    return df


def parse_income_deciles() -> pd.DataFrame:
    """Filosofi 2020 (SUPRA zip), file FILO2020_DISP_DEP.csv: deciles of DISPOSABLE income per consumption unit
    (EUR/year) for each department. Returns department_code, d1..d9 (d5 = median Q220)."""
    zpath = REFERENCE_DOWNLOADS / "indic-struct-distrib-revenu-2020-SUPRA_csv.zip"
    with zipfile.ZipFile(zpath) as z:
        text = z.read("FILO2020_DISP_DEP.csv").decode("utf-8", "ignore")
    df = pd.read_csv(io.StringIO(text), sep=";", dtype=str)
    cols = {"D120": "d1", "D220": "d2", "D320": "d3", "D420": "d4", "Q220": "d5",
            "D620": "d6", "D720": "d7", "D820": "d8", "D920": "d9"}
    out = df[["CODGEO", *cols]].rename(columns={"CODGEO": "department_code", **cols})
    for c in cols.values():
        out[c] = pd.to_numeric(out[c].str.replace(",", "."), errors="coerce")
    out = out[out["department_code"].isin(METRO_DEPTS)].dropna()
    return out.reset_index(drop=True)


def parse_mcc() -> pd.DataFrame:
    df = pd.read_csv(REFERENCE_DOWNLOADS / "mcc_codes.csv", dtype=str)
    df["mcc"] = df["mcc"].str.zfill(4)
    return df[["mcc", "edited_description"]].rename(columns={"edited_description": "mcc_description"})
