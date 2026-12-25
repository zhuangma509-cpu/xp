#!/usr/bin/env python3
"""Generate Icarus/XSim test inputs for the Phase 4C K preprocessor and tile4 joint flow.

All derived files live under runs/icarus/datasets by default.  Expected mid codes
come from the independent Phase 4C model (model/model4c.py); the joint tile4
expected sums come from the preserved Phase 4B model.npy[1] and are checked
against the independent tile4_expected() before writing.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import model4c as M4C  # noqa: E402


def sha_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_raw200():
    qkv = np.load(ROOT / "inputs" / "raw" / "qkv.npy")
    fresh = np.load(ROOT / "inputs" / "raw" / "fresh.npy")
    raw = np.concatenate([qkv, fresh], axis=0).astype(np.int64)
    assert raw.shape == (200, 3, 16, 32), raw.shape
    return raw


def load_case_names():
    names = []
    for fn in ("cases.csv", "fresh.csv"):
        with open(ROOT / "inputs" / "raw" / fn, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                names.append(row.get("name") or row.get("case") or row.get("id") or str(len(names)))
    assert len(names) == 200
    return names


def pack_in_words(k_raw: np.ndarray) -> list[int]:
    """k_raw [...,16,32] raw uint16 -> 128 64-bit beats per frame (row-major, 4 cols/beat)."""
    k = np.asarray(k_raw, dtype=np.int64)
    assert k.shape[-2:] == (16, 32)
    frames = k.reshape(-1, 16, 32)
    out = []
    for frame in frames:
        for row in range(16):
            for g in range(8):
                w = 0
                for lane in range(4):
                    w |= int(frame[row, 4 * g + lane]) << (16 * lane)
                out.append(w)
    return out


def pack_code_words(codes: np.ndarray) -> list[int]:
    """codes [...,16,32] uint8 -> 128 32-bit beats per frame (lane l column 4g+l)."""
    c = np.asarray(codes, dtype=np.uint8)
    assert c.shape[-2:] == (16, 32)
    frames = c.reshape(-1, 16, 32)
    out = []
    for frame in frames:
        for row in range(16):
            for g in range(8):
                w = 0
                for lane in range(4):
                    w |= int(frame[row, 4 * g + lane]) << (8 * lane)
                out.append(w)
    return out


def q_words_for_frames(q_codes: np.ndarray, frames: list[int]) -> list[int]:
    """Q words in tile4 order: per frame, blocks (qb,kb) row-major, 32 features."""
    out = []
    for fi in frames:
        q = q_codes[fi]
        for qb in range(4):
            for kb in range(4):
                for f in range(32):
                    w = 0
                    for ch in range(4):
                        w |= int(q[qb * 4 + ch, f]) << (8 * ch)
                    out.append(w)
    return out


def tile_sum_words(scores_full: np.ndarray, frames: list[int]) -> list[int]:
    """scores_full [200,16,16] -> 16 blocks/frame x 4 rows x 4 cols packed to 42-bit."""
    out = []
    mask = (1 << 42) - 1
    for fi in frames:
        s = scores_full[fi]
        for qb in range(4):
            for kb in range(4):
                for r in range(4):
                    for c in range(4):
                        v = int(s[qb * 4 + r, kb * 4 + c])
                        out.append(v & mask)
    return out


def write_hex(path: Path, vals: list[int], width: int):
    path.write_text("".join(f"{int(v):0{width}x}\n" for v in vals), encoding="ascii")


def write_stream_case(outdir: Path, raw_frames: list[int], raw200: np.ndarray, names: list[str],
                      mid_all: np.ndarray, tag: str):
    outdir.mkdir(parents=True, exist_ok=True)
    k = raw200[raw_frames, 1]
    in_words = pack_in_words(k)
    codes = M4C.encode_mid_codes(k)
    exp = pack_code_words(codes)
    write_hex(outdir / "input.txt", in_words, 16)
    write_hex(outdir / "expected_mid.txt", exp, 8)
    meta = {
        "tag": tag,
        "raw_indices": raw_frames,
        "names": [names[i] for i in raw_frames],
        "frames": len(raw_frames),
        "beats_per_frame": 128,
        "input_words": len(in_words),
        "expected_mid_words": len(exp),
        "independent_mid_matches_4b": bool(np.array_equal(codes, mid_all[raw_frames])),
        "hashes": {
            "input.txt": sha_file(outdir / "input.txt"),
            "expected_mid.txt": sha_file(outdir / "expected_mid.txt"),
        },
    }
    (outdir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def make_control_frames():
    """Eight deterministic directed K frames [8,16,32] int64 raw UQ8.8 codes."""
    frames = np.zeros((8, 16, 32), dtype=np.int64)

    # 0 constant columns: R = 2K-max-min = 0 for every element (canonical +0).
    consts = [0, 1, 2, 3, 7, 8, 15, 16, 31, 32, 63, 64, 127, 128, 255, 256,
              511, 512, 1023, 1024, 4095, 4096, 32767, 32768, 65533, 65534,
              65535, 12345, 23456, 34567, 45678, 56789]
    frames[0, :, :] = np.asarray(consts, dtype=np.int64)[None, :]

    # 1 odd extrema sum per column: max even, min odd -> center half-integer,
    # residuals odd (must not lose the half LSB by dividing before encoding).
    for c in range(32):
        mx = 200 + 4 * c            # even, 200..324
        mn = 3 if (c % 2 == 0) else 7  # odd
        if mn >= mx:
            mn = 1
        vals = [mn, mx, (mx + mn) // 2, (mx + mn) // 2 + 1,
                mn + 1, mx - 1, (mx + mn) // 2 - 1, (mx + mn) // 2 + 2]
        for r in range(16):
            if r == 0:
                frames[1, r, c] = (mx + mn) // 2
            elif r == 5:
                frames[1, r, c] = mx
            elif r == 11:
                frames[1, r, c] = mn
            else:
                frames[1, r, c] = vals[(r + c) % len(vals)]
        assert frames[1, 5, c] == mx and frames[1, 11, c] == mn
        assert (mx + mn) % 2 == 1

    # 2 last-row refresh: row 0..14 never contains the extreme; row 15 sets it.
    for c in range(32):
        base = 100 + 13 * c
        if base > 40000:
            base = 40000
        if c % 2 == 0:
            frames[2, :15, c] = base + (np.arange(15) * 7) % 100
            frames[2, 15, c] = 65535
        else:
            frames[2, 15:, c] = 0
            frames[2, 0:15, c] = 30000 + ((np.arange(15) * 11 + c) % 50)
            # keep row 15 as the unique new minimum 0, row0..14 all large
    # sanity: row 15 participates in extrema
    for c in range(0, 32, 2):
        assert frames[2, 15, c] > frames[2, :15, c].max()
    for c in range(1, 32, 2):
        assert frames[2, 15, c] < frames[2, 0:15, c].min()

    # 3 cross-block extrema: extremes live in rows 3,5,10,12 (different 4-row blocks),
    # not in the first row and not per 8-row sub-block.
    for c in range(32):
        if c % 2 == 0:
            mx, mn = 65535 - (c % 7), 10 + (c % 5)
            rows_mx, rows_mn = 3, 12
        else:
            mx, mn = 60000 - (c % 9), 5 + (c % 11)
            rows_mx, rows_mn = 5, 10
        for r in range(16):
            if r == rows_mx:
                v = mx
            elif r == rows_mn:
                v = mn
            elif r == 0:
                v = (mx + mn) // 2
            else:
                v = mn + ((r * 37 + c * 53) % max(1, mx - mn))
            frames[3, r, c] = v
        frames[3, rows_mx, c] = mx
        frames[3, rows_mn, c] = mn

    # 4 positive/negative residuals, max magnitude R = +-65535 and RNE ties.
    for c in range(32):
        if c < 4:
            mn, mx = 0, 65535
            special = [0, 65535, 32767, 32768, 1, 65534, 2, 65533]
        elif c < 8:
            mn, mx = 0, 31
            # K chosen so R = 2K-31 hits +-17,+-19,+-21,+-23,+-1,+-31
            special = [0, 31, 24, 7, 25, 6, 26, 5, 27, 4, 16, 15, 1, 30, 9, 22]
        elif c < 12:
            mn, mx = 1, 65534
            special = [1, 65534, 32767, 32768, 2, 65533, 40000, 25535]
        elif c < 16:
            mn, mx = 100, 101
            special = [100, 101, 100, 101, 100, 101, 100, 101]
        elif c < 20:
            mn, mx = 1, 2
            special = [1, 2, 1, 2, 1, 2, 1, 2]
        elif c < 24:
            mn, mx = 0, 40
            # grid spacing 4 around 32..60; ties R=34,38,42,46
            special = [0, 40, 37, 39, 35, 3, 5, 1, 20, 17, 23, 9, 31, 11, 21, 19]
        else:
            mn, mx = 1000, 1000 + 2 * (c - 24) + 1  # odd sum, small range
            special = [(mx + mn) // 2, (mx + mn) // 2 + 1, mn, mx]
        for r in range(16):
            if r == 0:
                v = mn
            elif r == 15:
                v = mx
            else:
                v = special[(r + c) % len(special)]
            v = min(max(int(v), mn), mx)
            frames[4, r, c] = v
        frames[4, 0, c] = mn
        frames[4, 15, c] = mx
        # Ensure both signs of residual exist where range permits.
        assert frames[4, 0, c] == mn and frames[4, 15, c] == mx

    # 5 bubbles data: deterministic mixed frame.
    rgrid, cgrid = np.meshgrid(np.arange(16), np.arange(32), indexing="ij")
    frames[5] = (137 * rgrid * 211 + 911 * cgrid + 37 * rgrid * cgrid + 12345) % 65536
    frames[5, 15, 0] = 65535
    frames[5, 0, 1] = 0

    # 6/7 consecutive frames: two distinct mixed frames with extremes.
    frames[6] = (1000 + 3000 * rgrid + 777 * cgrid + 19 * rgrid * cgrid) % 65536
    frames[6, 7, 3] = 65535
    frames[6, 13, 29] = 0
    frames[7] = (65535 - ((4096 * rgrid + 201 * cgrid + 53 * rgrid * cgrid) % 65536))
    frames[7, 2, 4] = 65535
    frames[7, 14, 18] = 0

    assert frames.shape == (8, 16, 32)
    names = ["constant_col", "odd_extreme_sum", "last_row_refresh",
             "cross_block_extreme", "pos_neg_residual", "bubbles_data",
             "consecutive_a", "consecutive_b"]
    return frames, names


def control_meta(frames: np.ndarray) -> dict:
    meta = {"frames": [], "tests": [
        "constant columns all R=0 -> positive zero code 0x00",
        "odd max+min sums per column half-integer center, odd residuals",
        "last row refreshes max/min only at row 15",
        "cross-block extrema (rows 3/5/10/12, not row0, not per-8-row)",
        "positive/negative residuals including +-65535 and RNE ties",
        "input valid bubbles before/inside frame; output stays 128 consecutive",
        "synchronous reset during input after 37 accepted beats",
        "synchronous reset during readback after 20 beats",
        "reset during idle then clean restart",
        "consecutive frames 6->7 driven early while first frame busy",
    ]}
    for i in range(8):
        k = frames[i]
        mx = k.max(axis=0)
        mn = k.min(axis=0)
        R = 2 * k - mx[None, :] - mn[None, :]
        codes = M4C.encode_mid_codes(k)
        rec = {
            "frame": i,
            "shape": list(k.shape),
            "min_per_col_first8": [int(v) for v in mn[:8]],
            "max_per_col_first8": [int(v) for v in mx[:8]],
            "R_min": int(R.min()),
            "R_max": int(R.max()),
            "all_zero_codes": bool(np.all(codes == 0)),
            "pos_zero_count": int((codes == 0).sum()),
            "neg_max_codes": int((codes == 0xF0).sum()),
            "code_hashes": sha_file_from_array(codes),
        }
        meta["frames"].append(rec)
    return meta


def sha_file_from_array(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "runs" / "icarus" / "datasets"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    raw = load_raw200()
    names = load_case_names()
    codes = np.load(ROOT / "inputs" / "baseline4b" / "results" / "codes.npy")
    mid = np.load(ROOT / "inputs" / "baseline4b" / "results" / "mid.npy")
    model = np.load(ROOT / "inputs" / "baseline4b" / "results" / "model.npy")
    assert codes.shape == (200, 3, 16, 32) and mid.shape == (200, 16, 32)

    # Independent expected values crosschecked before generating vectors.
    indep_mid = M4C.encode_mid_codes(raw[:, 1])
    assert np.array_equal(indep_mid, mid), "independent mid != 4B mid"
    q_codes = codes[:, 0]
    indep_model_k = np.stack([
        M4C.score_matrix(q_codes, codes[:, 1]),
        M4C.score_matrix(q_codes, mid),
    ], axis=0)
    assert np.array_equal(indep_model_k, model), "independent score matrix != 4B model.npy"

    all_dir = out / "all200"
    all_dir.mkdir(parents=True, exist_ok=True)
    write_hex(all_dir / "mid_in.txt", pack_in_words(raw[:, 1]), 16)
    write_hex(all_dir / "mid_exp.txt", pack_code_words(indep_mid), 8)
    direct_k = M4C.encode_direct_codes(raw[:, 1])
    assert np.array_equal(direct_k, codes[:, 1]), "independent direct K != 4B codes[:,1]"
    write_hex(all_dir / "direct_exp.txt", pack_code_words(direct_k), 8)
    write_hex(all_dir / "q_words.txt", q_words_for_frames(q_codes, list(range(200))), 8)
    # Write baseline model.npy[1] scores in tile4 block order as 42-bit two's complement.
    write_hex(all_dir / "tile_sum_exp.txt", tile_sum_words(model[1], list(range(200))), 11)
    # Also independently computed tile scores must equal baseline model.npy[1].
    assert np.array_equal(M4C.tile4_expected(q_codes, mid), model[1])
    all_meta = {
        "tag": "all200_mid_to_tile4",
        "frames": 200,
        "raw_input": "inputs/raw/qkv.npy + inputs/raw/fresh.npy [200,3,16,32]",
        "k_source": "frame indices 0..199, channel 1",
        "q_source": "inputs/baseline4b/results/codes.npy[:,0]",
        "mid_expected_source": "independent model/model4c.py encode_mid_codes (checked equal to 4B mid.npy)",
        "tile_expected_source": "inputs/baseline4b/results/model.npy[1] (checked equal to independent tile4_expected)",
        "counts": {"mid_input_words": 200 * 128, "mid_output_words": 200 * 128,
                   "mid_codes": 200 * 512, "q_words": 200 * 512,
                   "tile_blocks": 200 * 16, "tile_rows": 200 * 64,
                   "tile_scores": 200 * 256},
        "direct_expected_source": "independent model4c encode_direct_codes(raw K) (checked equal to 4B codes.npy[:,1])",
        "hashes": {fn: sha_file(all_dir / fn) for fn in
                   ["mid_in.txt", "mid_exp.txt", "direct_exp.txt", "q_words.txt", "tile_sum_exp.txt"]},
    }
    (all_dir / "meta.json").write_text(json.dumps(all_meta, indent=2) + "\n", encoding="utf-8")

    case_metas = {}
    for tag, idx in [("sample", 0), ("edge_k_lsb", 146),
                     ("fresh_near_00", 176), ("fresh_wide_02", 170)]:
        cdir = out / "cases" / tag
        case_metas[tag] = write_stream_case(cdir, [idx], raw, names, mid, tag)
    # A contiguous two-frame case for consecutive-frame checks from normal data too.
    conc_meta = write_stream_case(out / "cases" / "consecutive_0_1", [0, 1], raw, names, mid, "consecutive_0_1")

    ctrl_dir = out / "ctrl"
    ctrl_dir.mkdir(parents=True, exist_ok=True)
    cframes, cnames = make_control_frames()
    cexp = M4C.encode_mid_codes(cframes)
    write_hex(ctrl_dir / "ctrl_in.txt", pack_in_words(cframes), 16)
    write_hex(ctrl_dir / "ctrl_exp.txt", pack_code_words(cexp), 8)
    write_hex(ctrl_dir / "consecutive_in.txt", pack_in_words(cframes[6:8]), 16)
    write_hex(ctrl_dir / "consecutive_exp.txt", pack_code_words(cexp[6:8]), 8)
    cm = {
        "tag": "directed_controls",
        "names": cnames,
        "meta": control_meta(cframes),
        "hashes": {
            "ctrl_in.txt": sha_file(ctrl_dir / "ctrl_in.txt"),
            "ctrl_exp.txt": sha_file(ctrl_dir / "ctrl_exp.txt"),
            "consecutive_in.txt": sha_file(ctrl_dir / "consecutive_in.txt"),
            "consecutive_exp.txt": sha_file(ctrl_dir / "consecutive_exp.txt"),
        },
    }
    (ctrl_dir / "ctrl_meta.json").write_text(json.dumps(cm, indent=2) + "\n", encoding="utf-8")
    np.save(ctrl_dir / "ctrl_raw.npy", cframes.astype("<i8"))
    np.save(ctrl_dir / "ctrl_expected_codes.npy", cexp)
    summary = {
        "out": str(out),
        "all200": all_meta,
        "cases": case_metas,
        "consecutive_0_1": conc_meta,
        "ctrl": {"names": cnames, "hashes": cm["hashes"]},
    }
    (out / "datasets_meta.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "frames_all200": 200,
                      "cases": list(case_metas), "ctrl_frames": len(cnames)}, indent=2))


if __name__ == "__main__":
    main()
