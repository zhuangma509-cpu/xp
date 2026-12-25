#!/usr/bin/env python3
"""Independent fixed-point reference for the Phase-3 whole machine.

Pure Python integer arithmetic following the Phase-3 task book directly:
  D  = (D2 << 1) + RNE(D1 * A / 2^14)
  U  = U2 + RNE(U1 * A / 2^15)
  N  = U << 1
  R  = floor(2^36 / D)
  q0 = (U * R) >> 35
  r0 = N - q0 * D
  (q, r) = (q0 + 1, r0 - D) if r0 >= D else (q0, r0)
  y  = q + (2*r > D or (2*r == D and q is odd))
  O  = min(y, 65535)

No RTL or Phase-2 golden function is imported here.  ROM contents are read
from the checked-in hex files.  `check_trace` compares a simulation event
trace (QK/SM/PV/D/INV/MG/CORR) against this reference and localises the first
mismatch by stage, tag and field.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
ROM_DIR = ROOT / "rtl" / "phase2"
H = 32768
LUT_THRESH = 524288
BASE2_THRESH = 1048576
BASE2_LOG2E_Q16 = 94548


def rne_int(n: int, d: int) -> int:
    q, r = divmod(n, d)
    return q + (1 if (2 * r > d or (2 * r == d and (q & 1) == 1)) else 0)


def load_roms(rom_dir: Path | None = None) -> dict[str, list[int]]:
    d = Path(rom_dir) if rom_dir else ROM_DIR
    out = {}
    for name in ("lut", "base2"):
        vals = [int(x, 16) for x in (d / f"rom_{name}.hex").read_text().split()]
        if len(vals) != 256:
            raise ValueError(f"rom_{name}.hex must have 256 entries")
        out[name] = vals
    return out


def exp_value(d: int, mode: str, roms: dict[str, list[int]]) -> int:
    if d < 0:
        raise ValueError("negative exponent difference")
    if mode == "lut":
        if d > LUT_THRESH:
            return 0
        idx = rne_int(255 * d, LUT_THRESH)
        return roms["lut"][idx]
    if mode == "base2":
        if d >= BASE2_THRESH:
            return 0
        t = rne_int(d * BASE2_LOG2E_Q16, 1 << 24)
        j = t & 255
        k = t >> 8
        return rne_int(roms["base2"][j], 1 << k)
    raise ValueError(f"unknown exp mode {mode}")


def read_mem_words(path: Path | str) -> list[int]:
    words = [int(x, 16) for x in Path(path).read_text(encoding="ascii").split()]
    return words


def mat16x32(words: list[int], name: str) -> list[list[int]]:
    if len(words) != 512:
        raise ValueError(f"{name}: expected 512 words, got {len(words)}")
    if any(w < 0 or w > 0xffff for w in words):
        raise ValueError(f"{name}: word out of 16-bit range")
    return [words[r * 32:(r + 1) * 32] for r in range(16)]


def compute_reference(q: list[list[int]], k: list[list[int]], v: list[list[int]],
                      mode: str, roms: dict[str, list[int]] | None = None) -> dict[str, Any]:
    if roms is None:
        roms = load_roms()
    if mode not in ("lut", "base2"):
        raise ValueError(mode)
    score: dict[tuple[int, int, int, int], int] = {}
    sm: dict[tuple[int, int, int], dict[str, Any]] = {}
    pv: dict[tuple[int, int, int, int, int], int] = {}
    d_map: dict[tuple[int, int], int] = {}
    inv_map: dict[tuple[int, int], int] = {}
    merge: dict[tuple[int, int, int, int], int] = {}
    corr: dict[tuple[int, int, int], list[dict[str, int]]] = {}
    fields: dict[str, Any] = {
        "S0": [[[0] * 8 for _ in range(8)] for _ in range(2)],
        "S1": [[[0] * 8 for _ in range(8)] for _ in range(2)],
        "P0": [[[0] * 8 for _ in range(8)] for _ in range(2)],
        "P1": [[[0] * 8 for _ in range(8)] for _ in range(2)],
        "A": [[0] * 8 for _ in range(2)],
        "m0": [0] * 16,
        "m_final": [0] * 16,
        "bypass": [0] * 16,
        "D1": [0] * 16,
        "D2": [0] * 16,
        "D": [0] * 16,
        "R": [0] * 16,
        "U1": [[[0] * 32 for _ in range(8)] for _ in range(2)],
        "U2": [[[0] * 32 for _ in range(8)] for _ in range(2)],
        "U": [[0] * 32 for _ in range(16)],
        "q0": [[0] * 32 for _ in range(16)],
        "r0": [[0] * 32 for _ in range(16)],
        "q": [[0] * 32 for _ in range(16)],
        "r": [[0] * 32 for _ in range(16)],
        "y": [[0] * 32 for _ in range(16)],
        "sat": [[0] * 32 for _ in range(16)],
        "out": [[0] * 32 for _ in range(16)],
    }
    for qb in range(2):
        for r in range(8):
            gi = qb * 8 + r
            qrow = q[gi]
            s0 = [sum(qrow[h] * k[j][h] for h in range(32)) for j in range(8)]
            s1 = [sum(qrow[h] * k[8 + j][h] for h in range(32)) for j in range(8)]
            if max(s1) >= (1 << 37):
                raise ValueError("QK score exceeds 37 bits")
            m0 = max(s0)
            p0 = [exp_value(m0 - s0[j], mode, roms) for j in range(8)]
            d1 = sum(p0)
            u1 = [sum(p0[j] * v[j][c] for j in range(8)) for c in range(32)]
            m1 = max(m0, max(s1))
            alpha = exp_value(m1 - m0, mode, roms)
            bypass = int(m1 == m0)
            if bypass and alpha != H:
                raise AssertionError("Exp(0) must be half")
            p1 = [exp_value(m1 - s1[j], mode, roms) for j in range(8)]
            d2 = sum(p1)
            u2 = [sum(p1[j] * v[8 + j][c] for j in range(8)) for c in range(32)]
            if not (0 <= d1 <= 262144 and 0 <= d2 <= 262144):
                raise ValueError("D1/D2 out of 19-bit range")
            if max(p0 + p1 + [alpha]) > H:
                raise ValueError("P/A above UQ1.15")
            d = (d2 << 1) + rne_int(d1 * alpha, 1 << 14)
            if not (65536 <= d <= 1048576):
                raise ValueError(f"D out of range: {d}")
            rcp = (1 << 36) // d
            if not (0 <= rcp < (1 << 21)):
                raise ValueError("R out of 21-bit range")
            u = [u2[c] + rne_int(u1[c] * alpha, 1 << 15) for c in range(32)]
            if any(x < 0 or x >= (1 << 35) for x in u):
                raise ValueError("U out of 35-bit range")

            fields["S0"][qb][r] = s0
            fields["S1"][qb][r] = s1
            fields["P0"][qb][r] = p0
            fields["P1"][qb][r] = p1
            fields["A"][qb][r] = alpha
            fields["m0"][gi] = m0
            fields["m_final"][gi] = m1
            fields["bypass"][gi] = bypass
            fields["D1"][gi] = d1
            fields["D2"][gi] = d2
            fields["D"][gi] = d
            fields["R"][gi] = rcp
            fields["U1"][qb][r] = u1
            fields["U2"][qb][r] = u2
            fields["U"][gi] = u
            d_map[(qb, r)] = d
            inv_map[(qb, r)] = rcp
            for kb in range(2):
                for j in range(8):
                    score[(qb, kb, r, j)] = (s0 if kb == 0 else s1)[j]
                    p = (p0 if kb == 0 else p1)[j]
                    sm_p = (p0 if kb == 0 else p1)
                    if kb == 0:
                        sm[(qb, kb, r)] = {
                            "m0": m0, "mfinal": m0, "alpha": 0, "bypass": 0,
                            "dblock": d1, "p": sm_p,
                        }
                    else:
                        sm[(qb, kb, r)] = {
                            "m0": m0, "mfinal": m1, "alpha": alpha,
                            "bypass": bypass, "dblock": d2, "p": sm_p,
                        }
                for f in range(4):
                    for lane in range(8):
                        c = 8 * f + lane
                        pv[(qb, 0, f, r, lane)] = u1[c]
                        pv[(qb, 1, f, r, lane)] = u2[c]
                        merge[(qb, f, r, lane)] = u[c]

            alpha_bits = alpha
            corr_rows: list[dict[str, int]] = []
            for c in range(32):
                uc = u[c]
                n = uc << 1
                if n >= (1 << 36):
                    raise ValueError("N overflow")
                q0 = (uc * rcp) >> 35
                if q0 >= (1 << 21):
                    raise ValueError("q0 not 21-bit")
                r0 = n - q0 * d
                if not (0 <= r0 < 2 * d):
                    raise ValueError("r0 bound failed")
                if r0 >= d:
                    qq = q0 + 1
                    rr = r0 - d
                else:
                    qq = q0
                    rr = r0
                if not (0 <= rr < d):
                    raise ValueError("r bound failed")
                y = qq + (1 if (2 * rr > d or (2 * rr == d and (qq & 1) == 1)) else 0)
                if y != rne_int(n, d):
                    raise AssertionError("corrected quotient disagrees with direct RNE")
                sat = int(y > 65535)
                o = min(y, 65535)
                corr_rows.append({
                    "q0": q0, "r0": r0, "fixup": int(r0 >= d),
                    "q": qq, "r": rr, "y": y, "sat": sat, "o": o,
                })
                fields["q0"][gi][c] = q0
                fields["r0"][gi][c] = r0
                fields["q"][gi][c] = qq
                fields["r"][gi][c] = rr
                fields["y"][gi][c] = y
                fields["sat"][gi][c] = sat
                fields["out"][gi][c] = o
            for f in range(4):
                corr[(qb, f, r)] = corr_rows[8 * f:8 * f + 8]

    flat_out = [int(x) for row in fields["out"] for x in row]
    out_digest = hashlib.sha256(b"".join(int(x).to_bytes(2, "big") for x in flat_out)).hexdigest()
    return {
        "mode": mode,
        "score": score,
        "sm": sm,
        "pv": pv,
        "d": d_map,
        "inv": inv_map,
        "merge": merge,
        "corr": corr,
        "fields": fields,
        "output": flat_out,
        "out_sha256": out_digest,
    }


def _parse_trace(trace_path: Path | str) -> dict[str, Any]:
    qk: dict[tuple[int, int, int], list[int]] = {}
    sm: dict[tuple[int, int, int], dict[str, Any]] = {}
    pv: dict[tuple[int, int, int, int], list[int]] = {}
    d_ev: dict[int, list[int]] = {}
    inv: dict[int, list[int]] = {}
    mg: dict[tuple[int, int, int], list[int]] = {}
    corr: dict[tuple[int, int, int], list[dict[str, int]]] = {}
    duplicates: list[str] = []
    malformed: list[str] = []

    def dup_or_put(table, key, value, label):
        if key in table:
            duplicates.append(f"{label} {key}")
        table[key] = value

    for lineno, line in enumerate(Path(trace_path).read_text(encoding="ascii", errors="replace").splitlines(), 1):
        t = line.split()
        if not t:
            continue
        tag = t[0]
        try:
            if tag == "QK" and len(t) == 12:
                key = (int(t[1]), int(t[2]), int(t[3]))
                dup_or_put(qk, key, [int(x, 16) for x in t[4:12]], "QK")
            elif tag == "SM" and len(t) == 17:
                key = (int(t[1]), int(t[2]), int(t[3]))
                dup_or_put(sm, key, {
                    "m0": int(t[4], 16), "mfinal": int(t[5], 16),
                    "alpha": int(t[6], 16), "bypass": int(t[7]),
                    "dblock": int(t[8], 16), "p": [int(x, 16) for x in t[9:17]],
                }, "SM")
            elif tag == "PV" and len(t) == 13:
                key = (int(t[1]), int(t[2]), int(t[3]), int(t[4]))
                dup_or_put(pv, key, [int(x, 16) for x in t[5:13]], "PV")
            elif tag == "D" and len(t) == 10:
                dup_or_put(d_ev, int(t[1]), [int(x, 16) for x in t[2:10]], "D")
            elif tag == "INV" and len(t) == 10:
                dup_or_put(inv, int(t[1]), [int(x, 16) for x in t[2:10]], "INV")
            elif tag == "MG" and len(t) == 12:
                key = (int(t[1]), int(t[2]), int(t[3]))
                dup_or_put(mg, key, [int(x, 16) for x in t[4:12]], "MG")
            elif tag == "CORR" and len(t) == 68:
                key = (int(t[1]), int(t[2]), int(t[3]))
                rows = []
                base = 4
                for lane in range(8):
                    f = t[base + lane * 8: base + lane * 8 + 8]
                    rows.append({
                        "q0": int(f[0], 16), "r0": int(f[1], 16),
                        "fixup": int(f[2]), "q": int(f[3], 16),
                        "r": int(f[4], 16), "y": int(f[5], 16),
                        "sat": int(f[6]), "o": int(f[7], 16),
                    })
                dup_or_put(corr, key, rows, "CORR")
            else:
                malformed.append(f"line {lineno}: unexpected record {tag} ({len(t)} tokens)")
        except ValueError as exc:
            malformed.append(f"line {lineno}: parse error {exc}")
    return {
        "qk": qk, "sm": sm, "pv": pv, "d": d_ev, "inv": inv, "mg": mg, "corr": corr,
        "duplicates": duplicates, "malformed": malformed,
    }


def check_trace(ref: dict[str, Any], trace_path: Path | str, max_store: int = 32) -> dict[str, Any]:
    tr = _parse_trace(trace_path)
    errors: list[dict[str, Any]] = []
    counts: dict[str, int] = {"QK": 0, "SM": 0, "PV": 0, "D": 0, "INV": 0, "MG": 0, "CORR": 0}
    fields_checked: dict[str, int] = {}

    def err(stage: str, key: Any, field: str, exp: Any, got: Any):
        if len(errors) < max_store:
            errors.append({
                "stage": stage, "key": list(key) if isinstance(key, tuple) else key,
                "field": field, "expected": exp, "got": got,
            })

    for item in tr["malformed"]:
        err("PARSE", "trace", "line", "valid record", item)
    for item in tr["duplicates"]:
        err("DUPLICATE", "trace", "key", "unique", item)

    # QK scores: 32 rows x 8 lanes.
    for qb in range(2):
        for kb in range(2):
            for row in range(8):
                key = (qb, kb, row)
                got = tr["qk"].get(key)
                if got is None:
                    err("QK", key, "missing", [ref["score"][(qb, kb, row, c)] for c in range(8)], None)
                    continue
                counts["QK"] += 1
                for c in range(8):
                    exp = ref["score"][(qb, kb, row, c)]
                    if got[c] != exp:
                        err("QK", key + (c,), "score", exp, got[c])
                    fields_checked["QK"] = fields_checked.get("QK", 0) + 1
    for key in sorted(set(tr["qk"]) - {(qb, kb, row) for qb in range(2) for kb in range(2) for row in range(8)}):
        err("QK", key, "extra", None, tr["qk"][key])

    # Softmax rows: m0/mfinal/alpha/bypass/d_block and 8 P values.
    for qb in range(2):
        for kb in range(2):
            for row in range(8):
                key = (qb, kb, row)
                got = tr["sm"].get(key)
                exp = ref["sm"][key]
                if got is None:
                    err("SM", key, "missing", exp, None)
                    continue
                counts["SM"] += 1
                for fld in ("m0", "mfinal", "alpha", "bypass", "dblock"):
                    if got[fld] != exp[fld]:
                        err("SM", key, fld, exp[fld], got[fld])
                    fields_checked["SM_" + fld] = fields_checked.get("SM_" + fld, 0) + 1
                for c in range(8):
                    if got["p"][c] != exp["p"][c]:
                        err("SM", key + (c,), "p", exp["p"][c], got["p"][c])
                    fields_checked["SM_p"] = fields_checked.get("SM_p", 0) + 1
    for key in sorted(set(tr["sm"]) - {(qb, kb, row) for qb in range(2) for kb in range(2) for row in range(8)}):
        err("SM", key, "extra", None, tr["sm"][key])

    # Local PV: 2 qb x 2 kb x 4 f x 8 row x 8 lane = 1024 values.
    for qb in range(2):
        for kb in range(2):
            for f in range(4):
                for row in range(8):
                    key = (qb, kb, f, row)
                    got = tr["pv"].get(key)
                    if got is None:
                        err("PV", key, "missing", [ref["pv"][(qb, kb, f, row, c)] for c in range(8)], None)
                        continue
                    counts["PV"] += 1
                    for lane in range(8):
                        exp = ref["pv"][(qb, kb, f, row, lane)]
                        if got[lane] != exp:
                            err("PV", key + (lane,), "u", exp, got[lane])
                        fields_checked["PV"] = fields_checked.get("PV", 0) + 1
    for key in sorted(set(tr["pv"]) - {(qb, kb, f, row) for qb in range(2) for kb in range(2) for f in range(4) for row in range(8)}):
        err("PV", key, "extra", None, tr["pv"][key])

    # D per qb: 8 lanes x 2 = 16 values.
    for qb in range(2):
        got = tr["d"].get(qb)
        if got is None:
            err("D", (qb,), "missing", [ref["d"][(qb, r)] for r in range(8)], None)
            continue
        counts["D"] += 1
        for r in range(8):
            exp = ref["d"][(qb, r)]
            if got[r] != exp:
                err("D", (qb, r), "D", exp, got[r])
            fields_checked["D"] = fields_checked.get("D", 0) + 1
    for key in sorted(set(tr["d"]) - {0, 1}):
        err("D", (key,), "extra", None, tr["d"][key])

    # R per qb: 8 lanes x 2 = 16 values.
    for qb in range(2):
        got = tr["inv"].get(qb)
        if got is None:
            err("INV", (qb,), "missing", [ref["inv"][(qb, r)] for r in range(8)], None)
            continue
        counts["INV"] += 1
        for r in range(8):
            exp = ref["inv"][(qb, r)]
            if got[r] != exp:
                err("INV", (qb, r), "R", exp, got[r])
            fields_checked["INV"] = fields_checked.get("INV", 0) + 1
    for key in sorted(set(tr["inv"]) - {0, 1}):
        err("INV", (key,), "extra", None, tr["inv"][key])

    # Merged U: 2 qb x 4 f x 8 row x 8 lane = 512 values.
    for qb in range(2):
        for f in range(4):
            for row in range(8):
                key = (qb, f, row)
                got = tr["mg"].get(key)
                if got is None:
                    err("MG", key, "missing", [ref["merge"][(qb, f, row, c)] for c in range(8)], None)
                    continue
                counts["MG"] += 1
                for lane in range(8):
                    exp = ref["merge"][(qb, f, row, lane)]
                    if got[lane] != exp:
                        err("MG", key + (lane,), "U", exp, got[lane])
                    fields_checked["MG"] = fields_checked.get("MG", 0) + 1
    for key in sorted(set(tr["mg"]) - {(qb, f, row) for qb in range(2) for f in range(4) for row in range(8)}):
        err("MG", key, "extra", None, tr["mg"][key])

    # Normalization: 64 records x 8 lanes x 8 fields (512 lanes).
    for qb in range(2):
        for f in range(4):
            for row in range(8):
                key = (qb, f, row)
                got = tr["corr"].get(key)
                exp = ref["corr"][key]
                if got is None:
                    err("CORR", key, "missing", exp, None)
                    continue
                counts["CORR"] += 1
                for lane in range(8):
                    for fld in ("q0", "r0", "fixup", "q", "r", "y", "sat", "o"):
                        if got[lane][fld] != exp[lane][fld]:
                            err("CORR", key + (lane,), fld, exp[lane][fld], got[lane][fld])
                        fields_checked["CORR_" + fld] = fields_checked.get("CORR_" + fld, 0) + 1
    for key in sorted(set(tr["corr"]) - {(qb, f, row) for qb in range(2) for f in range(4) for row in range(8)}):
        err("CORR", key, "extra", None, tr["corr"][key])

    return {
        "trace": str(trace_path),
        "counts": counts,
        "events": len(tr["malformed"]),
        "duplicates": len(tr["duplicates"]),
        "fields_checked": fields_checked,
        "errors": errors,
        "error_count": len(errors),
        "status": "PASS" if not errors else "FAIL",
    }


def check_output(ref: dict[str, Any], output_path: Path | str) -> dict[str, Any]:
    words = read_mem_words(output_path)
    errors = []
    if len(words) != 512:
        errors.append({"stage": "OUTPUT", "field": "length", "expected": 512, "got": len(words)})
    mism = 0
    first = None
    for i, exp in enumerate(ref["output"]):
        if i >= len(words) or words[i] != exp:
            if first is None:
                first = {"index": i, "expected": exp, "got": words[i] if i < len(words) else None}
            mism += 1
    if mism:
        errors.append({"stage": "OUTPUT", "field": "words", "mismatches": mism, "first": first})
    digest = hashlib.sha256(b"".join(w.to_bytes(2, "big") for w in words)).hexdigest() if len(words) == 512 else None
    return {
        "output": str(output_path),
        "mismatches": mism,
        "first_mismatch": first,
        "digest": digest,
        "expected_digest": ref["out_sha256"],
        "status": "PASS" if (not errors and mism == 0 and digest == ref["out_sha256"]) else "FAIL",
        "errors": errors,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase-3 independent fixed-point reference / trace checker")
    ap.add_argument("--q", required=True)
    ap.add_argument("--k", required=True)
    ap.add_argument("--v", required=True)
    ap.add_argument("--mode", choices=["lut", "base2"], required=True)
    ap.add_argument("--trace")
    ap.add_argument("--output")
    ap.add_argument("--report")
    ap.add_argument("--write-expected")
    args = ap.parse_args()
    q = mat16x32(read_mem_words(args.q), "q")
    k = mat16x32(read_mem_words(args.k), "k")
    v = mat16x32(read_mem_words(args.v), "v")
    ref = compute_reference(q, k, v, args.mode)
    if args.write_expected:
        Path(args.write_expected).write_text(
            "".join(f"{w:04x}\n" for w in ref["output"]), encoding="ascii")
    report: dict[str, Any] = {
        "mode": args.mode,
        "out_sha256": ref["out_sha256"],
        "status": "PASS",
    }
    if args.trace:
        tr = check_trace(ref, args.trace)
        report["trace_check"] = tr
        if tr["status"] != "PASS":
            report["status"] = "FAIL"
    if args.output:
        oc = check_output(ref, args.output)
        report["output_check"] = oc
        if oc["status"] != "PASS":
            report["status"] = "FAIL"
    text = json.dumps(report, indent=2)
    if args.report:
        Path(args.report).write_text(text + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "mode": args.mode,
        "out_sha256": ref["out_sha256"],
        "trace": report.get("trace_check", {}).get("status"),
        "output": report.get("output_check", {}).get("status"),
    }))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
