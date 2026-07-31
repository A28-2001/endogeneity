"""Fetch the RetailRocket ecommerce event log.

The raw CSV is never committed (see .gitignore). This script documents the
source, the expected schema, and where the file must land.

Source
------
Retailrocket recommender system dataset, published by Retail Rocket on Kaggle:

    https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset

License: CC BY-NC-SA 4.0. Non-commercial use only, attribution required,
share-alike. This study is non-commercial research and attributes the source
in the README.

Kaggle requires an account, so this script defaults to a public mirror on the
Hugging Face Hub that carries the identical file set. Integrity is verified
against the published row count and a SHA-256 recorded at first download, so a
tampered or truncated mirror fails loudly rather than silently corrupting the
analysis. Use --source kaggle to pull from Kaggle instead if you have
credentials configured (~/.kaggle/kaggle.json).

Expected schema of events.csv
-----------------------------
    timestamp       Unix epoch MILLISECONDS (not seconds)
    visitorid       user identifier
    event           one of {view, addtocart, transaction}
    itemid          product identifier
    transactionid   populated only on transaction rows, else empty

Roughly 2.76M events over ~4.5 months.

Usage
-----
    python scripts/download_data.py
    python scripts/download_data.py --source kaggle
    python scripts/download_data.py --force        # re-download
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
EVENTS_CSV = RAW_DIR / "events.csv"

# Public Hugging Face mirror of the Kaggle dataset.
HF_URL = (
    "https://huggingface.co/datasets/DanielKiani/RetailRocket-Recommender-Data"
    "/resolve/main/data/RetailRocket-Recommender-Data/data/events.csv"
)
KAGGLE_DATASET = "retailrocket/ecommerce-dataset"

# Integrity constants. EXPECTED_ROWS is the count published with the dataset;
# EXPECTED_SHA256 was recorded on the 2026-07-31 download and pins the exact
# bytes so a silently-changed mirror is caught.
EXPECTED_ROWS = 2_756_101
EXPECTED_SHA256 = "3745aa83238b1e6d44d8fda209807899f420084398f94ddf745f3cbcfecbf9e7"
EXPECTED_HEADER = "timestamp,visitorid,event,itemid,transactionid"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path: Path) -> None:
    """Fail loudly on a truncated, tampered, or wrong-schema file."""
    with path.open() as fh:
        header = fh.readline().strip()
        rows = sum(1 for _ in fh)

    problems = []
    if header != EXPECTED_HEADER:
        problems.append(f"header is {header!r}, expected {EXPECTED_HEADER!r}")
    if rows != EXPECTED_ROWS:
        problems.append(f"{rows:,} data rows, expected {EXPECTED_ROWS:,}")

    digest = sha256(path)
    if digest != EXPECTED_SHA256:
        problems.append(f"sha256 {digest}, expected {EXPECTED_SHA256}")

    if problems:
        raise SystemExit(
            "events.csv failed integrity checks:\n  - " + "\n  - ".join(problems)
        )

    print(f"  verified: {rows:,} rows, sha256 {digest[:16]}...")


def download_hf(dest: Path) -> None:
    import urllib.request

    print(f"  downloading from Hugging Face mirror -> {dest}")
    urllib.request.urlretrieve(HF_URL, dest)


def download_kaggle(dest: Path) -> None:
    print(f"  downloading from Kaggle ({KAGGLE_DATASET}) -> {dest.parent}")
    subprocess.run(
        ["kaggle", "datasets", "download", "-d", KAGGLE_DATASET,
         "-f", "events.csv", "-p", str(dest.parent), "--unzip"],
        check=True,
    )


# ------------------------------------------------------------------ MovieLens
# MovieLens 32M, GroupLens Research. Free download, no account required.
#   https://grouplens.org/datasets/movielens/32m/
# Usage license: research use with citation, redistribution not permitted, so
# the extracted CSVs are gitignored like every other raw file.
ML_URL = "https://files.grouplens.org/datasets/movielens/ml-32m.zip"
ML_DIR = RAW_DIR / "ml-32m"
ML_EXPECTED_RATINGS = 32_000_204


def download_movielens(force: bool = False) -> None:
    import urllib.request
    import zipfile

    zip_path = RAW_DIR / "ml-32m.zip"
    if not zip_path.exists() or force:
        print(f"  downloading {ML_URL} -> {zip_path}")
        urllib.request.urlretrieve(ML_URL, zip_path)
    if not ML_DIR.exists() or force:
        print(f"  extracting -> {ML_DIR}")
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(RAW_DIR)

    ratings = ML_DIR / "ratings.csv"
    with ratings.open() as fh:
        fh.readline()
        n = sum(1 for _ in fh)
    if n != ML_EXPECTED_RATINGS:
        raise SystemExit(
            f"ratings.csv has {n:,} rows, expected {ML_EXPECTED_RATINGS:,}"
        )
    print(f"  verified: {n:,} ratings")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", choices=("retailrocket", "movielens"),
                    default="retailrocket")
    ap.add_argument("--source", choices=("hf", "kaggle"), default="hf",
                    help="retailrocket only")
    ap.add_argument("--force", action="store_true", help="re-download even if present")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    if args.dataset == "movielens":
        download_movielens(force=args.force)
        print("OK")
        return 0

    if EVENTS_CSV.exists() and not args.force:
        print(f"events.csv already present at {EVENTS_CSV}")
    else:
        if args.source == "kaggle":
            download_kaggle(EVENTS_CSV)
        else:
            download_hf(EVENTS_CSV)

    print("verifying integrity...")
    verify(EVENTS_CSV)
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
