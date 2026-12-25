#!/usr/bin/env python3
"""Shared CSV/report helpers for Phase 3.5."""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTRA_HEADER = ["version", "mode", "seed/trigger", "expected", "observed", "coverage count", "log path"]


def rel(p) -> str:
    p = Path(p)
    try:
        return p.resolve().relative_to(ROOT.resolve()).as_posix()
    except Exception:
        return p.as_posix()


def upsert_extra(rows):
    path = ROOT / "reports" / "extra_tests.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    keep = {}
    if path.exists():
        try:
            with path.open(encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    key = (r.get("version", ""), r.get("mode", ""))
                    if key[0] or key[1]:
                        keep[key] = r
        except Exception:
            pass
    for r in rows:
        rr = {k: r.get(k, "") for k in EXTRA_HEADER}
        keep[(rr["version"], rr["mode"])] = rr
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=EXTRA_HEADER)
        w.writeheader()
        for key in sorted(keep):
            w.writerow(keep[key])
    return len(keep)


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
