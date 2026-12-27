"""Assemble nine-source sync350 cores. Never write into an existing design."""
import argparse
from pathlib import Path
import hashlib
import shutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / "common/baseline/fa350"
OLD = ROOT / "02_数值计算"
SM2 = ROOT / "01_体系结构/softmax/rtl2/rtl/opt_sm.v"
CURVE = OLD / "exp/results/design/rtl/opt_exp_lane.v"
U10 = OLD / "fixed/results/u10/design/rtl/direct4.sv"


def build(out, lanes=2, exp="curve10", drop=0):
    out = Path(out)
    if lanes not in (2,8) or exp not in ("base2","curve10","fine","wide") or (drop not in ((11,) if exp=="wide" else (0,10))):
        raise ValueError((lanes, exp, drop))
    out.mkdir(parents=True, exist_ok=False)
    names = (BASE / "synth.f").read_text().splitlines()
    assert len(set(names)) == len(names) == 9
    for name in names + ["synth.f", "design.xdc"]:
        src = BASE / name
        if lanes == 2 and name == "rtl/opt_sm.v":
            src = SM2
        if drop in (10,11) and name == "rtl/direct4.sv":
            src = U10
        if exp == "curve10" and name == "rtl/opt_exp_lane.v":
            src = CURVE
        dest = out / name
        dest.parent.mkdir(exist_ok=True)
        if exp in ("fine","wide") and name == "rtl/opt_exp_lane.v":
            from fine import lane
            dest.write_text(lane(src.read_text(), wide=exp == "wide"))
        elif exp == "wide" and name == "rtl/direct4.sv":
            from fine import wide_core
            dest.write_text(wide_core(src.read_text()))
        else:
            shutil.copyfile(src, dest)
    print("EXP_MODE=1", "lanes", lanes, "exp", exp, "drop", drop, "design", out,
          "sha256(sorted by synth.f, concatenated binary SHA-256s)",
          hashlib.sha256(b"".join(hashlib.sha256((out/n).read_bytes()).digest() for n in names)).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--lanes", choices=(2,8), type=int, default=2)
    parser.add_argument("--exp", choices=("base2","curve10","fine","wide"), default="curve10")
    parser.add_argument("--drop", choices=(0,10,11), type=int, default=0)
    build(**vars(parser.parse_args()))
