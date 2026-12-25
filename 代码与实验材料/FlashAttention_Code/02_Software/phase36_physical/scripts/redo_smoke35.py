#!/usr/bin/env python3
"""Redo the missing Phase-3.5 smoke raw logs from the frozen Phase-3.5 delivery.

Extracts FlashAttention_Phase35_Review.zip (SHA verified against the taskbook
value) into a fresh short ASCII directory, runs the original Phase-3.5 entry
points, and copies raw logs into phase36/runs/smoke35/ with explicit dates.
Existing old records are kept separate and never overwritten.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FA = ROOT.parent
ZIP = FA / "FlashAttention_Phase35_Review.zip"
WANT_SHA = "e9cc44abd31a69358dce4f21e3d463fa463869b712dbd51925d627c75aea7ecb"
EXTRACT = Path("C:/fa35orig_smoke_20261221")
OUT = ROOT / "runs" / "smoke35"

CASES = [
    ("V3_lut_normal", "V3", "0", "1", "1", "normal"),
    ("V3_base2_normal", "V3", "1", "1", "1", "normal"),
    ("V3_base2_stress", "V3", "1", "1", "1", "stress"),
    ("V0_lut_normal_official_sample", "V0", "0", "1", "1", "normal"),
]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def run(cmd, cwd=None, timeout=900):
    r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, timeout=timeout)
    return {
        "cmd": " ".join(str(x) for x in cmd), "rc": r.returncode,
        "stdout": r.stdout.decode("utf-8", "replace"), "stderr": r.stderr.decode("utf-8", "replace"),
    }


def main():
    if sha(ZIP) != WANT_SHA:
        raise SystemExit(f"Phase-3.5 zip SHA mismatch: {sha(ZIP)} != {WANT_SHA}")
    if EXTRACT.exists():
        raise SystemExit(f"refusing to overwrite existing extraction dir {EXTRACT}")
    EXTRACT.mkdir(parents=True)
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(EXTRACT)
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    rec = {"redo_started": stamp, "zip": ZIP.name, "zip_sha256": sha(ZIP),
           "extract_dir": str(EXTRACT), "note": "fresh redo from frozen Phase-3.5 review zip; old records kept separate"}
    # Original manifest verification and environment doctor
    vm = run([sys.executable, "scripts/verify_manifest35.py", "."], cwd=EXTRACT)
    (OUT / "verify_manifest35.log").write_text(
        f"# time={stamp}\n# cmd={vm['cmd']}\n# rc={vm['rc']}\n{vm['stdout']}\n{vm['stderr']}", encoding="utf-8")
    envr = run([sys.executable, "scripts/fa35.py", "env", "--log", "runs/smoke35_doctor.log"], cwd=EXTRACT)
    (OUT / "doctor35_orig.log").write_text(
        f"# time={stamp}\n# cmd={envr['cmd']}\n# rc={envr['rc']}\n{envr['stdout']}\n{envr['stderr']}", encoding="utf-8")
    rec["manifest_rc"] = vm["rc"]
    rec["doctor_rc"] = envr["rc"]
    cases_out = []
    for name, ver, exp, pf, cr, prof in CASES:
        cmd = [sys.executable, "scripts/fa35.py", "single", "--version", ver, "--sim", "icarus",
               "--case", "sample", "--exp", exp, "--prefetch", pf, "--cross", cr, "--profile", prof]
        t = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        r = run(cmd, cwd=EXTRACT)
        row_id = f"{ver}_icarus_sample_e{exp}p{pf}c{cr}_{prof}"
        row_dir = EXTRACT / "runs" / "matrix" / row_id
        d = OUT / name
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        (d / "command.txt").write_text(
            f"time={t}\ncwd={EXTRACT}\ncmd={r['cmd']}\nrc={r['rc']}\n", encoding="utf-8")
        (d / "stdout.log").write_text(r["stdout"], encoding="utf-8", errors="replace")
        (d / "stderr.log").write_text(r["stderr"], encoding="utf-8", errors="replace")
        copied = []
        for nm in ("run.log", "compile_custom.log", "sim_custom.log", "row_result.json",
                   "official/compile_official.log", "official/sim_official.log", "build/summary.txt"):
            sp = row_dir / nm
            if sp.exists():
                dp = d / nm
                dp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sp, dp)
                copied.append(nm)
        # Copy the original smoke record line appended during this run
        sr = EXTRACT / "runs" / "smoke" / "smoke_records.jsonl"
        if sr.exists():
            shutil.copy2(sr, OUT / "smoke_records_redo.jsonl")
        cases_out.append({"name": name, "time": t, "rc": r["rc"], "row_dir": row_id,
                          "copied": copied, "stdout_last": r["stdout"].strip().splitlines()[-3:]})
        print(f"[{'PASS' if r['rc']==0 else 'FAIL'}] smoke35 {name} rc={r['rc']} copied={len(copied)}", flush=True)
    rec["cases"] = cases_out
    (OUT / "smoke35_record.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (OUT / "README.md").open("w", encoding="utf-8") as f:
        f.write("# Phase-3.5 smoke redo (2026-12-21)\n\n")
        f.write(f"- Frozen delivery: `{ZIP.name}` SHA-256 `{sha(ZIP)}` (matches taskbook).\n")
        f.write(f"- Fresh extraction: `{EXTRACT}`; original Phase-3.5 scripts/manifests/sources used.\n")
        f.write(f"- Started: {stamp}.\n")
        f.write("- Old records: Phase-3.5 delivery docs/smoke_record.md and any pre-existing records remain in the original Phase-3.5 tree and are not overwritten; this directory contains only the dated redo.\n")
        f.write("- Cases and results:\n")
        for c in cases_out:
            f.write(f"  - `{c['name']}`: rc={c['rc']}, time={c['time']}, stdout={c['stdout_last']}\n")


if __name__ == "__main__":
    main()
