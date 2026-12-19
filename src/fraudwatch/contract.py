"""Column contract of fact_delivery.csv. The only source is config/delivery_contract.csv.

`load()` reads it, `validate()` controls any table against it (the sample today, the delivery file of step 08 tomorrow),
`export_csv()` writes a conforming file and `to_markdown()` produces the data dictionary.
"""
import pandas as pd

from .prep import CONFIG, scalar

PATH = CONFIG / "delivery_contract.csv"
SQL_TYPES = {"text": "VARCHAR", "int": "INTEGER", "flag": "TINYINT", "date": "DATE", "datetime": "TIMESTAMP",
             "decimal": "DECIMAL(14,2)", "decimal4": "DECIMAL(6,4)"}
ROLES, CLASSES = {"identifier", "dimension", "measure"}, {"additive", "semi-additive", "non-additive"}
PERSONAL_DATA = {"card number": r"(^|\D)\d{16}(\D|$)", "IBAN": r"FR\d{2}\d{10}", "e-mail": r"@", "NIR": r"(^|\D)[12]\d{14}(\D|$)"}


def load() -> pd.DataFrame:
    c = pd.read_csv(PATH, dtype=str, keep_default_na=False)
    assert c["name"].is_unique and set(c["role"]) <= ROLES and set(c["type"]) <= set(SQL_TYPES), "invalid contract"
    measures = c["role"] == "measure"
    assert set(c.loc[measures, "measure_class"]) <= CLASSES and (c.loc[~measures, "measure_class"] == "-").all()
    return c


def _violation(name: str, allowed: str) -> str | None:
    """SQL condition that is true when a value breaks the `allowed` rule."""
    kind, _, arg = allowed.partition(":")
    quoted = lambda v: f"'{v}'"  # noqa: E731
    if kind == "list":
        return f"CAST({name} AS VARCHAR) NOT IN ({', '.join(map(quoted, arg.split(',')))})"
    if kind == "regex":
        return f"NOT regexp_full_match({name}, '{arg}')"
    if kind == "range":
        low, high = arg.split("..")
        return f"{name} < '{low}' OR {name} > '{high}'"
    if kind == "min":
        return f"{name} < {arg}"
    if kind == "max_abs":
        return f"abs({name}) > {arg}"
    if kind == "ref":
        return f"{name} NOT IN (SELECT country_code FROM {arg})"
    if allowed == "-":
        return None
    raise ValueError(f"unknown rule: {allowed}")


def validate(con, table: str) -> list[tuple[str, bool]]:
    """List of (check, ok). Columns, order, types, empty values, allowed values, grain, business rules, personal data."""
    c = load()
    found = con.execute(f"DESCRIBE {table}").fetchall()
    layout_ok = [(f[0], f[1]) for f in found] == [(r.name, SQL_TYPES[r.type]) for r in c.itertuples(index=False)]
    checks = [("column names, order and types", layout_ok)]
    if not layout_ok:
        return checks
    count = lambda cond: scalar(con, f"SELECT count(*) FROM {table} WHERE {cond}")  # noqa: E731
    empty = [r.name for r in c.itertuples(index=False) if r.nullable == "no" and count(f"{r.name} IS NULL")]
    blank = [r.name for r in c.itertuples(index=False) if r.type == "text" and count(f"trim({r.name}) = ''")]
    rules = [(r.name, _violation(r.name, r.allowed)) for r in c.itertuples(index=False)]
    broken = [name for name, rule in rules if rule and count(rule)]
    texts = [r.name for r in c.itertuples(index=False) if r.type == "text"]
    leaks = [label for label, rx in PERSONAL_DATA.items() if count(" OR ".join(f"regexp_matches({t}, '{rx}')" for t in texts))]
    checks += [
        ("no empty value where it is forbidden" + (f": {empty + blank}" if empty + blank else ""), not empty + blank),
        ("every value is allowed" + (f": {broken}" if broken else ""), not broken),
        ("grain: rows = distinct transaction_id", scalar(con, f"SELECT count(*) = count(DISTINCT transaction_id) FROM {table}")),
        ("no personal data in the text columns" + (f": {leaks}" if leaks else ""), not leaks),
        ("only refunds are negative", count("(amount_eur < 0) <> (tx_type = 'refund') AND amount_eur <> 0") == 0),
        ("fraud attempted = loss + declined", count("fraud_attempt_eur <> fraud_loss_eur + fraud_declined_eur") == 0),
        ("fraud columns agree", count("(is_fraud = 1) <> (fraud_case_id IS NOT NULL) OR (is_fraud = 1) <> (fraud_report_date IS NOT NULL) "
                                      "OR is_fraud + is_legit <> 1") == 0),
        ("alert columns agree", count("(is_alert = 1) <> (alert_action <> 'NONE') OR (is_alert = 1) <> (rule_score IS NOT NULL)") == 0),
        ("dates agree", count("tx_date <> CAST(tx_datetime AS DATE) OR tx_year <> year(tx_date) OR tx_month <> month(tx_date) "
                              "OR isodow(tx_week_start) <> 1 OR tx_date - tx_week_start NOT BETWEEN 0 AND 6") == 0),
    ]
    return checks


def export_csv(con, relation: str, path) -> None:
    """UTF-8, comma, decimal point, ISO dates, header, empty = not applicable to a nullable column."""
    con.execute(f"COPY ({relation}) TO '{path.as_posix()}' (HEADER, DELIMITER ',', "
                "DATEFORMAT '%Y-%m-%d', TIMESTAMPFORMAT '%Y-%m-%dT%H:%M:%S')")


def to_markdown() -> str:
    c = load()
    esc = lambda s: s.replace("|", "\\|")  # noqa: E731
    n = c["role"].value_counts()
    out = ["# Data dictionary — delivery file `fact_delivery.csv` (brief 5.5)", "",
           "> Generated from `config/delivery_contract.csv` by `tools/build_sample_delivery.py`. Do not edit by hand: change the contract.", "",
           f"**Grain:** one row = one card authorisation attempt (`transaction_id`). **{len(c)} columns:** {n['identifier']} identifiers, "
           f"{n['dimension']} dimensions, {n['measure']} measures.", "",
           "**File format:** UTF-8, comma separator, decimal point, dates `YYYY-MM-DD`, date-times `YYYY-MM-DDTHH:MM:SS` (Paris time), one header line.", "",
           "**Conventions**",
           "- `UNKNOWN` = the value should exist but is missing. `NOT_APPLICABLE` or `NONE` = it cannot exist for this row. A dimension in text is never empty.",
           "- A few columns may be empty (marked *can be empty*): empty never means 0.",
           "- \"Fraud\" always means **known** fraud: present in the disputes file on the extraction date (10 January 2026).",
           "- In Tableau, set `tx_year`, `tx_month`, `tx_weekday`, `tx_hour` and the `is_country_repaired`, `is_sign_corrected`, `is_holiday` flags as **dimensions**.", ""]
    for role, title in (("identifier", "Identifiers"), ("dimension", "Dimensions"), ("measure", "Measures")):
        part = c[c["role"] == role]
        extra = role == "measure"
        out += [f"## {title}", "", "| Column | Type | " + ("Class | Unit | " if extra else "") + "Definition | Source | Rule | Values | Sensitivity | Used for |",
                "|" + "---|" * (10 if extra else 8)]
        for r in part.itertuples(index=False):
            values = r.allowed.partition(":")[2].replace(",", ", ") if r.allowed != "-" else "–"
            typ = r.type.replace("decimal4", "decimal (4)").replace("flag", "0/1") + (", *can be empty*" if r.nullable == "yes" else "")
            out.append(f"| `{r.name}` | {typ} | " + (f"{r.measure_class} | {r.unit} | " if extra else "")
                       + " | ".join(map(esc, (r.definition, r.source, r.rule, values, r.sensitivity, r.used_for))) + " |")
        out.append("")
    out += ["## Left out on purpose (minimisation)", "", "| Data | Reason |", "|---|---|",
            "| name, e-mail, address, NIR, IBAN, card number | identify a person; no use in the decision |",
            "| customer and card identifiers, even pseudonymised | the file feeds a public dashboard; they stay in the DuckDB warehouse |",
            "| sex, income band, marketing segment, postcode, town | not used by any KPI or chart |",
            "| currency | always EUR: the unit is in the column names |",
            "| mcc | the category and the sector give the same information, without missing values |", ""]
    return "\n".join(out)
