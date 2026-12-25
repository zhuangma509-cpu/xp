#!/usr/bin/env python3
"""Unified Phase-3.6 entry.

Commands:
  env                      environment/tool probe (doctor36.py)
  single [opts]            clean single-row rebuild (--version --sim --case
                           --exp --prefetch --cross --profile --no-record ...)
  matrix [opts]            frozen 106-row matrix (--reuse merges existing rows,
                           --only-row/--only-version/--shard-* for subsets)
  extra --part core|lifecycle|all [--only ID]
                           R/H directed tests, negative injections, proof model,
                           lifecycle E0/E1 reset/continuous-start tests
  diff [opts]              12-pair Icarus bus/trace comparison and VCD windows
  physical [opts]          Vivado OOC run/export/parse; also
                           `physical yosys` structural cross-check and
                           `physical gate VERSION` base-8 functional gate
  summary                  aggregate summary36.json
  reverify                 manifest verify + qa36/check36.py on this tree
  package [opts]           write manifest.sha256 and review zip
                           (`--output PATH --dry-run --no-dcp-index`)

Run `python scripts/fa36.py <command> --help` for command options.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))


def call_script(script: str, args: list[str]) -> int:
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    print(f"[fa36] $ {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd)


def cmd_env(args: list[str]) -> int:
    return call_script("doctor36.py", args)


def cmd_single(args: list[str]) -> int:
    import common36 as C
    import run_matrix36 as M
    ap = argparse.ArgumentParser(prog="fa36.py single")
    ap.add_argument("--version", default="V4-RH")
    ap.add_argument("--sim", default="icarus")
    ap.add_argument("--case", default="sample")
    ap.add_argument("--exp", default="1")
    ap.add_argument("--prefetch", default="1")
    ap.add_argument("--cross", default="1")
    ap.add_argument("--profile", default="normal")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--keep-snapshot", action="store_true")
    ap.add_argument("--no-record", action="store_true")
    ap.add_argument("--record-dir", default="runs/smoke36")
    ns = ap.parse_args(args)
    rows = M.load_rows()
    matched = [r for r in rows
               if r["version"] == ns.version and r["sim"] == ns.sim and r["case"] == ns.case
               and r["exp"] == str(ns.exp) and r["prefetch"] == str(ns.prefetch)
               and r["cross"] == str(ns.cross) and r["profile"] == ns.profile]
    if len(matched) != 1:
        raise SystemExit(f"single: expected exactly 1 matrix row, matched {len(matched)}")
    row = matched[0]
    t0 = time.time()
    build_dir = C.ROOT / "runs" / f"_build36_p{os.getpid()}"
    build_dir.mkdir(parents=True, exist_ok=True)
    res = M.run_row(row, {}, build_dir, reuse=ns.reuse, keep_snapshot=ns.keep_snapshot)
    elapsed = round(time.time() - t0, 2)
    print(f"[fa36 single] status={res.get('status')} cycles={res.get('cycles')} elapsed={elapsed}s", flush=True)
    if not ns.no_record:
        rec_dir = ROOT / ns.record_dir
        rec_dir.mkdir(parents=True, exist_ok=True)
        rec = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "version": ns.version,
            "sim": ns.sim,
            "case": ns.case,
            "exp": int(ns.exp),
            "prefetch": int(ns.prefetch),
            "cross": int(ns.cross),
            "profile": ns.profile,
            "build_id": C.load_manifest(ns.version)["build_id"],
            "result": res,
            "elapsed_s": elapsed,
        }
        with (rec_dir / "smoke_records.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return 0 if res.get("status") == "PASS" else 1


def cmd_matrix(args: list[str]) -> int:
    return call_script("run_matrix36.py", args)


def cmd_extra(args: list[str]) -> int:
    return call_script("run_extra36.py", args)


def cmd_diff(args: list[str]) -> int:
    return call_script("diff36.py", args)


def cmd_physical(args: list[str]) -> int:
    if args and args[0] == "yosys":
        return call_script("yosys_phys36.py", args[1:])
    if args and args[0] == "gate":
        return call_script("check_base8_36.py", args[1:])
    if not args:
        args = ["--parse-only"]
    return call_script("physical36.py", args)


def cmd_summary(args: list[str]) -> int:
    return call_script("summarize36.py", args)


def cmd_reverify(args: list[str]) -> int:
    if args and args[0] in ("-h", "--help"):
        print("usage: fa36.py reverify\n\nVerify manifest.sha256 (when present) and run qa36/check36.py on this tree.")
        return 0
    if (ROOT / "manifest.sha256").exists():
        rc = call_script("verify_manifest36.py", [])
        if rc != 0:
            return rc
    cmd = [sys.executable, str(ROOT / "qa36" / "check36.py"), str(ROOT)]
    print(f"[fa36] $ {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd, cwd=str(ROOT))


def cmd_package(args: list[str]) -> int:
    return call_script("package36.py", args)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = sys.argv[1]
    rest = sys.argv[2:]
    table = {
        "env": cmd_env, "single": cmd_single, "matrix": cmd_matrix, "extra": cmd_extra,
        "diff": cmd_diff, "physical": cmd_physical, "summary": cmd_summary,
        "reverify": cmd_reverify, "package": cmd_package,
    }
    if cmd not in table:
        raise SystemExit(f"unknown command {cmd!r}; use one of {', '.join(table)}")
    return table[cmd](rest)


if __name__ == "__main__":
    raise SystemExit(main())
