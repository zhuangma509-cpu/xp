#!/usr/bin/env python3
"""Phase-2 chain case generation, RTL-export verification and bridge comparison.

Verification compares every intermediate block exported by the chain testbench
against the independent integer golden model, in a deterministic order so the
first mismatch is localized to a specific block/tag/word.  The separate
SOFTWARE_BRIDGE (software_bridge.py) computes final outputs only from the RTL
exports; its 512 words are then compared against golden.
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import OrderedDict
from pathlib import Path

import numpy as np

from .golden import ROOT, attention_golden, load_roms, qkv_from_hex
from .software_bridge import compare_bridge_to_golden, compute_bridge, write_bridge_result
from .suite import SEED, audit_order_random_cases, structured_cases

CHAIN_RTL_SOURCES = [
    "rtl/phase2/pe.v",
    "rtl/phase2/delay_pipe.v",
    "rtl/phase2/systolic_array.v",
    "rtl/phase2/exp_rom_lut.v",
    "rtl/phase2/exp_rom_base2.v",
    "rtl/phase2/exp_lane_lut.v",
    "rtl/phase2/exp_lane_base2.v",
    "rtl/phase2/exp8_row.v",
    "rtl/phase2/softmax_frontend.v",
    "rtl/phase2/phase2_loader.v",
    "rtl/phase2/p_cache.v",
    "official/code/rtl/simple_sram_8port.v",
]
CHAIN_TB_SOURCE = "verification/phase2/tb_phase2_chain.sv"


def chain_case_suite() -> OrderedDict:
    """Named structured cases used by chain runs (includes task-book matrix)."""
    base = structured_cases()
    out = OrderedDict()
    for name in ("sample", "zero", "max", "q_zero", "const_v", "single_peak",
                 "all_equal_scores", "block2_overtake", "official_reverse_kv",
                 "const", "block2_lower", "second_zero"):
        out[name] = base[name]
    return out


def write_qkv_mem(case_dir: Path, q, k, v) -> dict:
    """Write 16x32 raw 16-bit matrices in token-row-major order as q/k/v.mem."""
    case_dir = Path(case_dir)
    case_dir.mkdir(parents=True, exist_ok=True)
    info = {}
    for name, arr in (("q", q), ("k", k), ("v", v)):
        a = np.asarray(arr, dtype=np.int64).reshape(-1)
        if a.size != 512 or int(a.min()) < 0 or int(a.max()) > 65535:
            raise ValueError(f"{name} must be 512 words in [0,65535]")
        text = "".join(f"{int(x):04x}\n" for x in a)
        path = case_dir / f"{name}.mem"
        path.write_text(text, encoding="utf-8")
        info[f"{name}_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        info[f"{name}_first8"] = [int(x) for x in a[:8]]
    return info


def write_chain_cfg(case_dir: Path, row_bp=0, pause=0, sm_bp=0,
                    ext_stall_mode=0, stall_duration=0, max_cycles=300000):
    p = Path(case_dir) / "chain_cfg.txt"
    p.write_text(f"{int(row_bp)} {int(pause)} {int(sm_bp)} {int(ext_stall_mode)} "
                 f"{int(stall_duration)} {int(max_cycles)} 0 0\n", encoding="utf-8")
    return p


def random_chain_cases(n: int = 10, seed: int = SEED, group: str = "near"):
    """Fixed order default_rng near-format cases for RTL chain runs."""
    if group == "near":
        highs = (385, 385, 1024)
    elif group == "full":
        highs = (65536, 65536, 65536)
    else:
        highs = (385, 385, 65536)
    rng = np.random.default_rng(seed)
    for idx in range(n):
        q, k, v = [rng.integers(0, h, (16, 32), dtype=np.int64) for h in highs]
        if group == "constant_max":
            v = np.full((16, 32), 65535, dtype=np.int64)
        yield f"random_{group}_{idx:02d}", (q, k, v)


def golden_for_case(case, mode: str, roms=None, full=True):
    if roms is None:
        roms = load_roms()
    q, k, v = case
    return attention_golden(q, k, v, mode, roms, full=full)


def _read_csv(path: Path, required: set[str]):
    errors: list[str] = []
    records = []
    if not path.exists():
        return records, [f"missing file {path.name}"]
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
            return records, [f"malformed header in {path.name}"]
        for lineno, rec in enumerate(reader, start=2):
            try:
                records.append(rec)
            except Exception as exc:  # pragma: no cover
                errors.append(f"bad record at {path.name}:{lineno}: {exc}")
    return records, errors


def _file_sha(path: Path):
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_chain_outputs(rtl_dir: Path, golden: dict, write_bridge: bool = False) -> dict:
    """Compare RTL exports against golden; localize the first error deterministically."""
    rtl_dir = Path(rtl_dir)
    first_error = None
    errors = []
    mismatches = 0

    def record(kind, message, **extra):
        nonlocal first_error, mismatches
        mismatches += 1
        err = {"kind": kind, "message": message}
        err.update(extra)
        errors.append(err)
        if first_error is None:
            first_error = err

    # ---------------- parse inputs
    score_req = {"qb", "kb", "row", "col", "score_hex"}
    rows_req = ({"qb", "kv", "row", "m0", "mfinal", "alpha", "bypass", "d_block"} |
                {f"s{i}" for i in range(8)} | {f"p{i}" for i in range(8)})
    pv_req = {"qb", "kb", "f", "row", "col", "u_hex"}

    score_recs, score_parse_err = _read_csv(rtl_dir / "rtl_scores.csv", score_req)
    row_recs, row_parse_err = _read_csv(rtl_dir / "rtl_rows.csv", rows_req)
    pv_recs, pv_parse_err = _read_csv(rtl_dir / "rtl_pv.csv", pv_req)
    for e in score_parse_err + row_parse_err + pv_parse_err:
        record("PARSE", e)

    actual_scores = {}
    for rec in score_recs:
        try:
            key = (int(rec["qb"]), int(rec["kb"]), int(rec["row"]), int(rec["col"]))
            val = int(rec["score_hex"], 16)
        except Exception as exc:
            record("PARSE", f"bad score record: {exc}")
            continue
        if key in actual_scores:
            record("DUPLICATE", f"duplicate score key {key}")
        actual_scores[key] = val

    actual_rows = {}
    for rec in row_recs:
        try:
            key = (int(rec["qb"]), int(rec["kv"]), int(rec["row"]))
            fields = {
                "m0": int(rec["m0"], 16),
                "mfinal": int(rec["mfinal"], 16),
                "alpha": int(rec["alpha"], 16),
                "bypass": int(rec["bypass"]),
                "d_block": int(rec["d_block"], 16),
                "s": [int(rec[f"s{i}"], 16) for i in range(8)],
                "p": [int(rec[f"p{i}"], 16) for i in range(8)],
            }
        except Exception as exc:
            record("PARSE", f"bad row record: {exc}")
            continue
        if key in actual_rows:
            record("DUPLICATE", f"duplicate row key {key}")
        actual_rows[key] = fields

    actual_pv = {}
    for rec in pv_recs:
        try:
            key = (int(rec["qb"]), int(rec["kb"]), int(rec["f"]),
                   int(rec["row"]), int(rec["col"]))
            val = int(rec["u_hex"], 16)
        except Exception as exc:
            record("PARSE", f"bad pv record: {exc}")
            continue
        if key in actual_pv:
            record("DUPLICATE", f"duplicate pv key {key}")
        actual_pv[key] = val

    # ---------------- coverage (missing/extra) in deterministic order
    exp_score_keys = [(qb, kb, r, c) for qb in range(2) for kb in range(2)
                      for r in range(8) for c in range(8)]
    exp_row_keys = [(qb, kv, r) for qb in range(2) for kv in range(2) for r in range(8)]
    exp_pv_keys = [(qb, kb, f, r, c) for qb in range(2) for kb in range(2)
                   for f in range(4) for r in range(8) for c in range(8)]
    for key in exp_score_keys:
        if key not in actual_scores:
            record("MISSING_SCORE", f"missing score tag {key}")
    for key in sorted(set(actual_scores) - set(exp_score_keys)):
        record("EXTRA_SCORE", f"unexpected score tag {key}", got=actual_scores[key])
    for key in exp_row_keys:
        if key not in actual_rows:
            record("MISSING_ROW", f"missing row tag {key}")
    for key in sorted(set(actual_rows) - set(exp_row_keys)):
        record("EXTRA_ROW", f"unexpected row tag {key}")
    for key in exp_pv_keys:
        if key not in actual_pv:
            record("MISSING_PV", f"missing pv tag {key}")
    for key in sorted(set(actual_pv) - set(exp_pv_keys)):
        record("EXTRA_PV", f"unexpected pv tag {key}", got=actual_pv[key])

    # ---------------- compare scores
    S0, S1 = golden["S0"], golden["S1"]
    score_checked = 0
    for qb, kb, r, c in exp_score_keys:
        if (qb, kb, r, c) not in actual_scores:
            continue
        exp = int((S0 if kb == 0 else S1)[qb, r, c])
        got = actual_scores[(qb, kb, r, c)]
        score_checked += 1
        if got != exp:
            record("SCORE", f"score mismatch qb={qb} kb={kb} row={r} col={c}",
                   qb=qb, kb=kb, row=r, col=c, got=got, expected=exp)

    # ---------------- compare softmax/row fields
    row_checked = 0
    for qb, kv, r in exp_row_keys:
        if (qb, kv, r) not in actual_rows:
            continue
        gi = qb * 8 + r
        act = actual_rows[(qb, kv, r)]
        exp_m0 = int(golden["m0"][gi])
        exp_m = int(golden["m_final"][gi]) if kv == 1 else exp_m0
        exp_alpha = int(golden["alpha"][gi]) if kv == 1 else 0
        exp_bypass = int(bool(golden["bypass"][gi])) if kv == 1 else 0
        exp_d = int((golden["D1"] if kv == 0 else golden["D2"])[gi])
        exp_s = [int(x) for x in (S0 if kv == 0 else S1)[qb, r]]
        exp_p = [int(x) for x in (golden["P0"] if kv == 0 else golden["P1"])[qb, r]]
        checks = [
            ("M0", act["m0"], exp_m0),
            ("MFINAL", act["mfinal"], exp_m),
            ("ALPHA", act["alpha"], exp_alpha),
            ("BYPASS", act["bypass"], exp_bypass),
            ("D_BLOCK", act["d_block"], exp_d),
        ]
        for ci, (got, exp) in enumerate(zip(act["s"], exp_s)):
            checks.append((f"S{ci}", got, exp))
        for ci, (got, exp) in enumerate(zip(act["p"], exp_p)):
            checks.append((f"P{ci}", got, exp))
        for kind, got, exp in checks:
            row_checked += 1
            if got != exp:
                extra = {"qb": qb, "kv": kv, "row": r, "got": got, "expected": exp}
                if kind.startswith("P"):
                    extra["col"] = int(kind[1:])
                elif kind.startswith("S"):
                    extra["col"] = int(kind[1:])
                record(kind if kind in ("M0", "MFINAL", "ALPHA", "BYPASS", "D_BLOCK")
                       else kind[0], f"{kind} mismatch qb={qb} kv={kv} row={r}", **extra)

    # ---------------- compare PV raw 37-bit words (valid values fit 35 bits)
    U1, U2 = golden["U1"], golden["U2"]
    pv_checked = 0
    for qb, kb, f, r, c in exp_pv_keys:
        if (qb, kb, f, r, c) not in actual_pv:
            continue
        exp = int((U1 if kb == 0 else U2)[qb, r, f * 8 + c])
        got = actual_pv[(qb, kb, f, r, c)]
        pv_checked += 1
        if got != exp:
            record("PV", f"PV mismatch qb={qb} kb={kb} f={f} row={r} col={c}",
                   qb=qb, kb=kb, f=f, row=r, col=c, got=got, expected=exp)

    # ---------------- SOFTWARE_BRIDGE from RTL exports only
    bridge = compute_bridge(rtl_dir)
    comp = compare_bridge_to_golden(bridge, golden["output"])
    if bridge["errors"]:
        record("BRIDGE", f"bridge assertion/input error: {bridge['first_error']}",
               bridge_errors=len(bridge["errors"]))
    if not comp["ok"] and not bridge["errors"]:
        fe = comp["first_error"] or {}
        record("BRIDGE_OUT", f"bridge output mismatch: {fe.get('message')}",
               index=fe.get("index"), qb=fe.get("qb"), row=fe.get("row"),
               col=fe.get("col"), got=fe.get("got"), expected=fe.get("expected"))
    elif comp["mismatches"] > 0 and not bridge["errors"]:
        # Count remaining bridge mismatches too, but first error is localized above.
        record("BRIDGE_COUNT", f"bridge mismatched words={comp['mismatches']}")

    bridge_dir = rtl_dir / "bridge" if write_bridge else None
    if write_bridge and bridge_dir is not None:
        write_bridge_result(bridge_dir, bridge, rtl_dir)

    return {
        "ok": mismatches == 0,
        "mismatches": mismatches,
        "first_error": first_error,
        "errors_head": errors[:10],
        "checked": {
            "scores": score_checked,
            "row_fields": row_checked,
            "pv_words": pv_checked,
            "bridge_words": comp["matched"],
            "bridge_total": comp["total"],
        },
        "bridge": {
            "nwords": bridge["nwords"],
            "assertions_checked": bridge["assertions_checked"],
            "errors": len(bridge["errors"]),
            "first_error": bridge["first_error"],
            "golden_matched": comp["matched"],
            "golden_total": comp["total"],
            "output_mem_sha256": hashlib.sha256(
                "".join(f"{w:04x}\n" for w in bridge["outputs"]).encode("utf-8")).hexdigest(),
        },
        "files": {
            "rtl_scores.csv": _file_sha(rtl_dir / "rtl_scores.csv"),
            "rtl_rows.csv": _file_sha(rtl_dir / "rtl_rows.csv"),
            "rtl_pv.csv": _file_sha(rtl_dir / "rtl_pv.csv"),
        },
    }


def summarize_chain_outputs(rtl_dir: Path) -> dict:
    """Data-independent export hashes and counts (for OFF/ON bit-identity checks)."""
    rtl_dir = Path(rtl_dir)
    h = {}
    for name in ("rtl_scores.csv", "rtl_rows.csv", "rtl_pv.csv"):
        h[name] = _file_sha(rtl_dir / name)
    br = compute_bridge(rtl_dir)
    h["bridge_output"] = hashlib.sha256(
        "".join(f"{w:04x}\n" for w in br["outputs"]).encode("utf-8")).hexdigest()
    return h
