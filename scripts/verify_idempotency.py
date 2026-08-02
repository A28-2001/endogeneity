"""Verify that re-running the pipeline reproduces identical output. Spec Phase 6.

    python scripts/verify_idempotency.py --snapshot     # before the re-run
    ... re-run the pipeline ...
    python scripts/verify_idempotency.py --compare      # after

Two kinds of output, checked differently.

**Parquet** is compared byte-for-byte by SHA-256. It contains no timestamps, so
literal byte-identity is the right bar and anything less is a bug.

**JSON results** carry `generated_at` and `elapsed_seconds`, which differ between
runs by design -- a wall-clock field is not a result. Those keys are stripped
recursively and everything else is hashed. This is a weaker claim than byte
identity and is stated as such rather than quietly glossed: what is verified is
that every NUMBER the pipeline produces is unchanged.

Figures are excluded: PNG encoders embed non-deterministic bytes, so hashing them
would report spurious failures. The numbers they plot are covered by the JSON.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INTERMEDIATE = REPO_ROOT / "data" / "intermediate"
RESULTS = REPO_ROOT / "results"
SNAPSHOT = REPO_ROOT / ".idempotency_snapshot.json"

# Wall-clock and timing fields: expected to differ, never a result.
VOLATILE_KEYS = {"generated_at", "elapsed_seconds", "elapsed_minutes"}


def strip_volatile(obj):
    if isinstance(obj, dict):
        return {k: strip_volatile(v) for k, v in sorted(obj.items())
                if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [strip_volatile(v) for v in obj]
    return obj


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha_json(path: Path) -> str:
    payload = strip_volatile(json.loads(path.read_text()))
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def fingerprint() -> dict:
    out: dict[str, str] = {}
    for p in sorted(INTERMEDIATE.glob("*.parquet")):
        out[f"parquet/{p.name}"] = sha_file(p)
    for p in sorted(RESULTS.glob("*.json")):
        out[f"json/{p.name}"] = sha_json(p)
    for p in sorted(RESULTS.glob("*.csv")):
        out[f"csv/{p.name}"] = sha_file(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--snapshot", action="store_true")
    g.add_argument("--compare", action="store_true")
    args = ap.parse_args()

    current = fingerprint()

    if args.snapshot:
        SNAPSHOT.write_text(json.dumps(current, indent=2, sort_keys=True))
        print(f"snapshot written: {len(current)} artefacts -> {SNAPSHOT.name}")
        return 0

    if not SNAPSHOT.exists():
        raise SystemExit("no snapshot found; run --snapshot first")
    before = json.loads(SNAPSHOT.read_text())

    added = sorted(set(current) - set(before))
    removed = sorted(set(before) - set(current))
    changed = sorted(k for k in set(before) & set(current) if before[k] != current[k])
    same = sorted(k for k in set(before) & set(current) if before[k] == current[k])

    print("=" * 72)
    print("IDEMPOTENCY CHECK")
    print("=" * 72)
    print(f"  identical : {len(same)}")
    print(f"  CHANGED   : {len(changed)}")
    print(f"  added     : {len(added)}")
    print(f"  removed   : {len(removed)}")
    for k in changed:
        print(f"    CHANGED  {k}")
    for k in added:
        print(f"    added    {k}")
    for k in removed:
        print(f"    removed  {k}")

    ok = not (changed or removed)
    print(f"\n  VERDICT: {'PASS -- re-running reproduces every artefact' if ok else 'FAIL'}")
    if not ok:
        print("  A changed artefact means the pipeline is not deterministic. Any")
        print("  result it produces is a sample from an unknown distribution, and")
        print("  no seed or version pin will make it reproducible for a reader.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
