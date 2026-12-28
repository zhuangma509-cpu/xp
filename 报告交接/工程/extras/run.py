"""Standalone Q15 and FP8 checks. Only NEW_OUTPUT is writable."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
if not __debug__:
    raise SystemExit("请取消 -O")


def verify():
    checksum = ROOT / "SHA256SUMS"
    expected = dict(line.split("  ", 1)[::-1] for line in checksum.read_text().splitlines())
    for p in ROOT.rglob("*"):
        if p.is_symlink():
            raise SystemExit(f"unexpected link: {p}")
        if p.is_file() and p != checksum:
            name = p.relative_to(ROOT).as_posix()
            if expected.pop(name, None) != hashlib.sha256(p.read_bytes()).hexdigest():
                raise SystemExit(f"source mismatch: {name}")
    if expected:
        raise SystemExit(f"missing source: {list(expected)}")
    return hashlib.sha256(checksum.read_bytes()).hexdigest()


def one(name, sub, out):
    # Each process has an isolated module search path (two different unit.py).
    args = [sys.executable, "-I", "-B", "-u", "-c",
            "import sys,runpy; sys.path.insert(0,sys.argv.pop(1)); "
            "runpy.run_path(sys.argv.pop(1),run_name='__main__')",
            str(sub.parent), str(sub)]
    if name == "fp8":
        args.append("--out")
    args.append(str(out / name))
    print(f"Starting {name}", flush=True)
    with (out / f"{name}.log").open("x") as log:
        proc = subprocess.run(args, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=1800)
    print((out / f"{name}.log").read_text(), f"rc={proc.returncode}", flush=True)
    proc.check_returncode()


def positive(log, prefix):
    s = log.read_text()
    assert not re.search(r"(?i)\b(?:error|fail|fatal|warning|timeout)\b", s), s[:1600]
    assert s.count("PASS") == 1 and prefix in s, s[:1600]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_output", type=Path)
    out = parser.parse_args().new_output
    digest = verify()
    if out.is_symlink() or out.exists() or out.resolve().is_relative_to(ROOT):
        raise SystemExit("need a new directory outside the source tree")
    out = out.resolve()
    out.mkdir()
    cache = out / "cache"
    cache.mkdir()
    for k in ("TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME", "HOME"):
        os.environ[k] = str(cache)
    for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[k] = "1"
    (out / "exp").mkdir()
    one("exp", ROOT / "exp/unit.py", out)
    positive(out / "exp/unit.log", "PASS lut=1056822 base2=1056822 curve10=1056822 ")
    with (out / "exp/unit.csv").open() as fp:
        values = list(csv.DictReader(fp))
    for row, mode in zip(values[:3], ("lut", "base2", "curve10"), strict=True):
        assert (row["mode"], row["points"], row["rises"]) == (mode, "1048577", "0")
        print(mode, "Q15 MAE", row["mae"], "worst", row["worst"], "d", row["arg"])
    one("fixed", ROOT / "fixed/unit.py", out)
    for t, n in ((5, 41218), (10, 43202), (14, 73922)):
        base = out / f"fixed/u{t}/unit"
        assert not (base / "compile.log").read_text().strip()
        positive(base / "sim.log", f"PASS DROP={t} vectors={n} quantizer={n*2} merged={n} quotient={n} ")
    one("fp8", ROOT / "fp8/verify/units.py", out)
    stats = json.loads((out / "fp8/summary.json").read_text())
    assert set(stats["results"]) == {"quant", "mul", "dot", "qk"}
    for mode, rejects in dict(quant=2, mul=1, dot=2, qk=2).items():
        raw = (out / f"fp8/{mode}.log").read_text()
        r = stats["results"][mode]
        assert r["mismatches"] == 0 and r["rejected"] == rejects
        assert raw.count("EXPECTED_FAILURE ") == raw.count("FATAL:") == raw.count("FAIL mismatch cycle=") == rejects
        assert raw.count("PASS ") == 1 and "WARNING" not in raw and "ERROR" not in raw
    assert digest == verify()
    result = dict(source_manifest_sha256=digest, tools=stats["tools"], status="PASS")
    print(json.dumps(result), flush=True)
    (out / "PASS.json").write_text(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    main()
