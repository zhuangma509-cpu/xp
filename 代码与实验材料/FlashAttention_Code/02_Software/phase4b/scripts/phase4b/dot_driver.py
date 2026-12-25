#!/usr/bin/env python3
"""Independent Icarus dot8 stream driver: exhaustive, random, NaN, dataset."""
from __future__ import annotations
import argparse, json, subprocess, sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]

def _wsl(p):
    s = str(Path(p).resolve())
    return "/mnt/" + s[0].lower() + s[2:].replace("\\", "/")

sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8

RUNDIR = ROOT / "runs" / "icarus"
TB = ROOT / "tb" / "tb_dot_stream.v"
RTL = ROOT / "rtl" / "fp8.v"
EXPECTED_MODEL_DATA_SHA = "4892065139f3d1701f797a1db18d4089741834502b7d2a1ec0ddc52d82e154c3"


def wsl(cmd: str):
    t0 = time.time()
    p = subprocess.run(["wsl.exe", "-e", "bash", "-lc", cmd],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"cmd": cmd, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
            "elapsed_s": round(time.time() - t0, 3)}


def decode_batch(codes: np.ndarray):
    nan, val = FP8.decode_e4_array(codes)
    return nan, val.astype(np.int64)


def expected_dots(a_codes: np.ndarray, b_codes: np.ndarray):
    """a,b shape [ND,32] uint8 -> signed sums int64, invalid bool. Independent decode+sum."""
    anan, av = decode_batch(a_codes)
    bnan, bv = decode_batch(b_codes)
    inv = np.any(anan | bnan, axis=1)
    sums = np.sum(av * bv, axis=1, dtype=np.int64)
    sums = np.where(inv, 0, sums)
    return sums, inv


def run_stream(tag: str, mode: int, a_codes: np.ndarray, b_codes: np.ndarray,
               exp_signed: np.ndarray, exp_inv: np.ndarray, keep_input=True):
    nd = int(a_codes.shape[0])
    nb = nd * 32
    assert a_codes.shape == (nd, 32) and b_codes.shape == (nd, 32)
    d = RUNDIR / f"dot{mode}" / tag
    d.mkdir(parents=True, exist_ok=True)
    # Packed pair file: one 16-bit hex word {a,b} per beat.
    pack = (a_codes.astype(np.uint16) << 8) | b_codes.astype(np.uint16)
    (d / "pairs.txt").write_text("\n".join(f"{int(v):04x}" for v in pack.ravel()) + "\n", encoding="ascii")
    raw = exp_signed.astype(np.int64) & ((1 << 42) - 1)
    (d / "exp.txt").write_text("\n".join(f"{int(v):011x}" for v in raw) + "\n", encoding="ascii")
    (d / "inv.txt").write_text("\n".join("1" if v else "0" for v in exp_inv) + "\n", encoding="ascii")
    wsl_dir = _wsl(d)
    c = wsl(f"cd {wsl_dir} && iverilog -g2012 -DDOTMODE={mode} -DNBEATS={nb} -o sim_dot "
            f"{_wsl(ROOT / 'tb/tb_dot_stream.v')} {_wsl(ROOT / 'rtl/fp8.v')}")
    (d / "compile.log").write_text(c["stdout"] + c["stderr"], encoding="utf-8")
    if c["rc"] != 0:
        raise RuntimeError(f"compile failed {tag} mode{mode}: {c}")
    s = wsl(f"cd {wsl_dir} && vvp sim_dot +PAIRS=pairs.txt +EXP=exp.txt +INV=inv.txt "
            f"+OUT=out_hex.txt +ERROUT=err_bits.txt")
    (d / "sim.log").write_text(s["stdout"] + s["stderr"], encoding="utf-8")
    lines = (d / "out_hex.txt").read_text().split()
    errlines = (d / "err_bits.txt").read_text().split()
    actual = np.array([int(x, 16) for x in lines], dtype=np.int64)
    actual = np.where(actual >= (1 << 41), actual - (1 << 42), actual)
    actual_inv = np.array([int(x) for x in errlines], dtype=np.int64)
    exp_inv_i = exp_inv.astype(np.int64)
    data_mismatch = int(np.count_nonzero(actual != exp_signed.astype(np.int64)))
    inv_mismatch = int(np.count_nonzero(actual_inv != exp_inv_i))
    info = {
        "tag": tag, "mode": mode, "dots": nd, "beats": nb,
        "compile": c, "sim": s,
        "input_sha256": {f: FP8.sha_file(d / f) for f in ["pairs.txt", "exp.txt", "inv.txt"]},
        "output_sha256": {f: FP8.sha_file(d / f) for f in ["out_hex.txt", "err_bits.txt"]},
        "rtl_sha256": FP8.sha_file(RTL), "tb_sha256": FP8.sha_file(TB),
        "output_lines": int(len(lines)), "err_lines": int(len(errlines)),
        "data_mismatch": data_mismatch, "invalid_mismatch": inv_mismatch,
        "invalid_outputs_expected": int(np.count_nonzero(exp_inv)),
        "invalid_outputs_actual": int(actual_inv.sum()),
        "pass_in_log": ("PASS dot_stream" in s["stdout"]),
    }
    (d / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if s["rc"] != 0 or not info["pass_in_log"] or data_mismatch or inv_mismatch or len(lines) != nd:
        raise RuntimeError(f"dot stream failed {tag} mode{mode}: {info}")
    if not keep_input:
        pass
    return actual, actual_inv, info


def make_exhaustive():
    av = np.repeat(np.arange(256, dtype=np.uint8), 256)
    bv = np.tile(np.arange(256, dtype=np.uint8), 256)
    nd = av.size
    a = np.zeros((nd, 32), dtype=np.uint8)
    b = np.zeros((nd, 32), dtype=np.uint8)
    a[:, 0] = av
    b[:, 0] = bv
    return a, b


def make_random_finite(nd=12000, seed=0x4B2026):
    rng = np.random.default_rng(seed)
    pool = np.array([c for c in range(256) if c not in (0x7F, 0xFF)], dtype=np.uint8)
    a = pool[rng.integers(0, pool.size, size=(nd, 32), dtype=np.int64)]
    b = pool[rng.integers(0, pool.size, size=(nd, 32), dtype=np.int64)]
    return a, b


def make_nan_directed(seed=0x4B2027):
    rng = np.random.default_rng(seed)
    pool = np.array([c for c in range(256) if c not in (0x7F, 0xFF)], dtype=np.uint8)
    rows = []
    k = 0
    for pos in range(32):
        for variant in range(16):
            a = pool[rng.integers(0, pool.size, size=32)].copy()
            b = pool[rng.integers(0, pool.size, size=32)].copy()
            side = variant & 1
            sign = (variant >> 1) & 1
            other = (variant >> 2) & 1
            nan = 0xFF if sign else 0x7F
            if side == 0:
                a[pos] = nan
                if other:
                    b[(pos + 17) % 32] = 0x80 | nan
            else:
                b[pos] = nan
                if other:
                    a[(pos + 19) % 32] = 0x80 | nan
            rows.append((a, b))
            k += 1
    a = np.stack([r[0] for r in rows]).astype(np.uint8)
    b = np.stack([r[1] for r in rows]).astype(np.uint8)
    return a, b


def build_dataset_codes():
    codes = np.load(ROOT / "results" / "codes.npy")
    mid = np.load(ROOT / "results" / "mid.npy")
    assert codes.shape == (200, 3, 16, 32) and mid.shape == (200, 16, 32)
    q = codes[:, 0]  # [200,16,32] actual Icarus encoder output
    k = codes[:, 1]
    all_a = np.empty((2, 200, 16, 16, 32), dtype=np.uint8)
    all_b = np.empty((2, 200, 16, 16, 32), dtype=np.uint8)
    # direct
    all_a[0] = q[:, :, None, :]
    all_b[0] = k[:, None, :, :]
    # mid uses actual Q encoder output and offline midpoint K encoding
    all_a[1] = q[:, :, None, :]
    all_b[1] = mid[:, None, :, :]
    return all_a, all_b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["exhaustive", "random", "nan", "dataset", "all"], default="all")
    ap.add_argument("--modes", default="0,1,2")
    args = ap.parse_args()
    modes = [int(x) for x in args.modes.split(",")]
    results = {}
    if args.phase in ("exhaustive", "all"):
        a, b = make_exhaustive()
        es, ei = expected_dots(a, b)
        assert int(ei.sum()) == 1020
        for m in modes:
            act, ainv, info = run_stream("exhaustive", m, a, b, es, ei)
            results[f"exhaustive_m{m}"] = {k: info[k] for k in
                ["dots", "beats", "data_mismatch", "invalid_mismatch", "invalid_outputs_actual", "pass_in_log", "sim"]}
    if args.phase in ("random", "all"):
        a, b = make_random_finite()
        es, ei = expected_dots(a, b)
        assert int(ei.sum()) == 0
        for m in modes:
            act, ainv, info = run_stream("random_finite", m, a, b, es, ei)
            results[f"random_finite_m{m}"] = {k: info[k] for k in
                ["dots", "beats", "data_mismatch", "invalid_mismatch", "invalid_outputs_actual", "pass_in_log", "sim"]}
    if args.phase in ("nan", "all"):
        a, b = make_nan_directed()
        es, ei = expected_dots(a, b)
        assert bool(np.all(ei))
        for m in modes:
            act, ainv, info = run_stream("nan_cases", m, a, b, es, ei)
            results[f"nan_m{m}"] = {k: info[k] for k in
                ["dots", "beats", "data_mismatch", "invalid_mismatch", "invalid_outputs_actual", "pass_in_log", "sim"]}
    if args.phase in ("dataset", "all"):
        all_a, all_b = build_dataset_codes()
        nd = 2 * 200 * 16 * 16
        a_flat = all_a.reshape(nd, 32)
        b_flat = all_b.reshape(nd, 32)
        es, ei = expected_dots(a_flat, b_flat)
        assert int(ei.sum()) == 0
        model = np.load(ROOT / "results" / "model.npy")
        if model.shape != (2, 200, 16, 16):
            raise RuntimeError(f"model shape {model.shape}")
        if not np.array_equal(es.reshape(2, 200, 16, 16), model):
            raise RuntimeError("independent decode-sum disagrees with model.npy")
        for m in modes:
            act, ainv, info = run_stream("dataset", m, a_flat, b_flat, es, ei)
            if int(ainv.sum()) != 0:
                raise RuntimeError("unexpected invalid in dataset")
            arr = act.reshape(2, 200, 16, 16).astype("<i8")
            np.save(ROOT / "results" / f"dot{m}.npy", arr)
            data_sha = __import__("hashlib").sha256(arr.tobytes()).hexdigest()
            info["results_data_sha256"] = data_sha
            info["matches_model_digest"] = (data_sha == EXPECTED_MODEL_DATA_SHA)
            (RUNDIR / f"dot{m}" / "dataset" / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
            results[f"dataset_m{m}"] = {k: info[k] for k in
                ["dots", "beats", "data_mismatch", "invalid_mismatch", "pass_in_log", "sim", "results_data_sha256", "matches_model_digest"]}
            if not info["matches_model_digest"]:
                raise RuntimeError(f"dot{m}.npy data digest mismatch")
    out = ROOT / "reports" / f"dot_runs_{args.phase}.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
