#!/usr/bin/env python3
"""Launch one Phase-3.6.1 Vivado trial in a fresh directory and archive metadata."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

VIVADO = Path("D:/Xilinx/Vivado/2018.1/bin/vivado.bat")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def audit(folder: Path, log: Path) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import audit361  # type: ignore

    return audit361.audit(str(folder), str(log))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--branch", required=True, choices=["A", "B", "C", "D", "REPLAY", "E", "F"])
    ap.add_argument("--input-dcp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tcl", default=str(Path(__file__).resolve().parent / "trial361.tcl"))
    ap.add_argument("--expected-input-sha")
    ap.add_argument("--step", choices=["A", "B", "C", "D"], required=True)
    ap.add_argument("--version")
    ap.add_argument("--exp")
    ap.add_argument("--note", default="")
    args = ap.parse_args()

    inp = Path(args.input_dcp)
    out = Path(args.out)
    tcl = Path(args.tcl)
    if not inp.is_file():
        print(f"ERROR input DCP missing: {inp}", file=sys.stderr)
        return 2
    if not tcl.is_file():
        print(f"ERROR tcl missing: {tcl}", file=sys.stderr)
        return 2
    if out.exists() and any(out.iterdir()):
        print(f"ERROR output dir not empty: {out}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)

    in_sha_before = sha256_file(inp)
    if args.expected_input_sha and in_sha_before != args.expected_input_sha:
        print(f"ERROR input SHA mismatch before launch: {in_sha_before} != {args.expected_input_sha}", file=sys.stderr)
        return 2

    cmd = [str(VIVADO), "-mode", "batch", "-nojournal", "-log", "vivado.log", "-source", str(tcl),
           "-tclargs", str(inp.resolve()), args.step]
    started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    t0 = time.time()
    with (out / "vivado.stdout.log").open("w", encoding="utf-8", errors="replace") as fo, \
         (out / "vivado.stderr.log").open("w", encoding="utf-8", errors="replace") as fe:
        proc = subprocess.run(cmd, cwd=str(out), stdout=fo, stderr=fe)
    elapsed = round(time.time() - t0, 1)
    finished = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    in_sha_after = sha256_file(inp)
    res_dcp = out / "result.dcp"
    res_sha = sha256_file(res_dcp) if res_dcp.is_file() else None
    meta = {
        "run_id": args.run_id,
        "branch": args.branch,
        "step": args.step,
        "version": args.version,
        "exp": args.exp,
        "note": args.note,
        "input_dcp": str(inp),
        "input_sha256_before": in_sha_before,
        "input_sha256_after": in_sha_after,
        "expected_input_sha256": args.expected_input_sha,
        "input_unchanged": in_sha_before == in_sha_after,
        "output_dcp": str(res_dcp),
        "output_sha256": res_sha,
        "output_exists": res_dcp.is_file(),
        "argv": cmd,
        "cwd": str(out),
        "started": started,
        "finished": finished,
        "duration_s": elapsed,
        "rc": proc.returncode,
    }
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "command.txt").write_text(
        f"started={started}\nfinished={finished}\ncwd={out}\nargv={cmd}\nrc={proc.returncode}\n"
        f"duration_s={elapsed}\ninput_dcp={inp}\ninput_sha256={in_sha_before}\noutput_sha256={res_sha}\n",
        encoding="utf-8")
    audit_data = None
    if (out / "after" / "route_timing.rpt").is_file() and (out / "after" / "route_status.rpt").is_file():
        try:
            audit_data = audit(out / "after", out / "vivado.log")
            (out / "audit361_after.json").write_text(json.dumps(audit_data, indent=2) + "\n", encoding="utf-8")
        except Exception as e:  # keep raw failure visible
            audit_data = {"audit_error": str(e)}
            (out / "audit361_after.json").write_text(json.dumps(audit_data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"run_id": args.run_id, "rc": proc.returncode, "duration_s": elapsed,
                      "input_unchanged": meta["input_unchanged"], "output_sha256": res_sha,
                      "audit": audit_data}, ensure_ascii=False))
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
