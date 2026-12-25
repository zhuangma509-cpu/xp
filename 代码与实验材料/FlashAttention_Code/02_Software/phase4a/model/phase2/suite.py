#!/usr/bin/env python3
"""2A regression suite: explicit case matrix, checkpoint checks, full Exp sweeps."""
from __future__ import annotations

import csv
import hashlib
import json
import time
from pathlib import Path

import numpy as np

from .golden import (BASE2_THRESH, H, LUT_THRESH, ROOT, attention_golden,
                     attention_scalar, exp_array, exp_scalar, gen_roms, load_roms,
                     qkv_from_hex, rom_sha256)

SEED = 20261220
CHECKPOINT = Path(__file__).resolve().parent / "reference_checkpoints.json"
EXPECTED_OUT_SHA = {
    "lut": "559169f86fbb3b4f6ff977231b20145716bcd995025bf6007d0d3b4fb72fa9b0",
    "base2": "db5c60d068ab17aa8299c2e59da7cd29f0ab9d464c097bf65d38765d35cca3d3",
}
EXPECTED_FIRST8 = {
    "lut": [495, 402, 478, 438, 439, 648, 616, 470],
    "base2": [496, 402, 478, 439, 438, 649, 615, 469],
}


def official_qkv():
    return qkv_from_hex(ROOT / "official" / "code")


def structured_cases():
    """Task-book explicit cases outside the 305 audit-order random cases."""
    q0, k0, v0 = official_qkv()
    z = np.zeros((16, 32), dtype=np.int64)
    f = z + 65535
    out = {}
    out["sample"] = (q0, k0, v0)
    out["zero"] = (z, z, z)
    out["max"] = (f, f, f)
    # audit 'const': m2-m1=1, local D not multiple of H
    q = z.copy(); q[:, 0] = 256
    k = z.copy(); k[:, 0] = [256, 199, 131, 84, 18, 0, 0, 0, 512, 0, 0, 0, 0, 0, 0, 0]
    out["const"] = (q, k, f.copy())
    out["q_zero"] = (z, k0, v0)
    out["const_v"] = (q0.copy(), k0.copy(), f.copy())
    # single peak: key 7 dominates for every query
    qs = z.copy(); qs[:, 0] = 1024
    ks = z.copy(); ks[:, 0] = 0; ks[7, 0] = 2048
    vs = z.copy(); vs[:, :] = 300
    out["single_peak"] = (qs, ks, vs)
    # boundary ties: all K identical -> every score equal; P=32768, D=262144
    qt = z.copy(); qt[:, 0] = 513
    kt = z.copy(); kt[:, 0] = 777
    vt = np.tile((np.arange(32, dtype=np.int64) * 37 + 5) % 1024, (16, 1))
    out["all_equal_scores"] = (qt, kt, vt)
    # block-2 overtakes block-1 max; second block has some zero weights (large spread)
    qu = z.copy(); qu[:, 0] = 512
    ku = z.copy(); ku[:8, 0] = 1024; ku[8, 0] = 2048; ku[9:, 0] = 0
    vu = z.copy(); vu[:8] = 100; vu[8:] = 700
    out["block2_overtake"] = (qu, ku, vu)
    # block2 lower max than block1 (m_final == m0 bypass)
    qr = z.copy(); qr[:, 0] = 512
    kr = z.copy(); kr[:8, 0] = 2048; kr[8, 0] = 1024; kr[9:, 0] = 0
    out["block2_lower"] = (qr, kr, vu.copy())
    # second block all weights zero: S1 max-m1 >= threshold (large gap)
    qz = z.copy(); qz[:, 0] = 4096
    kz = z.copy(); kz[:8, 0] = 4096; kz[8:, 0] = 0
    out["second_zero"] = (qz, kz, f.copy())
    # reverse block order by swapping K/V halves on official input
    out["official_reverse_kv"] = (q0.copy(),
                                  np.vstack([k0[8:], k0[:8]]),
                                  np.vstack([v0[8:], v0[:8]]))
    return out


def audit_order_random_cases():
    """Exact audit.py cases() order, including discarded V draws in constant_max."""
    official = official_qkv()
    rng = np.random.default_rng(SEED)
    big = official[0] * 0 + 65535
    for name, high in [("near", (385, 385, 1024)),
                       ("full", (65536, 65536, 65536)),
                       ("constant_max", (385, 385, 65536))]:
        for _ in range(100):
            q, k, v = [rng.integers(0, h, (16, 32), dtype=np.int64) for h in high]
            yield name, (q, k, big.copy() if name == "constant_max" else v)


def _arr_sha(a) -> str:
    return hashlib.sha256(np.asarray(a, dtype=np.int64).astype("<i8").tobytes()).hexdigest()


def verify_roms_and_checkpoints(roms, log):
    cp = json.loads(CHECKPOINT.read_text())
    for key in ("lut", "base2"):
        sha = rom_sha256(roms[key])
        assert sha == cp[key]["rom_sha256"], (key, sha, cp[key]["rom_sha256"])
        log(f"ROM {key} sha256={sha} OK (256 entries, Decimal vs float equal)")
    # 256 entries individually re-derived by two independent generators
    regen = gen_roms()
    for key in ("lut", "base2"):
        assert np.array_equal(roms[key], regen[key]), (key, "ROM differs from two-path regeneration")
        assert int(roms[key][0]) == H
        log(f"ROM {key} all 256 entries match Decimal and IEEE-float regeneration")
    q, k, v = official_qkv()
    for mode in ("lut", "base2"):
        res = attention_golden(q, k, v, mode, roms)
        c = cp[mode]
        assert res["out_sha256"] == EXPECTED_OUT_SHA[mode] == c["out_sha256"], "official output SHA"
        assert res["first8"] == EXPECTED_FIRST8[mode] == c["first8"], "official first8"
        for got, exp in zip(res["rows"], c["rows"]):
            for key in ("row", "m0", "m_final", "alpha", "D1", "D2", "D", "p_hash", "o_hash"):
                assert got[key] == exp[key], (mode, got["row"], key, got[key], exp[key])
        log(f"official {mode}: output SHA {res['out_sha256']} all 16 rows match checkpoint; "
            f"sat={res['saturations']} peak_y={res['peak_y']}")
    return cp


def verify_exp_sweeps(roms, log):
    rl = {"lut": [int(x) for x in roms["lut"]], "base2": [int(x) for x in roms["base2"]]}
    # boundary values
    for mode, thresh, inclusive_zero in (("lut", LUT_THRESH, False), ("base2", BASE2_THRESH, True)):
        pts = {0, 1, 2, thresh - 1, thresh, thresh + 1, (1 << 37) - 1}
        # segment boundaries: direct i transitions at d ~ k*2^19/255; base2 j transitions
        for k in range(0, 256):
            if mode == "lut":
                pts.add(min((1 << 37) - 1, max(0, (k * LUT_THRESH) // 255)))
            else:
                pts.add(min((1 << 37) - 1, max(0, (k << 24) // 94548)))
        rng = np.random.default_rng(SEED + (0 if mode == "lut" else 1))
        extra = rng.integers(0, thresh + 2, 4096, dtype=np.int64)
        allpts = np.asarray(sorted(pts), dtype=np.int64)
        arr_pts = exp_array(allpts, mode, roms)
        for d, got in zip(allpts, arr_pts):
            want = exp_scalar(int(d), mode, rl)
            assert int(got) == want, (mode, int(d), int(got), want)
        arr_extra = exp_array(extra, mode, roms)
        for d, got in zip(extra, arr_extra):
            want = exp_scalar(int(d), mode, rl)
            assert int(got) == want, (mode, int(d), int(got), want)
        # full sweep
        n = thresh + 1
        d = np.arange(0, n, dtype=np.int64)
        y = exp_array(d, mode, roms)
        assert int(y[0]) == H
        if mode == "lut":
            assert int(y[LUT_THRESH]) == int(roms["lut"][255])
            assert int(exp_array(np.asarray([LUT_THRESH + 1, (1 << 37) - 1], dtype=np.int64), mode, roms)[0]) == 0
        else:
            # d = BASE2_THRESH-1 is last legal input; threshold itself returns 0
            assert int(y[BASE2_THRESH - 1]) >= 0
            d2 = np.asarray([BASE2_THRESH, BASE2_THRESH + 1, (1 << 37) - 1], dtype=np.int64)
            assert np.all(exp_array(d2, mode, roms) == 0)
        sha = hashlib.sha256(y.astype(">u2").tobytes()).hexdigest()
        log(f"exp sweep {mode}: 0..{thresh} entries={n} min={int(y.min())} max={int(y.max())} "
            f"sum={int(y.sum())} sha256_be16={sha}; boundary+4096 random scalar agree")
    # explicit 256 ROM entries check (two paths already checked in gen_rom)
    for key in ("lut", "base2"):
        assert len(roms[key]) == 256 and roms[key][0] == H


def run_suite(out_dir: Path | None = None, log=print) -> dict:
    out = Path(out_dir) if out_dir else ROOT / "runs" / "phase2_golden_adhoc"
    out.mkdir(parents=True, exist_ok=True)
    roms = load_roms()
    verify_roms_and_checkpoints(roms, log)
    verify_exp_sweeps(roms, log)
    rl = {"lut": [int(x) for x in roms["lut"]], "base2": [int(x) for x in roms["base2"]]}
    # structured cases, two modes; scalar cross-check on sample, zero, max, const, all_equal_scores
    rows = []
    worst = None
    sat_examples = []
    for mode in ("lut", "base2"):
        for name, (q, k, v) in structured_cases().items():
            r = attention_golden(q, k, v, mode, roms)
            if name in ("sample", "zero", "max", "const", "all_equal_scores"):
                s = attention_scalar(q, k, v, mode, rl)
                assert np.array_equal(s, r["output"]), (mode, name, "scalar mismatch")
            row = {
                "mode": mode, "case": name, "group": "structured",
                "out_sha256": r["out_sha256"], "first8": " ".join(map(str, r["first8"])),
                "saturations": r["saturations"], "peak_y": r["peak_y"],
                "r0_lt_2D": True, "r_lt_D": True, "y_eq_direct": True,
            }
            rows.append(row)
            if r["saturations"]:
                sat_examples.append({"mode": mode, "case": name, "saturations": r["saturations"]})
            if name == "all_equal_scores":
                assert np.all(r["P0"] == H) and np.all(r["P1"] == H)
                assert np.all(r["D1"] == 262144) and np.all(r["D2"] == 262144)
                assert np.all(r["D"] == 1048576)
                log(f"all_equal_scores {mode}: P=32768 D1=D2=262144 D=1048576")
            if name in ("sample",):
                # save full intermediate JSON/mem for evidence
                np.savez(out / f"golden_official_{mode}.npz",
                         **{kk: vv for kk, vv in r.items() if isinstance(vv, np.ndarray)})
                (out / f"golden_official_{mode}_rows.json").write_text(
                    json.dumps({kk: r[kk] for kk in ("mode", "out_sha256", "first8", "rows",
                                                     "saturations", "peak_y")}, indent=2))
                (out / f"golden_official_{mode}_out.mem").write_text(
                    "".join(f"{int(x):04x}\n" for x in r["output"].reshape(-1)))
    # audit-order 305 random cases per mode
    counts = {}
    gen = list(audit_order_random_cases())
    assert len(gen) == 300
    for mode in ("lut", "base2"):
        mode_counts = {}
        for idx, (name, (q, k, v)) in enumerate(gen):
            r = attention_golden(q, k, v, mode, roms, full=False)
            c = mode_counts.setdefault(name, {"n": 0, "sat": 0, "peak": 0})
            c["n"] += 1
            c["sat"] += r["saturations"]
            c["peak"] = max(c["peak"], r["peak_y"])
            if r["saturations"]:
                sat_examples.append({"mode": mode, "case": f"{name}_{idx}", "saturations": r["saturations"]})
            rows.append({
                "mode": mode, "case": f"{name}_{idx}", "group": name,
                "out_sha256": r["out_sha256"], "first8": " ".join(map(str, r["first8"])),
                "saturations": r["saturations"], "peak_y": r["peak_y"],
                "r0_lt_2D": True, "r_lt_D": True, "y_eq_direct": True,
            })
        counts[mode] = mode_counts
        log(f"random {mode}: 300 cases, groups={json.dumps(mode_counts)}")
    with (out / "golden_cases.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    summary = {
        "seed": SEED,
        "rows": len(rows),
        "structured_per_mode": len(structured_cases()),
        "random_per_mode": 300,
        "counts": counts,
        "saturation_cases": sat_examples,
        "notes": [
            "random cases follow audit.py exact default_rng order including discarded V draw in constant_max",
            "golden asserts r0 in [0,2D), r in [0,D), correction y == direct integer division for every word",
            "no saturation triggered by any tested legal case" if not sat_examples else "saturation triggered",
        ],
    }
    (out / "golden_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    log(f"golden suite complete: {len(rows)} case/mode rows -> {out}")
    return summary


if __name__ == "__main__":
    run_suite()
