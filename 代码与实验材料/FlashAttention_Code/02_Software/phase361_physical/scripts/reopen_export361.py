#!/usr/bin/env python3
"""Independent fresh-process reopen/export of a routed DCP via reopen_export361.tcl."""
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--dcp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tcl", default=str(Path(__file__).resolve().parent / "reopen_export361.tcl"))
    ap.add_argument("--expected-sha")
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    dcp = Path(args.dcp)
    out = Path(args.out)
    tcl = Path(args.tcl)
    if not dcp.is_file() or not tcl.is_file():
        print("ERROR missing dcp/tcl", file=sys.stderr)
        return 2
    if out.exists() and any(out.iterdir()):
        print(f"ERROR out dir not empty: {out}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    before = sha256_file(dcp)
    if args.expected_sha and before != args.expected_sha:
        print(f"ERROR dcp SHA mismatch: {before} != {args.expected_sha}", file=sys.stderr)
        return 2
    cmd = [str(VIVADO), "-mode", "batch", "-nojournal", "-log", "vivado.log",
           "-source", str(tcl), "-tclargs", str(dcp), str(out)]
    started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    t0 = time.time()
    with (out / "reopen.stdout.log").open("w", encoding="utf-8", errors="replace") as fo, \
         (out / "reopen.stderr.log").open("w", encoding="utf-8", errors="replace") as fe:
        proc = subprocess.run(cmd, cwd=str(out), stdout=fo, stderr=fe)
    elapsed = round(time.time() - t0, 1)
    after = sha256_file(dcp)
    meta = {
        "run_id": args.run_id, "label": args.label, "dcp": str(dcp),
        "dcp_sha256_before": before, "dcp_sha256_after": after,
        "dcp_unchanged": before == after, "argv": cmd, "cwd": str(out),
        "started": started, "finished": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "duration_s": elapsed, "rc": proc.returncode,
    }
    (out / "reopen_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "reopen_command.txt").write_text(
        f"started={started}\ncwd={out}\nargv={cmd}\nrc={proc.returncode}\nduration_s={elapsed}\n"
        f"dcp={dcp}\ndcp_sha256={before}\n", encoding="utf-8")
    if proc.returncode == 0 and (out / "route_timing.rpt").is_file() and (out / "route_status.rpt").is_file():
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            import audit361  # type: ignore
            a = audit361.audit(str(out), str(out / "vivado.log"))
            (out / "audit361_reopen.json").write_text(json.dumps(a, indent=2) + "\n", encoding="utf-8")
        except Exception as e:
            (out / "audit361_reopen.json").write_text(json.dumps({"audit_error": str(e)}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
