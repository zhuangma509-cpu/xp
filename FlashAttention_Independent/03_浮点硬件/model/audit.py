"""Check the archived raw outputs, all case fingerprints, examples and paired runs."""
import argparse
import csv
from pathlib import Path
import hashlib
import numpy as np
from public_qk import ROOT, ref


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check(dest, golden=None):
    if not __debug__:
        raise RuntimeError("never use -O")
    for line in (dest/"sources.sha256").read_text().splitlines():
        expect, member = line.split("  ", 1)
        assert sha(ROOT/member) == expect, member
    with (dest/"metrics.csv").open() as f:
        rows = {(r["case"],r["group"]):r for r in csv.DictReader(f)}
    with (dest/"diagnostics.csv").open() as f:
        diag = {r["case"]:r for r in csv.DictReader(f)}
    assert len(diag) == 38 and len(rows) == 38*17
    assert (rows["fix_base2","all"]["diff"], rows["fix_base2","all"]["code_maximum"]) == (
        "233090", "31")
    assert (diag["ideal"]["near"],diag["ideal"]["exact"]) == ("10157","5910")
    assert diag["mx0"]["total_sat"] == "204776" and diag["mx1"]["total_sat"] == "0"
    assert diag["mx1"]["sha256_u16be"] == diag["e4_qkv"]["sha256_u16be"]
    assert sha(dest/"qk_q18.i64be") == (
        "b89b4e2c2fb815351d41dd968b15d1eb7d937c407d7515e874a9aac17d818b75")
    x, _ = ref.public()
    real, tg = ref.mathematical(x)
    for name, d in diag.items():
        p = Path("raw") / (name+".npz")
        with np.load(dest/p) as a:
            pre, out = a["pre"], a["out"]
        assert np.isfinite(pre).all() and pre.shape == out.shape == tg.shape
        assert ref.sha(out.astype(">u2").tobytes()) == d["sha256_u16be"]
        m = ref.metrics(out, real, tg)
        for k, value in m.items():
            assert float(rows[name,"all"][k]) == value, (name,k)
        if golden:
            with np.load(golden/p) as b:
                assert np.array_equal(out, b["out"]) and np.array_equal(pre,b["pre"]), name
    with np.load(dest/"handoff.npz") as a:
        assert np.array_equal(a["uq88"], x[a["ids"]])
        # Recompute each 8-term local dot in exact Q9 integers from exported bytes.
        def decode(c):
            c = c.astype(np.int64)
            exp = c >> 3
            return ((c%8)+8*(exp!=0)) << np.maximum(exp-1,0)
        for h in (0,1):
            v = decode(a["e4_code"][:,2,8*h:8*h+8])
            p = decode(a[f"p{h}_code"])
            assert np.array_equal(p@v, a[f"u{h}_q18"])
        if golden:
            with np.load(golden/"handoff.npz") as b:
                assert a.files == b.files and all(np.array_equal(a[k],b[k]) for k in b.files)
    if golden:
        for p in ("metrics.csv","paired.csv","diagnostics.csv","special.csv","worst.json",
                  "flips.csv","factors.csv","sources.sha256","qkv.u8","qk_q18.i64be"):
            assert sha(dest/p) == sha(golden/p), p
    print("PASS raw", len(diag), "cases x 614400 words; common metrics, IDs, hashes and PV",
          "exact replay" if golden else "archived results")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dest",type=Path)
    ap.add_argument("--against",type=Path)
    args = ap.parse_args()
    check(args.dest, args.against)
