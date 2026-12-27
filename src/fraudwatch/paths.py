"""Project folders. Every script uses these constants, never hard-coded paths."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
REFERENCE = DATA / "reference"
REFERENCE_DOWNLOADS = REFERENCE / "downloads"
RAW = DATA / "raw"
STAGING = DATA / "staging"
CLEAN = DATA / "clean"             # clean data downloaded from the Releases page
REJECTS = DATA / "rejects"
QUARANTINE = DATA / "quarantine"
DELIVERY = DATA / "delivery"
GENERATOR = DATA / "_generator"   # answer key, ground truth, calibration: NEVER an input of the cleaning pipeline
LOGS = ROOT / "logs"
DOCS = ROOT / "docs"
REPORTS = DOCS / "03_reports"


def ensure_dirs() -> None:
    for p in (REFERENCE, REFERENCE_DOWNLOADS, RAW, STAGING, REJECTS, QUARANTINE, DELIVERY, GENERATOR, LOGS, REPORTS):
        p.mkdir(parents=True, exist_ok=True)
