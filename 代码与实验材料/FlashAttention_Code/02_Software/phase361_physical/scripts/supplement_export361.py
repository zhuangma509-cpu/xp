#!/usr/bin/env python3
"""Run supplemental read-only export on a DCP in a fresh process."""
from __future__ import annotations
import argparse, datetime, hashlib, json, subprocess, time
from pathlib import Path

VIVADO = Path("D:/Xilinx/Vivado/2018.1/bin/vivado.bat")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dcp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", required=True, choices=["A_in", "A_out", "E_out", "F_in", "F_out"])
    ap.add_argument("--tcl", default=str(Path(__file__).resolve().parent / "supplement_export361.tcl"))
    ap.add_argument("--expected-sha")
    a = ap.parse_args()
    dcp, out, tcl = Path(a.dcp), Path(a.out), Path(a.tcl)
    if not dcp.is_file() or not tcl.is_file():
        print("ERROR missing dcp/tcl"); return 2
    if out.exists() and any(out.iterdir()):
        print(f"ERROR out not empty: {out}"); return 2
    out.mkdir(parents=True, exist_ok=True)
    before = sha(dcp)
    if a.expected_sha and before != a.expected_sha:
        print(f"ERROR sha mismatch {before} != {a.expected_sha}"); return 2
    cmd = [str(VIVADO), "-mode", "batch", "-nojournal", "-log", "vivado.log", "-source", str(tcl),
           "-tclargs", str(dcp), str(out), a.tag]
    t0 = time.time()
    started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    with (out / "supplement.stdout.log").open("w", encoding="utf-8", errors="replace") as fo, \
         (out / "supplement.stderr.log").open("w", encoding="utf-8", errors="replace") as fe:
        p = subprocess.run(cmd, cwd=str(out), stdout=fo, stderr=fe)
    after = sha(dcp)
    meta = {"tag": a.tag, "dcp": str(dcp), "dcp_sha256_before": before, "dcp_sha256_after": after,
            "dcp_unchanged": before == after, "argv": cmd, "cwd": str(out), "started": started,
            "finished": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "duration_s": round(time.time() - t0, 1), "rc": p.returncode}
    (out / "supplement_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    (out / "supplement_command.txt").write_text(
        f"tag={a.tag}\nstarted={started}\ncwd={out}\nargv={cmd}\nrc={p.returncode}\n"
        f"duration_s={meta['duration_s']}\ndcp={dcp}\ndcp_sha256={before}\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))
    return 0 if p.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
