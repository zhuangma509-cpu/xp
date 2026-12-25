#!/usr/bin/env python3
"""SOFTWARE_BRIDGE: Phase-2 history correction and normalisation from RTL exports.

This module is intentionally separate from the RTL and from the golden model.
It reads ONLY the RTL-exported intermediate blocks:
  * rtl_rows.csv : d_block (D1 for kv=0, D2 for kv=1), alpha (kv=1), and tags
  * rtl_pv.csv   : raw 35-bit PV sub-block words (U1 for kb=0, U2 for kb=1)

It computes, using integer arithmetic only:
  D   = (D2 << 1) + RNE(D1 * alpha, 2^14)
  U   = U2 + RNE(U1 * alpha, 2^15)
  N   = U << 1
  R   = floor(2^36 / D)
  q0  = (U * R) >> 35
  r0  = N - q0 * D
  corr = (r0 >= D); qq = q0 + corr; rr = r0 - corr * D
  y   = qq + (1 if 2*rr > D or (2*rr == D and qq odd) else 0)
  out = clamp(y, 0, 65535)

Golden data is never used to fill missing RTL fields.  Optional comparison
against an externally supplied golden output array happens after all 512 words
have been computed from the RTL exports.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

H = 32768
L = 1 << 35
D_SHIFT = 14
U_SHIFT = 15


def rne_int(n: int, d: int) -> int:
    q, r = divmod(n, d)
    return q + (1 if (2 * r > d or (2 * r == d and (q & 1) == 1)) else 0)


def _parse_rows(path: Path) -> tuple[dict, list[str]]:
    errors: list[str] = []
    rows: dict[tuple[int, int, int], dict] = {}
    if not path.exists():
        return rows, [f"missing file {path.name}"]
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        need = {"qb", "kv", "row", "m0", "mfinal", "alpha", "bypass", "d_block",
                "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7",
                "p0", "p1", "p2", "p3", "p4", "p5", "p6", "p7"}
        if reader.fieldnames is None or not need.issubset(set(reader.fieldnames)):
            return rows, [f"malformed header in {path.name}"]
        for lineno, rec in enumerate(reader, start=2):
            try:
                key = (int(rec["qb"]), int(rec["kv"]), int(rec["row"]))
                if key in rows:
                    errors.append(f"duplicate row key {key} at line {lineno}")
                    continue
                rows[key] = {
                    "d_block": int(rec["d_block"], 16),
                    "alpha": int(rec["alpha"], 16),
                    "bypass": int(rec["bypass"]),
                    "m0": int(rec["m0"], 16),
                    "mfinal": int(rec["mfinal"], 16),
                    "p": [int(rec[f"p{i}"], 16) for i in range(8)],
                    "s": [int(rec[f"s{i}"], 16) for i in range(8)],
                }
            except (KeyError, ValueError) as exc:
                errors.append(f"bad row record at {path.name}:{lineno}: {exc}")
    return rows, errors


def _parse_pv(path: Path) -> tuple[dict, list[str]]:
    errors: list[str] = []
    pv: dict[tuple[int, int, int, int, int], int] = {}
    if not path.exists():
        return pv, [f"missing file {path.name}"]
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        need = {"qb", "kb", "f", "row", "col", "u_hex"}
        if reader.fieldnames is None or not need.issubset(set(reader.fieldnames)):
            return pv, [f"malformed header in {path.name}"]
        for lineno, rec in enumerate(reader, start=2):
            try:
                key = (int(rec["qb"]), int(rec["kb"]), int(rec["f"]),
                       int(rec["row"]), int(rec["col"]))
                if key in pv:
                    errors.append(f"duplicate pv key {key} at line {lineno}")
                    continue
                pv[key] = int(rec["u_hex"], 16)
            except (KeyError, ValueError) as exc:
                errors.append(f"bad pv record at {path.name}:{lineno}: {exc}")
    return pv, errors


def compute_bridge(rtl_dir: Path) -> dict:
    """Compute all 512 normalised words exclusively from RTL CSV exports."""
    rtl_dir = Path(rtl_dir)
    rows, row_err = _parse_rows(rtl_dir / "rtl_rows.csv")
    pv, pv_err = _parse_pv(rtl_dir / "rtl_pv.csv")
    errors = list(row_err) + list(pv_err)
    first_error = errors[0] if errors else None
    outputs: list[int] = []
    details: list[dict] = []
    assertions_checked = 0
    zeros = 0
    for qb in range(2):
        for row in range(8):
            gi = qb * 8 + row
            k0 = rows.get((qb, 0, row))
            k1 = rows.get((qb, 1, row))
            if k0 is None or k1 is None:
                msg = f"missing row export qb={qb} row={row} (kv0={k0 is not None}, kv1={k1 is not None})"
                errors.append(msg)
                if first_error is None:
                    first_error = msg
                continue
            d1 = k0["d_block"]
            d2 = k1["d_block"]
            alpha = k1["alpha"]
            if not (0 <= d1 <= 262144 and 0 <= d2 <= 262144):
                msg = f"local denominator range qb={qb} row={row} D1={d1} D2={d2}"
                errors.append(msg)
                if first_error is None:
                    first_error = msg
            if not (0 <= alpha <= H):
                msg = f"alpha range qb={qb} row={row} A={alpha}"
                errors.append(msg)
                if first_error is None:
                    first_error = msg
            d = (d2 << 1) + rne_int(d1 * alpha, 1 << D_SHIFT)
            assertions_checked += 1
            if not (65536 <= d <= 1048576):
                msg = f"D range qb={qb} row={row} D={d}"
                errors.append(msg)
                if first_error is None:
                    first_error = msg
            for c in range(32):
                f = c // 8
                lane = c % 8
                u1 = pv.get((qb, 0, f, row, lane))
                u2 = pv.get((qb, 1, f, row, lane))
                if u1 is None or u2 is None:
                    msg = f"missing PV export qb={qb} row={row} col={c} (u1={u1 is not None}, u2={u2 is not None})"
                    errors.append(msg)
                    if first_error is None:
                        first_error = msg
                    continue
                if not (0 <= u1 < L and 0 <= u2 < L):
                    msg = f"raw U out of 35 bits qb={qb} row={row} col={c} U1={u1} U2={u2}"
                    errors.append(msg)
                    if first_error is None:
                        first_error = msg
                u = u2 + rne_int(u1 * alpha, 1 << U_SHIFT)
                if not (0 <= u < L):
                    msg = f"U range qb={qb} row={row} col={c} U={u}"
                    errors.append(msg)
                    if first_error is None:
                        first_error = msg
                n = u << 1
                rcp = (1 << 36) // d
                q0 = (u * rcp) >> 35
                r0 = n - q0 * d
                assertions_checked += 1
                if not (0 <= r0 < 2 * d):
                    msg = f"r0 range qb={qb} row={row} col={c} q0={q0} r0={r0} D={d}"
                    errors.append(msg)
                    if first_error is None:
                        first_error = msg
                corr = 1 if r0 >= d else 0
                qq = q0 + corr
                rr = r0 - (d if corr else 0)
                if not (0 <= rr < d):
                    msg = f"r range qb={qb} row={row} col={c} qq={qq} rr={rr} D={d}"
                    errors.append(msg)
                    if first_error is None:
                        first_error = msg
                y = qq + (1 if (2 * rr > d or (2 * rr == d and (qq & 1) == 1)) else 0)
                direct = rne_int(n, d)
                assertions_checked += 1
                if y != direct:
                    msg = f"correction/direct mismatch qb={qb} row={row} col={c} y={y} direct={direct}"
                    errors.append(msg)
                    if first_error is None:
                        first_error = msg
                out = 0 if y < 0 else (65535 if y > 65535 else y)
                if out == 0:
                    zeros += 1
                outputs.append(out)
                details.append({
                    "qb": qb, "row": row, "col": c, "D1": d1, "D2": d2, "alpha": alpha,
                    "U1": u1, "U2": u2, "D": d, "U": u, "R": rcp, "q0": q0, "r0": r0,
                    "corr": corr, "qq": qq, "rr": rr, "y": y, "out": out,
                })
    if len(outputs) != 512 and first_error is None:
        first_error = f"incomplete bridge output: {len(outputs)} of 512 words"
        errors.append(first_error)
    return {
        "source": "SOFTWARE_BRIDGE",
        "outputs": outputs,
        "details": details,
        "errors": errors,
        "first_error": first_error,
        "assertions_checked": assertions_checked,
        "zero_words": zeros,
        "nwords": len(outputs),
    }


def write_bridge_result(out_dir: Path, res: dict, rtl_dir: Path) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    mem_path = out_dir / "bridge_output.mem"
    mem_path.write_text("".join(f"{w:04x}\n" for w in res["outputs"]), encoding="utf-8")
    det_path = out_dir / "bridge_details.csv"
    fields = ["qb", "row", "col", "D1", "D2", "alpha", "U1", "U2", "D", "U",
              "R", "q0", "r0", "corr", "qq", "rr", "y", "out"]
    with det_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(res["details"])
    sha = hashlib.sha256(mem_path.read_bytes()).hexdigest()
    summary = {
        "source": "SOFTWARE_BRIDGE",
        "inputs": {"rtl_dir": str(Path(rtl_dir).name),
                   "rows_sha256": hashlib.sha256((Path(rtl_dir) / "rtl_rows.csv").read_bytes()).hexdigest()
                   if (Path(rtl_dir) / "rtl_rows.csv").exists() else None,
                   "pv_sha256": hashlib.sha256((Path(rtl_dir) / "rtl_pv.csv").read_bytes()).hexdigest()
                   if (Path(rtl_dir) / "rtl_pv.csv").exists() else None},
        "nwords": res["nwords"], "assertions_checked": res["assertions_checked"],
        "errors": len(res["errors"]), "first_error": res["first_error"],
        "output_mem_sha256": sha,
    }
    (out_dir / "bridge_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def compare_bridge_to_golden(res: dict, golden_out) -> dict:
    """Compare already-computed bridge outputs against an external golden array."""
    flat = [int(x) for x in (golden_out.reshape(-1) if hasattr(golden_out, "reshape") else golden_out)]
    mismatch = None
    count = 0
    if len(flat) != 512:
        mismatch = {"index": -1, "got": len(res["outputs"]), "expected": len(flat),
                    "message": "golden length != 512"}
        count = 1
    else:
        for idx, (got, exp) in enumerate(zip(res["outputs"], flat)):
            if got != exp:
                count += 1
                if mismatch is None:
                    mismatch = {"index": idx, "qb": idx // 256,
                                "row": (idx % 256) // 32, "col": idx % 32,
                                "got": got, "expected": exp,
                                "message": f"bridge output mismatch at word {idx}"}
    return {
        "ok": count == 0 and not res["errors"],
        "matched": 512 - count if len(flat) == 512 else 0,
        "total": 512,
        "mismatches": count,
        "first_error": res["first_error"] if res["errors"] else mismatch,
        "rtl_errors": len(res["errors"]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="SOFTWARE_BRIDGE for Phase-2 RTL intermediate exports")
    ap.add_argument("--rtl-dir", required=True, help="directory containing rtl_rows.csv and rtl_pv.csv")
    ap.add_argument("--out-dir", required=True, help="directory for bridge_output.mem and details")
    ap.add_argument("--golden-expected-mem", default=None,
                    help="optional 512-word golden hex file (external comparison only)")
    args = ap.parse_args(argv)
    rtl_dir = Path(args.rtl_dir)
    out_dir = Path(args.out_dir)
    res = compute_bridge(rtl_dir)
    summary = write_bridge_result(out_dir, res, rtl_dir)
    print(f"SOFTWARE_BRIDGE nwords={res['nwords']} assertions={res['assertions_checked']} "
          f"errors={len(res['errors'])} output_sha256={summary['output_mem_sha256']}")
    if res["first_error"]:
        print(f"SOFTWARE_BRIDGE first_error={res['first_error']}")
    rc = 0
    if args.golden_expected_mem:
        words = [int(x, 16) for x in Path(args.golden_expected_mem).read_text().split()]
        comp = compare_bridge_to_golden(res, words)
        (out_dir / "bridge_compare.json").write_text(json.dumps(comp, indent=2) + "\n", encoding="utf-8")
        print(f"SOFTWARE_BRIDGE golden_compare matched={comp['matched']}/{comp['total']} "
              f"ok={comp['ok']} first_error={comp['first_error']}")
        if not comp["ok"]:
            rc = 1
    elif res["errors"]:
        rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
