#!/usr/bin/env python3
"""Independent Icarus tile stream driver and readback reorder for N=4/8."""
from __future__ import annotations
import argparse, hashlib, json, subprocess, sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]

def _wsl(p):
    s = str(Path(p).resolve())
    return "/mnt/" + s[0].lower() + s[2:].replace("\\", "/")

sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8

RUNDIR = ROOT / "runs" / "icarus"
TB = ROOT / "tb" / "tb_tile_stream.v"
RTL_TILE = ROOT / "rtl" / "tile.v"
RTL_FP8 = ROOT / "rtl" / "fp8.v"
EXPECTED_MODEL_DATA_SHA = "4892065139f3d1701f797a1db18d4089741834502b7d2a1ec0ddc52d82e154c3"


def wsl(cmd: str):
    t0 = time.time()
    p = subprocess.run(["wsl.exe", "-e", "bash", "-lc", cmd],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"cmd": cmd, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
            "elapsed_s": round(time.time() - t0, 3)}


def signed42(v: int) -> int:
    return v - (1 << 42) if v >= (1 << 41) else v


def build_dataset(N: int):
    codes = np.load(ROOT / "results" / "codes.npy")
    mid = np.load(ROOT / "results" / "mid.npy")
    assert codes.shape == (200, 3, 16, 32) and mid.shape == (200, 16, 32)
    q_codes = codes[:, 0]
    k_codes = [codes[:, 1], mid]
    qnan, qv = FP8.decode_e4_array(q_codes)
    assert not qnan.any()
    qv = qv.astype(np.int64)
    nblk_side = 16 // N
    blocks_per_case = nblk_side * nblk_side
    nblocks = 2 * 200 * blocks_per_case
    nb = nblocks * 32
    nrows = nblocks * N
    in_words = np.empty(nb, dtype=object)
    exp_words = np.empty(nrows * N, dtype=np.int64)
    exp_err = np.zeros(nrows, dtype=np.int64)
    pair_codes = []
    bi = 0
    wi = 0
    for mode in range(2):
        knan, kv = FP8.decode_e4_array(k_codes[mode])
        assert not knan.any()
        kv = kv.astype(np.int64)
        for case in range(200):
            for qb in range(nblk_side):
                for kb in range(nblk_side):
                    for f in range(32):
                        qw = 0
                        kw = 0
                        for ch in range(N):
                            qw |= int(q_codes[case, qb*N + ch, f]) << (8 * ch)
                            kw |= int(k_codes[mode][case, kb*N + ch, f]) << (8 * ch)
                        in_words[wi] = (kw << (8 * N)) | qw
                        wi += 1
                    scores = qv[case, qb*N:(qb+1)*N, :] @ kv[case, kb*N:(kb+1)*N, :].T
                    # expected order: block row r, column c
                    exp_words[bi*N*N:(bi+1)*N*N] = scores.reshape(N * N)
                    bi += 1
    assert wi == nb and bi == nblocks
    return in_words, exp_words, exp_err, nblocks, nrows, nb, blocks_per_case, nblk_side


def run_tile(N: int):
    d = RUNDIR / f"tile{N}" / "dataset"
    d.mkdir(parents=True, exist_ok=True)
    in_words, exp_words, exp_err, nblocks, nrows, nb, bpc, nside = build_dataset(N)
    hexw = 4 * N
    (d / "input.txt").write_text("\n".join(f"{int(v):0{hexw}x}" for v in in_words) + "\n", encoding="ascii")
    (d / "expected_sum.txt").write_text("\n".join(f"{int(v) & ((1<<42)-1):011x}" for v in exp_words) + "\n", encoding="ascii")
    (d / "expected_err.txt").write_text("\n".join("0" for _ in range(nrows)) + "\n", encoding="ascii")
    wsl_dir = _wsl(d)
    c = wsl(f"cd {wsl_dir} && iverilog -g2012 -DTILEN={N} -DNBEATS={nb} -o sim_tile "
            f"{_wsl(ROOT / 'tb/tb_tile_stream.v')} {_wsl(ROOT / 'rtl/fp8.v')} {_wsl(ROOT / 'rtl/tile.v')}")
    (d / "compile.log").write_text(c["stdout"] + c["stderr"], encoding="utf-8")
    if c["rc"] != 0:
        raise RuntimeError(f"compile failed tile{N}: {c}")
    s = wsl(f"cd {wsl_dir} && vvp sim_tile +IN=input.txt +EXP=expected_sum.txt +ERR=expected_err.txt +OUT=raw_rows.txt")
    (d / "sim.log").write_text(s["stdout"] + s["stderr"], encoding="utf-8")
    lines = (d / "raw_rows.txt").read_text().splitlines()
    arr = np.zeros((2, 200, 16, 16), dtype=np.int64)
    filled = np.zeros_like(arr, dtype=np.uint8)
    parsed_count = 0
    mismatch = 0
    first_err = None
    for li, line in enumerate(lines):
        toks = line.split()
        if len(toks) != 3 + N:
            raise RuntimeError(f"bad raw row line {li}: {line}")
        b = int(toks[0]); rid = int(toks[1]); err = int(toks[2], 16)
        vals = [signed42(int(t, 16)) for t in toks[3:]]
        # verify readback block/row order and expected raw values
        exp_b = li // N
        exp_r = li % N
        if b != exp_b or rid != exp_r or err != 0:
            mismatch += 1
            if first_err is None:
                first_err = {"line": li, "b": b, "row_id": rid, "err": err, "exp_b": exp_b, "exp_r": exp_r}
        for cidx, val in enumerate(vals):
            if val != int(exp_words[b*N*N + rid*N + cidx]):
                mismatch += 1
                if first_err is None:
                    first_err = {"line": li, "coord": [b, rid, cidx], "expected": int(exp_words[b*N*N + rid*N + cidx]), "actual": val}
            mode = b // (200 * bpc)
            rem = b % (200 * bpc)
            case = rem // bpc
            blk = rem % bpc
            qb = blk // nside
            kb = blk % nside
            qrow = qb * N + rid
            krow = kb * N + cidx
            arr[mode, case, qrow, krow] = val
            filled[mode, case, qrow, krow] += 1
        parsed_count += N
    assert parsed_count == nrows * N
    if not np.all(filled == 1):
        raise RuntimeError(f"tile{N} reorder filling incomplete/duplicate: min={filled.min()} max={filled.max()}")
    if mismatch:
        raise RuntimeError(f"tile{N} raw readback mismatch count={mismatch} first={first_err}")
    model = np.load(ROOT / "results" / "model.npy")
    if not np.array_equal(arr, model):
        raise RuntimeError(f"tile{N} parsed output differs from model.npy")
    out = arr.astype("<i8")
    np.save(ROOT / "results" / f"tile{N}.npy", out)
    data_sha = hashlib.sha256(out.tobytes()).hexdigest()
    info = {
        "module": f"tile{N}", "N": N, "blocks": nblocks, "input_beats": nb,
        "expected_rows": nrows, "expected_scores": nrows * N,
        "raw_rows_parsed": len(lines), "raw_scores_parsed": parsed_count,
        "first_last_row_edges_from_log": {"first": 35, "last": nb + 2 + N},
        "total_edges_inclusive": nb + 2 + N + 1,
        "compile": c, "sim": s,
        "input_sha256": {f: FP8.sha_file(d / f) for f in ["input.txt", "expected_sum.txt", "expected_err.txt"]},
        "output_sha256": {"raw_rows.txt": FP8.sha_file(d / "raw_rows.txt")},
        "rtl_sha256": {"rtl/fp8.v": FP8.sha_file(RTL_FP8), "rtl/tile.v": FP8.sha_file(RTL_TILE)},
        "tb_sha256": FP8.sha_file(TB),
        "data_mismatch_vs_independent": mismatch,
        "results_data_sha256": data_sha,
        "matches_model_digest": data_sha == EXPECTED_MODEL_DATA_SHA,
        "pass_in_log": "PASS tile_stream" in s["stdout"],
    }
    (d / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if s["rc"] != 0 or not info["pass_in_log"] or not info["matches_model_digest"]:
        raise RuntimeError(f"tile{N} failed: {info}")
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=4)
    args = ap.parse_args()
    info = run_tile(args.n)
    print(json.dumps({k: info[k] for k in [
        "module", "blocks", "input_beats", "expected_rows", "expected_scores",
        "first_last_row_edges_from_log", "total_edges_inclusive", "data_mismatch_vs_independent",
        "results_data_sha256", "matches_model_digest", "pass_in_log", "sim"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
