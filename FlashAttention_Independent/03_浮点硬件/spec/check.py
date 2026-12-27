"""软件码本与转换检查，可单独运行。只写新目录。"""
import argparse
from collections import Counter
import csv
from fractions import Fraction as F
import hashlib
import json
import math
from pathlib import Path
import struct

from oracle import E4, E5, FORMATS, NAN, INF, NONFINITE, UZ4, UZ5
from oracle import onnx_e4m3fn, mag, mx_decode, mx_encode, pow2, scale_decode


def tab(file, rows):
    with file.open("w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def exhaustive(out):
    rows = []
    for b in range(256):
        row = dict(hex=f"{b:02x}", bits=f"{b:08b}", E4M3FN=onnx_e4m3fn(b), UE8M0=scale_decode(b))
        assert row["E4M3FN"] == E4.decode(b)
        for fmt in FORMATS:
            x = fmt.decode(b)
            row[fmt.name] = x
            row[fmt.name+"_class"] = fmt.category(b)
            if x in NAN:
                assert fmt.decode(fmt.encode(x)[0]) in NAN
            else:
                assert fmt.encode(x, sat=False) == (b, False)
        rows.append(row)
    tab(out / "codes.csv", rows)
    assert scale_decode(0) == pow2(-127) and scale_decode(127) == 1
    assert scale_decode(254) == pow2(127) and scale_decode(255) in NAN
    assert E4.decode(0x38) == 1 and UZ4.decode(0x38) == F(1, 2)
    assert E5.decode(0x3c) == 1 and UZ5.decode(0x3c) == F(1, 2)
    assert all(f.decode(128) == "-0" for f in (E4, E5))
    assert all(f.decode(128) in NAN for f in (UZ4, UZ5))
    return {f.name: dict(Counter(f.category(b) for b in range(256))) for f in FORMATS}


def rounding(out):
    rows = []
    for fmt in FORMATS:
        def record(x, kind):
            s, ov = fmt.encode(x)
            n, ov2 = fmt.encode(x, sat=False)
            assert ov == ov2
            rows.append(dict(fmt=fmt.name, sample=kind, input=x, sat=f"{s:02x}",
                             nonsat=f"{n:02x}", overflow_after_round=int(ov)))
            return s, n, ov
        for x in (F(0), "-0", *NAN, *INF):
            s, n, ov = record(x, "special")
            assert not ov
            if x in INF and not fmt.uz:
                assert mag(fmt.decode(s)) == fmt.grid[-2]
                assert (fmt.decode(n) == x) if fmt == E5 else (fmt.decode(n) in NAN)
            if (x in INF and fmt.uz) or x in NAN:
                assert fmt.decode(s) in NAN and fmt.decode(n) in NAN
        # Every gap, including the hypothetical successor outside the finite range.
        for i, (lo, hi) in enumerate(zip(fmt.grid, fmt.grid[1:])):
            for frac, choice in [(F(1,4), i), (F(1,2), i+(i&1)), (F(3,4), i+1)]:
                kind = "upper_edge" if i == fmt.top else "sub_to_normal" if i+1 == 2**fmt.m else "gap"
                for sign in (-1, 1):
                    x = (lo+(hi-lo)*frac)*sign
                    s, n, ov = record(x, kind + "_" + str(frac))
                    assert ov == (choice > fmt.top)
                    signbit = 128 if sign < 0 and (choice != 0 or not fmt.uz) else 0
                    assert s == min(fmt.top, choice) + signbit
                    if ov:
                        assert (fmt.decode(n) in INF) if fmt == E5 else (fmt.decode(n) in NAN)
                    else:
                        assert n == s
    for x in (449, 463, 464):
        assert E4.encode(x, False) == (0x7e, False)
    assert E4.encode(465, False) == (0x7f, True)
    assert E5.encode(61439, False) == (0x7b, False)
    assert E5.encode(61440, False) == (0x7c, True)
    tab(out / "rounding.csv", rows)
    return len(rows)


def mx_examples(out):
    cases = []
    for f, edge, above, upto, expected_e in ((E4, 464, 465, 511, 8),
                                               (E5, 61439, 61440, 65535, 15)):
        for special in (*NAN, *INF):
            block = [special]+[1]*31
            s, p, ov = mx_encode(block, f)
            assert s == 255 and p == (0,)*32 and ov is None
            assert all(t in NAN for t in mx_decode(s, (1,)*32, f))
        assert mx_decode(127, (0x7c, 0xff) + (0,)*30, E5)[:2] == ("Inf", "-NaN")
        vectors = {
            "zeros": ["-0", 0], "edge": [edge, -edge], "above": [above, -above],
            "same_binade_high": [upto], "min_scale": [pow2(-190)], "max_scale": [pow2(170)],
            "outlier": [upto, pow2(-9), -pow2(-9)], "ordinary": [1, F(1, 16)],
            **{k: [k, 1] for k in (*NAN, *INF)},
        }
        for name, v in vectors.items():
            for protect in (False, True):
                block = v + [0]*(32 - len(v))
                s, p, ov = mx_encode(block, f, protect)
                decoded = mx_decode(s, p, f)
                if name in ("above", "same_binade_high", "outlier"):
                    assert s == 127 + int(protect)
                    assert ov == (0 if protect else (2 if name == "above" else 1))
                if name == "edge":
                    assert s == 127 and ov == 0
                if name == "zeros":
                    assert s == 127 and decoded[0] == "-0"
                if name in ("min_scale", "max_scale", "ordinary"):
                    assert s == {"min_scale":0, "max_scale":254, "ordinary":127-expected_e}[name]
                cases.append(dict(fmt=f.name, example=name, guard=int(protect),
                                  inputs_then_pad=" ".join(map(str, v)), scale=f"{s:02x}",
                                  private32=bytes(p).hex(), finite_overflow=ov,
                                  decoded_prefix=" ".join(map(str, decoded[:len(v)]))))
    tab(out / "mx.csv", cases)
    return len(cases)


def fp16():
    counts = Counter()
    for b in range(65536):
        sign, field = divmod(b, 32768)
        e, m = divmod(field, 1024)
        x, = struct.unpack(">e", b.to_bytes(2, "big"))
        kind = ("NaN" if m else "Inf") if e == 31 else "normal" if e else "sub" if m else "zero"
        counts[kind] += 1
        if kind == "NaN":
            assert math.isnan(x)
            continue
        assert math.copysign(1, x) == (-1)**sign
        if kind == "Inf":
            assert math.isinf(x)
        else:
            assert x == (-1)**sign * (F(m,1024) + int(e>0)) * pow2(max(e,1)-15)
    assert counts == dict(NaN=2046, Inf=2, normal=61440, sub=2046, zero=2)
    return dict(counts)


def run(out):
    if not __debug__:
        raise RuntimeError("请取消 -O")
    out.mkdir(parents=True, exist_ok=False)
    result = dict(classes=exhaustive(out), rounding=rounding(out), mx=mx_examples(out), binary16=fp16())
    (out / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    names = sorted(out.iterdir())
    (out / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in names))
    print(f"PASS software formats: 256 encodings each, {result['rounding']} rounding tests, "
          f"{result['mx']} MX blocks, 65536 binary16 encodings", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
