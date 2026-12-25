#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Real negative tests on copied working package directories.

Each copy is mutated in exactly one targeted place, then the independent
verifier is invoked as a subprocess.  The original package files are never
modified.  Captured real rc/stdout/stderr and the observed first error are
written under --log-dir (if provided).  A test passes only when rc != 0 and the
expected gate fails.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parents[2]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def copy_pkg(src: Path, dst: Path):
    def ignore(dirpath, names):
        out = set()
        if "__pycache__" in names:
            out.add("__pycache__")
        for n in names:
            if n.endswith((".pyc", ".pyo", ".vvp")):
                out.add(n)
            if Path(dirpath).resolve() == src.resolve() and n == "manifest.sha256":
                out.add(n)
        return out
    shutil.copytree(src, dst, ignore=ignore)


def run_verifier(copy: Path):
    cmd = [sys.executable, "-B", str(copy / "scripts" / "phase5" / "verify_phase5.py")]
    p = subprocess.run(cmd, cwd=str(copy), capture_output=True, text=True, timeout=240)
    fail = ""
    gate = ""
    for ln in p.stdout.splitlines():
        if ln.startswith("[FAIL]"):
            fail = ln.strip()
            m = re.match(r"\[FAIL\] (G\d+[^ ]*)", fail)
            if m:
                gate = m.group(1)
            break
    return p.returncode, p.stdout, p.stderr, gate, fail


def mutate_bus_beat(copy: Path):
    p = copy / "evidence" / "traces" / "existing" / "V4-RH_icarus_sample_e0p1c1_normal" / "bus_trace.csv"
    rows = list(csv.DictReader(p.open(newline="", encoding="utf-8")))
    fields = list(rows[0].keys())
    hit = False
    for r in rows:
        if int(r["cycle"]) == 20 and int(r["en"], 16) != 0:
            r["en"] = "00"
            hit = True
            break
    assert hit, "cycle 20 active beat not found"
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return "evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/bus_trace.csv cycle20 en ff->00"


def mutate_sm_score(copy: Path):
    p = copy / "evidence" / "traces" / "existing" / "V4-RH_icarus_sample_e0p1c1_normal" / "trace.txt"
    lines = p.read_text(encoding="utf-8").splitlines()
    hit = False
    for i, ln in enumerate(lines):
        tok = ln.split()
        if len(tok) >= 18 and tok[0] == "SM":
            # change one Exp P score value without updating dblock sum token
            tok[14] = "7fff" if tok[14] != "7fff" else "7ffe"
            lines[i] = " ".join(tok)
            hit = True
            break
    assert hit, "SM line not found"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "evidence/traces/existing/.../trace.txt first SM P score token[14]->7fff (sum token unchanged)"


def mutate_4c_score(copy: Path):
    p = copy / "results" / "4c_row_diagnostics.csv"
    rows = list(csv.DictReader(p.open(newline="", encoding="utf-8")))
    fields = list(rows[0].keys())
    hit = False
    for r in rows:
        if r["case_idx"] == "172" and r["row_idx0"] == "7" and r["config"] == "E4-direct":
            old = float(r["score_08"])
            r["score_08"] = str(old + 1.0)
            hit = True
            break
    assert hit
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return "results/4c_row_diagnostics.csv case172 row7 E4-direct score_08 +1.0"


def mutate_event_overlap(copy: Path):
    p = copy / "results" / "schedule_events.csv"
    rows = list(csv.DictReader(p.open(newline="", encoding="utf-8")))
    fields = list(rows[0].keys())
    hit = False
    for r in rows:
        if r["model_row_id"] == "SCHED_S8_constrained_prefetch_pipeline_M8" and r["task_name"] == "PV_qb0_kb0_f1":
            dur = int(r["end_cycle"]) - int(r["start_cycle"])
            r["start_cycle"] = "180"  # overlaps previous PV f0 [148,182], keep duration valid
            r["end_cycle"] = str(180 + dur)
            hit = True
            break
    assert hit
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return "results/schedule_events.csv SCHED_S8_constrained_prefetch_pipeline_M8 PV_qb0_kb0_f1 start 183->180 (array double occupancy)"


def mutate_final_csv(copy: Path):
    p = copy / "results" / "exp_comparison.csv"
    rows = list(csv.DictReader(p.open(newline="", encoding="utf-8")))
    fields = list(rows[0].keys())
    hit = False
    for r in rows:
        if r["row_id"] == "ACC_MODE_FINAL_LUT_sample":
            r["MAE"] = str(float(r["MAE"]) * 1.01)
            hit = True
            break
    assert hit
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return "results/exp_comparison.csv ACC_MODE_FINAL_LUT_sample MAE *1.01"


def mutate_manifest(copy: Path):
    subprocess.run([sys.executable, "-B", str(copy / "scripts" / "phase5" / "make_manifest.py"),
                    "--root", str(copy)], check=True, capture_output=True, text=True)
    p = copy / "README.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nmanifest tamper probe\n", encoding="utf-8")
    return "README.md appended after valid manifest generated (manifest hash mismatch)"


TESTS = [
    ("neg_01_bus_beat", "G2", mutate_bus_beat),
    ("neg_02_sm_score", "G3", mutate_sm_score),
    ("neg_03_4c_score", "G1", mutate_4c_score),
    ("neg_04_event_double_occupy", "G5", mutate_event_overlap),
    ("neg_05_tamper_final_csv_number", "G3", mutate_final_csv),
    ("neg_06_manifest_tamper", "G0", mutate_manifest),
]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", default=str(PKG))
    ap.add_argument("--log-dir", default="")
    args = ap.parse_args(argv)
    src = Path(args.package).resolve()
    logdir = Path(args.log_dir) if args.log_dir else None
    if logdir:
        logdir.mkdir(parents=True, exist_ok=True)
    protected = [
        src / "results" / "exp_comparison.csv",
        src / "results" / "4c_row_diagnostics.csv",
        src / "results" / "schedule_events.csv",
        src / "evidence" / "traces" / "existing" / "V4-RH_icarus_sample_e0p1c1_normal" / "bus_trace.csv",
        src / "evidence" / "traces" / "existing" / "V4-RH_icarus_sample_e0p1c1_normal" / "trace.txt",
    ]
    before = {str(p.relative_to(src)): sha256(p) for p in protected}
    summary = []
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="fa5_neg_") as td:
        td = Path(td)
        for name, expected_gate, mutator in TESTS:
            copy = td / name
            copy_pkg(src, copy)
            desc = mutator(copy)
            rc, out, err, gate, fail_line = run_verifier(copy)
            ok = (rc != 0 and gate.startswith(expected_gate) and bool(fail_line))
            rec = {"test": name, "expected_gate": expected_gate, "mutation": desc,
                   "rc": rc, "observed_fail_line": fail_line, "observed_gate": gate,
                   "ok": ok}
            summary.append(rec)
            if logdir:
                (logdir / f"{name}.stdout.txt").write_text(out, encoding="utf-8")
                (logdir / f"{name}.stderr.txt").write_text(err, encoding="utf-8")
                (logdir / f"{name}.meta.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
            print(("PASS" if ok else "FAIL"), name, "rc", rc, "gate", gate, "first_error", fail_line)
            if not ok:
                all_ok = False
    after = {str(p.relative_to(src)): sha256(p) for p in protected}
    untouched = before == after
    result = {"all_negative_tests_ok": all_ok, "original_results_untouched": untouched,
              "tests": summary, "protected_hashes_before": before, "protected_hashes_after": after}
    if logdir:
        (logdir / "summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print("original_results_untouched", untouched)
    print("NEGATIVE TESTS PASS" if all_ok and untouched else "NEGATIVE TESTS FAIL")
    return 0 if all_ok and untouched else 1


if __name__ == "__main__":
    sys.exit(main())
