#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phase 5 root entry: read-only independent verification of gates G0..G6.

Usage:
  python run_phase5.py
  python run_phase5.py --json verify_result.json
  python run_phase5.py --log-dir runs/final_reverify_pkg
"""
from __future__ import annotations

import argparse
import io
import json
import platform
import sys
from pathlib import Path
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
if str(ROOT / "scripts" / "phase5") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts" / "phase5"))
import verify_phase5 as V


def format_result(res):
    lines = []
    for name, g in res["gates"].items():
        if g["status"] == "PASS":
            lines.append(f"[PASS] {name} {json.dumps(g['details'], ensure_ascii=False)}")
        else:
            lines.append(f"[FAIL] {name} first_error={g['error']}")
    lines.append("PHASE5 VERIFY PASS" if res["all_pass"] else "PHASE5 VERIFY FAIL")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="", help="optional external path for JSON verify result")
    ap.add_argument("--log-dir", default="", help="optional directory to write stdout/stderr/result logs")
    args = ap.parse_args(argv)
    res = V.run_all()
    res["python_version"] = sys.version.split()[0]
    res["platform"] = platform.platform()
    text = format_result(res)
    sys.stdout.write(text)
    if args.log_dir:
        d = Path(args.log_dir)
        d.mkdir(parents=True, exist_ok=True)
        (d / "verify_stdout.txt").write_text(text, encoding="utf-8")
        (d / "verify_stderr.txt").write_text("", encoding="utf-8")
        (d / "verify_result.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.json:
        p = Path(args.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if res["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
