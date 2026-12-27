"""Reconstruct independent candidate trees from verified release files."""
from pathlib import Path
from hashlib import sha256
import argparse
import difflib
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
COMMON = HERE.parents[1] / "common"
BASE = COMMON / "baseline/fa350"
MODES = {"u5":5, "u10":10, "u14":14, "curve10_u10":10}


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def build(root, mode, curve=None):
    subprocess.run([sys.executable, "-B", COMMON/"tools/verify.py"], check=True)
    root.mkdir(parents=True,exist_ok=True)
    if any(root.iterdir()):
        raise ValueError(f"use an empty directory: {root}")
    for filename in ("design.xdc","synth.f"):
        shutil.copyfile(BASE/filename,root/filename)
    for sub in ("rtl","vivado"):
        shutil.copytree(BASE/sub, root/sub)
        for item in [root/sub, *(root/sub).rglob("*")]:
            item.chmod(item.stat().st_mode | 0o200)
    text = (HERE/"direct4.sv").read_text()
    if text.count("localparam integer DROP=10;") != 1:
        raise ValueError("DROP template")
    (root/"rtl/direct4.sv").write_text(text.replace("localparam integer DROP=10;",
                                                   f"localparam integer DROP={MODES[mode]};"))
    if mode == "curve10_u10":
        if not curve:
            raise ValueError("--curve required for joint variant")
        shutil.copyfile(curve,root/"rtl/opt_exp_lane.v")
    # Keep OOC phases, reports and pin coverage checks, omit large gate/SDF exports.
    post = root/"vivado/post.tcl"
    s = post.read_text()
    s = s[:s.index("    write_verilog")] + s[s.index("    write_xdc"):]
    post.write_text(s.replace("SIM_EXPORT_COMPLETE","REPORT_EXPORT_COMPLETE_NO_NETLIST_OR_SDF"))
    diffs, hashes = [], []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        src = BASE / rel
        hashes.append(f"{digest(path)}  {rel}\n")
        if path.read_bytes() != src.read_bytes():
            diffs.extend(difflib.unified_diff(src.read_text().splitlines(True),path.read_text().splitlines(True),
                                              f"fa350/{rel}", f"{mode}/{rel}"))
    (root/"changes.diff").write_text("".join(diffs))
    (root/"candidate.sha256").write_text("".join(hashes))
    print(mode, "EXP_MODE=1 DROP=", MODES[mode], "manifest=", digest(root/"candidate.sha256"))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=MODES)
    parser.add_argument("out",type=Path)
    parser.add_argument("--curve",type=Path)
    args=parser.parse_args()
    build(args.out,args.mode,args.curve)
