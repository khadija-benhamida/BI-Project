"""Replay the FraudWatch pipeline from scratch, step by step (numbered scripts in src/).

    python -W ignore run_pipeline.py            # all steps
    python -W ignore run_pipeline.py --from 1   # skip the downloads (reference files already there)

Each step is a separate script so it can also be run alone. Steps not written yet are listed as TODO.
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = [
    (0, "src/00_fetch_reference.py", "download + parse open reference data (holidays, communes, INSEE, MCC)"),
    (1, "src/01_generate_raw.py", "generate the synthetic raw files (seeded, read-only, SHA-256)"),
    (2, "src/02_profile_raw.py", "measure the defects before cleaning, with automatic checks OK / FAIL"),
    (3, "src/03_clean.py", "read dates and amounts, correct signs, number the duplicates"),
    (4, "src/04_conform.py", "one spelling per channel and country, repair the missing countries"),
    (5, "src/05_quarantine.py", "take out the unusable rows with a reason, reconcile rows and euros"),
    (6, "src/06_join_labels.py", "link the frauds and the alerts, replace customers and cards by codes"),
    (7, "src/07_build_star.py", "star schema in DuckDB: one fact table, nine dimensions"),
    (8, "src/08_delivery_file.py", "delivery file for Tableau, sample, control totals"),
    # TODO: 09_reconcile.py (final reconciliation document)
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", type=int, default=0)
    args = ap.parse_args()
    for num, script, what in STEPS:
        if num < args.start:
            continue
        print(f"\n=== step {num:02d}: {what}\n")
        extra = ["--skip-download"] if num == 0 and (ROOT / "data/reference/downloads").exists() else []
        r = subprocess.run([sys.executable, "-W", "ignore", str(ROOT / script), *extra], cwd=ROOT)
        if r.returncode != 0:
            sys.exit(f"step {num:02d} failed ({script})")
    print("\nPipeline finished.")


if __name__ == "__main__":
    main()
