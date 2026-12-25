#!/usr/bin/env python3
"""Aggregate Phase-3.6 matrix, extra, diff, smoke and physical evidence."""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_csv(p: Path):
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    matrix = read_csv(ROOT / "reports" / "phase36_matrix.csv")
    extra = read_csv(ROOT / "reports" / "extra36.csv")
    diff = read_csv(ROOT / "reports" / "diff36.csv")
    vcds = read_csv(ROOT / "reports" / "diff36_vcds.csv")
    physical = read_csv(ROOT / "reports" / "physical36.csv")
    run_index = read_csv(ROOT / "reports" / "run_index.csv")
    out = {
        "matrix_rows": len(matrix),
        "matrix_pass": sum(1 for r in matrix if r.get("status") == "PASS"),
        "matrix_by_version": dict(sorted(Counter(r.get("version", "") for r in matrix).items())),
        "matrix_sample_cycles": {
            f"{r['version']}_{r['exp']}": r["cycles"] for r in matrix
            if r.get("sim") == "icarus" and r.get("case") == "sample" and r.get("prefetch") == "1"
            and r.get("cross") == "1" and r.get("profile") == "normal"
        },
        "extra_rows": len(extra),
        "extra_pass": sum(1 for r in extra if r.get("status") == "PASS"),
        "extra_by_kind": dict(sorted(Counter(
            "_".join(r.get("case_id", "").split("_")[1:2]) for r in extra).items())),
        "diff_pairs": len(diff),
        "diff_pass": sum(1 for r in diff if r.get("result") == "PASS"),
        "diff_vcds": len(vcds),
        "physical_rows": len(physical),
        "physical_experiments": len(run_index) or len({r.get("run_path") for r in physical}),
        "physical_route_status": dict(sorted(Counter(
            r.get("status", "") for r in physical if r.get("stage") == "route").items())),
        "physical_route_pass": sum(
            1 for r in physical if r.get("stage") == "route"
            and r.get("status") == "COMPLETED_ROUTED_TIMING_MET_OOC_PASS"),
        "physical_route_fail_setup": sum(
            1 for r in physical if r.get("stage") == "route"
            and r.get("status") == "COMPLETED_ROUTED_TIMING_FAIL"),
    }
    for name in ("smoke35_record.json",):
        p = ROOT / "runs" / "smoke35" / name
        if p.exists():
            j = json.loads(p.read_text(encoding="utf-8"))
            out["smoke35_cases"] = len(j.get("cases", []))
            out["smoke35_all_rc0"] = all(c.get("rc") == 0 for c in j.get("cases", []))
    p = ROOT / "runs" / "smoke36" / "smoke36_record.json"
    if p.exists():
        j = json.loads(p.read_text(encoding="utf-8"))
        out["smoke36_cases"] = len(j.get("cases", []))
        out["smoke36_all_pass"] = bool(j.get("all_pass"))
    ydir = ROOT / "runs" / "physical" / "yosys_crosscheck36"
    if ydir.exists():
        jobs = []
        for sp in sorted(ydir.glob("*/summary.json")):
            try:
                jobs.append(json.loads(sp.read_text(encoding="utf-8")))
            except Exception:
                pass
        out["yosys_jobs"] = len(jobs)
        out["yosys_ok"] = sum(
            1 for j in jobs if j.get("rc") == 0 and j.get("premap_check_ok") and j.get("postmap_check_ok"))
    out_path = ROOT / "reports" / "summary36.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
