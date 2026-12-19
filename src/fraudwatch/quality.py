"""Quality indicators: one definition, used before cleaning (step 02) and after cleaning (step 05)."""
import re

import pandas as pd

from . import prep
from .paths import DOCS

QUALITY = DOCS / "02_deliverables" / "quality"
DOCUMENT = DOCS / "02_deliverables" / "03_quality_and_preparation.md"
AFTER_EXTRACTION = f"CAST(ts AS DATE) > DATE '{prep.EXTRACTION_DATE}'"


def measure_indicators(con) -> pd.DataFrame:
    """Completeness, uniqueness, validity and consistency of the typed transactions `t` (see prep.typed_transactions)."""
    validity_date = f"ts_fmt = 'iso_local' AND ts IS NOT NULL AND NOT {AFTER_EXTRACTION}"
    validity_amount = f"amt_fmt = 'plain' AND abs(amt) <= {prep.MAX_AMOUNT_EUR} AND NOT (tx_type = 'purchase' AND amt < 0)"
    consistent_ch, consistent_co = "channel = channel_clean", "country = country_clean"
    spec = [
        ("Completeness", "merchant_id filled", "merchant_id IS NOT NULL"),
        ("Completeness", "country filled", "country IS NOT NULL"),
        ("Completeness", "amount filled", "amount IS NOT NULL"),
        ("Uniqueness", "rows with a first-seen transaction_id", "copy_no = 1"),
        ("Validity", "date readable, real and inside the period", validity_date),
        ("Validity", "amount readable, plausible, right sign", validity_amount),
        ("Consistency", "channel in the reference list", consistent_ch),
        ("Consistency", "country in the reference list (filled rows)", consistent_co),
        ("Overall", "rows without any defect", f"copy_no = 1 AND merchant_id IS NOT NULL AND {validity_date} "
                                               f"AND {validity_amount} AND {consistent_ch} AND {consistent_co}"),
    ]
    rows = []
    for ind, label, cond in spec:
        base = "country IS NOT NULL" if "filled rows" in label else "true"
        good, total = con.execute(f"SELECT count(*) FILTER (WHERE coalesce({cond}, false)), count(*) FROM t WHERE {base}").fetchone()
        rows.append((ind, label, good, total, 100 * good / total))
    return pd.DataFrame(rows, columns=["indicator", "measure", "rows_ok", "rows_total", "pct"])


def update_document(blocks: dict[str, list[str]]) -> None:
    """Replace the tables written between <!-- TAG --> markers in document 03, when the document is there."""
    if not DOCUMENT.exists():
        return
    text = DOCUMENT.read_text(encoding="utf-8")
    for tag, lines in blocks.items():
        pattern = rf"<!-- {tag} -->.*?<!-- /{tag} -->"
        if not re.search(pattern, text, flags=re.S):
            raise RuntimeError(f"marker {tag} not found in {DOCUMENT.name}")
        body = f"<!-- {tag} -->\n" + "\n".join(lines) + f"\n<!-- /{tag} -->"
        text = re.sub(pattern, lambda _, b=body: b, text, flags=re.S)
    DOCUMENT.write_text(text, encoding="utf-8", newline="\n")
