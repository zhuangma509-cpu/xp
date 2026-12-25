#!/usr/bin/env python3
"""Unified Phase-3.5 entry: env / single / matrix / extra / synth-impl / summary / reverify / package."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))


def call_script(script: str, args: list[str]) -> int:
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    print(f"[fa35] $ {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd)


def cmd_env(args: list[str]) -> int:
    return call_script("doctor35.py", args)


def cmd_single(args: list[str]) -> int:
    import common35 as C
    import run_matrix35 as M
    ap = argparse.ArgumentParser(prog="fa35.py single")
    ap.add_argument("--version", default="V3")
    ap.add_argument("--sim", default="icarus")
    ap.add_argument("--case", default="sample")
    ap.add_argument("--exp", default="1")
    ap.add_argument("--prefetch", default="1")
    ap.add_argument("--cross", default="1")
    ap.add_argument("--profile", default="normal")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--keep-snapshot", action="store_true")
    ap.add_argument("--no-record", action="store_true")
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
    build_dir = C.ROOT / "runs" / "_build"
    build_dir.mkdir(parents=True, exist_ok=True)
    res = M.run_row(row, {}, build_dir, reuse=ns.reuse, keep_snapshot=ns.keep_snapshot)
    elapsed = round(time.time() - t0, 2)
    print(f"[fa35 single] status={res.get('status')} cycles={res.get('cycles')} elapsed={elapsed}s", flush=True)
    if not ns.no_record:
        rec_dir = C.ROOT / "runs" / "smoke"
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
    return call_script("run_matrix35.py", args)


def cmd_extra(args: list[str]) -> int:
    return call_script("run_extra35.py", args)


def cmd_synth_impl(args: list[str]) -> int:
    if args and args[0] == "yosys":
        return call_script("yosys_phys35.py", args[1:])
    if args and args[0] == "loader":
        return call_script("loader_phys35.py", args[1:])
    if not args:
        args = ["--parse-only"]
    return call_script("physical35.py", args)


def cmd_summary(args: list[str]) -> int:
    rc = call_script("summarize35.py", [])
    if rc != 0:
        return rc
    return call_script("cycles35.py", []) if "--with-cycles" in args else 0


def cmd_reverify(args: list[str]) -> int:
    rc = call_script("doctor35.py", [])
    if rc != 0:
        return rc
    if (ROOT / "manifest.sha256").exists():
        rc = call_script("verify_manifest35.py", [str(ROOT)])
        if rc != 0:
            return rc
    cmd = [sys.executable, str(ROOT / "qa" / "check35.py"), str(ROOT)]
    print(f"[fa35] $ {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd, cwd=str(ROOT))


def cmd_package(args: list[str]) -> int:
    return call_script("package35.py", args)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = sys.argv[1]
    rest = sys.argv[2:]
    table = {
        "env": cmd_env, "single": cmd_single, "matrix": cmd_matrix, "extra": cmd_extra,
        "synth-impl": cmd_synth_impl, "summary": cmd_summary,
        "reverify": cmd_reverify, "package": cmd_package,
    }
    if cmd not in table:
        raise SystemExit(f"unknown command {cmd!r}; use one of {', '.join(table)}")
    return table[cmd](rest)


if __name__ == "__main__":
    raise SystemExit(main())
