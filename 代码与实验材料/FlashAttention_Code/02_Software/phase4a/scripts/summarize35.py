#!/usr/bin/env python3
"""Summarize Phase-3.5 frozen verification and physical evidence."""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_csv(p: Path):
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    matrix = read_csv(ROOT / "reports" / "phase35_matrix.csv")
    extra = read_csv(ROOT / "reports" / "extra_tests.csv")
    cycles = read_csv(ROOT / "reports" / "cycles.csv")
    physical = read_csv(ROOT / "reports" / "physical.csv")
    m_by_ver = Counter(r.get("version", "") for r in matrix)
    m_pass = sum(1 for r in matrix if r.get("status") == "PASS")
    cycles_by_cfg = {}
    for r in matrix:
        if r.get("sim") == "icarus" and r.get("case") == "sample" and r.get("exp") == "2":
            k = f"{r.get('version')}_{r.get('prefetch')}{r.get('cross')}_{r.get('profile')}"
            cycles_by_cfg[k] = r.get("cycles")
    out = {
        "matrix_rows": len(matrix),
        "matrix_pass": m_pass,
        "matrix_by_version": dict(sorted(m_by_ver.items())),
        "matrix_sample_cycles": cycles_by_cfg,
        "extra_rows": len(extra),
        "extra_pass": sum(1 for r in extra if str(r.get("observed", "")).upper().startswith("PASS")),
        "cycles_rows": len(cycles),
        "physical_rows": len(physical),
        "physical_by_stage": dict(sorted(Counter(r.get("stage", "") for r in physical).items())),
        "physical_route_status": dict(sorted(Counter(r.get("status", "") for r in physical if r.get("stage") == "route").items())),
    }
    out_path = ROOT / "reports" / "summary.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
