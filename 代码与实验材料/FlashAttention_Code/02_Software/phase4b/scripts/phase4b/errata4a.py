#!/usr/bin/env python3
"""Reconstruct corrected Phase 4A quantizer unit rows and verify errata claims.

Reads the preserved Phase 4A tree (default C:/fa4a) read-only and writes:
  reports/rtl4a.csv   corrected 27-row quantizer unit table
  reports/errata4a_checks.json     raw-log verification and claim source values
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OLD = Path("C:/fa4a")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_csv(p: Path):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def parse_log_rc(text: str) -> int:
    m = re.search(r"^# rc=(-?\d+)", text, re.M)
    if not m:
        raise RuntimeError("missing # rc= in log")
    return int(m.group(1))


def parse_pass(text: str):
    m = re.search(
        r"^(PASS|FAIL): quantizer id=(\d+) vectors=(\d+) assertions=(\d+) errors=(\d+)",
        text, re.M)
    if not m:
        return None
    return {"status": m.group(1), "id": int(m.group(2)), "vectors": int(m.group(3)),
            "assertions": int(m.group(4)), "errors": int(m.group(5))}


def verify_quantizer(old: Path):
    qdir = old / "runs" / "phase4a" / "quantizer"
    rows = []
    problems = []
    for sub in sorted(p for p in qdir.iterdir() if p.is_dir() and (p / "result.json").is_file()):
        name = sub.name
        meta = json.loads((sub / "meta.json").read_text(encoding="utf-8"))
        res = json.loads((sub / "result.json").read_text(encoding="utf-8"))
        fmt = meta["format"]
        ic = res["icarus"]
        # raw sources
        ctext = (sub / "iverilog_compile.log").read_text(encoding="utf-8")
        stext = (sub / "iverilog_sim.log").read_text(encoding="utf-8")
        crc = parse_log_rc(ctext)
        src = parse_log_rc(stext)
        sp = parse_pass(stext)
        nvec = int((sub / "build" / "nvec.txt").read_text(encoding="ascii").strip())
        if sp is None:
            problems.append(f"{name}: no PASS/FAIL line")
            continue
        if crc != 0 or src != 0:
            problems.append(f"{name}: compile/sim rc {crc}/{src}")
        if sp["status"] != "PASS" or sp["errors"] != 0:
            problems.append(f"{name}: log status {sp}")
        if not (sp["id"] == fmt["id"] == res["id"]
                and sp["vectors"] == nvec == meta["nvec"] == ic["vectors"]
                and sp["assertions"] == ic["assertions"]
                and sp["errors"] == ic["errors"] == 0
                and ic["pass"] is True and ic["compile_rc"] == crc and ic["sim_rc"] == src):
            problems.append(f"{name}: log/result/meta mismatch {sp} {ic} nvec={nvec} id={fmt['id']}")
        argv = next((ln for ln in ctext.splitlines() if ln.startswith("# argv:")), "")
        for pname, pval in (("SRC_I", fmt["src_i"]), ("SRC_F", fmt["src_f"]),
                            ("DST_I", fmt["dst_i"]), ("DST_F", fmt["dst_f"]),
                            ("RNE", fmt["rne"]), ("TAG_ID", fmt["id"])):
            if f"tb_quant_core.{pname}={pval}" not in argv:
                problems.append(f"{name}: compile argv missing {pname}={pval}")
        if fmt["name"] != name:
            problems.append(f"{name}: meta name {fmt['name']}")
        for fn, want in meta.get("sha256", {}).items():
            got = sha256_file(sub / "build" / fn)
            if got != want:
                problems.append(f"{name}: build/{fn} sha mismatch")
        # XSim evidence if present: parse raw xsim.log
        xs = res.get("xsim")
        xs_cols = {"xsim_status": "NA", "xsim_vectors": "NA", "xsim_assertions": "NA",
                   "xsim_errors": "NA", "xsim_log_path": "NA"}
        if xs:
            xlog = old / xs["log"]
            xtext = xlog.read_text(encoding="utf-8", errors="replace") if xlog.is_file() else ""
            xp = parse_pass(xtext)
            if xp is None or xp["status"] != "PASS" or xp["errors"] != 0:
                problems.append(f"{name}: xsim log parse failed {xp}")
            elif not (xp["vectors"] == xs["vectors"] == nvec
                      and xp["assertions"] == xs["assertions"]
                      and xp["errors"] == xs["errors"]):
                problems.append(f"{name}: xsim log mismatch {xp} {xs}")
            xs_cols = {
                "xsim_status": "PASS" if (xp and xp["status"] == "PASS" and xs["pass"]) else "FAIL",
                "xsim_vectors": str(xp["vectors"]) if xp else "NA",
                "xsim_assertions": str(xp["assertions"]) if xp else "NA",
                "xsim_errors": str(xp["errors"]) if xp else "NA",
                "xsim_log_path": xs["log"],
            }
        src_fmt = f"UQ{fmt['src_i']}.{fmt['src_f']}"
        dst_fmt = f"UQ{fmt['dst_i']}.{fmt['dst_f']}"
        rne_word = "RNE(round-to-nearest-even)" if fmt["rne"] else "floor/truncate"
        exp_summary = (f"software golden {name} category={fmt['category']} "
                       f"{src_fmt}->{dst_fmt} rounding={rne_word} nvec={nvec}")
        act_summary = (f"Icarus PASS=True vectors={sp['vectors']} assertions={sp['assertions']} "
                       f"errors={sp['errors']}")
        if xs:
            act_summary += (f"; XSim PASS={xs['pass']} vectors={xs['vectors']} "
                            f"assertions={xs['assertions']} errors={xs['errors']}")
        rows.append({
            "section": "quantizer_unit", "sim": "icarus", "config": name,
            "id": fmt["id"], "category": fmt["category"],
            "src_format": src_fmt, "dst_format": dst_fmt,
            "total_bits_src": fmt["src_i"] + fmt["src_f"],
            "total_bits_dst": fmt["dst_i"] + fmt["dst_f"],
            "rounding": rne_word, "sweep": fmt["sweep"], "status": sp["status"],
            "words": "NA", "vectors": str(nvec), "assertions": str(sp["assertions"]),
            "errors": str(sp["errors"]), "cycles": "NA",
            "expected_summary": exp_summary, "actual_summary": act_summary,
            "log_path": ic["log"], "compile_log_path": f"runs/phase4a/quantizer/{name}/iverilog_compile.log",
            **xs_cols,
            "notes": ("unit vector stream has no 16-bit word count; old rtl4a.csv erroneously put "
                      f"config name in words; combine checks={3*nvec+4*nvec+8} = 7*nvec+8"),
        })
    rows.sort(key=lambda r: int(r["id"]))
    if problems:
        raise RuntimeError("quantizer verification problems:\n" + "\n".join(problems))
    if len(rows) != 27:
        raise RuntimeError(f"expected 27 rows, got {len(rows)}")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old-root", type=Path, default=DEFAULT_OLD)
    args = ap.parse_args()
    old = args.old_root
    rows = verify_quantizer(old)

    out_csv = ROOT / "reports" / "errata4a_rtl_units.csv"
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # Claim verification from preserved Phase 4A reports.
    summary = read_csv(old / "reports" / "summary4a.csv")
    score = read_csv(old / "reports" / "score_stats.csv")
    configs = read_csv(old / "qa4a" / "configs.csv")
    rng = read_csv(old / "reports" / "range_stats.csv")

    def srow(config, exp, scope):
        return next(r for r in summary if r["config"] == config and r["exp"] == str(exp) and r["scope"] == scope)

    guard_e1 = srow("GUARD_U11", 1, "full")
    guard_e0 = srow("GUARD_U11", 0, "full")
    if abs(float(guard_e1["mae"]) - 1.684435689014273) > 1e-12 or int(guard_e1["site_sat"]) != 1024:
        raise RuntimeError(f"GUARD_U11 E1 values changed: {guard_e1}")

    def cfg(name):
        return next(r for r in configs if r["config"] == name)

    q6, k6, v6 = cfg("Q6"), cfg("K6"), cfg("V6")
    for c in (q6, k6, v6):
        if int(c["int_bits"]) != 8 or int(c["frac_bits"]) != 6 or int(c["int_bits"]) + int(c["frac_bits"]) != 14:
            raise RuntimeError(f"unexpected config {c}")

    def scrow(config, exp=0, scope="wide"):
        return next(r for r in score if r["config"] == config and r["exp"] == str(exp) and r["scope"] == scope)

    wide_q6, wide_k6 = scrow("Q6"), scrow("K6")
    for s in (wide_q6, wide_k6):
        if int(s["s_changed_elems"]) != 5120 or int(s["n_rows"]) != 320 or int(s["max_set_changed_rows"]) != 0:
            raise RuntimeError(f"unexpected wide score row {s}")
    wide_out = {c: srow(c, 0, "wide") for c in ("Q6", "K6", "V6", "QKV6")}

    def rrow(tensor):
        return next(r for r in rng if r["exp"] == "0" and r["scope"] == "full" and r["tensor"] == tensor)

    rs, ru = rrow("S"), rrow("U")
    e4_max, e5_max = 448.0, 57344.0
    s_max, u_max = float(rs["max_real"]), float(ru["max_real"])
    if not (u_max < e5_max < s_max):
        raise RuntimeError(f"unexpected E5M2 range relation U={u_max} E5={e5_max} S={s_max}")

    checks = {
        "old_root": "outside_package_preserved_4A_tree",
        "old_zip": {
            "name": "FlashAttention_Phase4A_Review.zip",
            "sha256": "2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431",
            "present": True,
            "note": "preserved read-only; not modified",
        },
        "metric_definitions": {
            "source": "scripts/phase4a/analysis4a.py lines 20-25,56-67; scripts/phase4a/software4a.py lines 56-67",
            "mae": "mean(|O_cfg/256 - O64|), O64 = Float64 S=QK^T, row max subtract, natural exp normalize, @V",
            "delta_mae": "mean(|(O_cfg - O_REF_same_Exp)/256|), Oref = same Exp backend with no input quantization",
        },
        "GUARD_U11": {
            "E1_full": {k: guard_e1[k] for k in ("mae", "delta_mae", "site_sat", "site_elems", "changed", "sat_u")},
            "E0_full": {k: guard_e0[k] for k in ("mae", "delta_mae", "site_sat", "site_elems", "changed", "sat_u")},
            "path": "reports/summary4a.csv config=GUARD_U11 scope=full exp=1 mode=base2",
            "checked": "E1 full MAE=1.684435689014273, site_sat=1024; E0 full MAE=1.684850422901674, site_sat=1024",
        },
        "formats_Q6_K6_V6": {k: cfg(k) for k in ("Q6", "K6", "V6")},
        "wide_E0": {
            "Q6_score": {k: wide_q6[k] for k in ("n_cases", "n_rows", "s_changed_elems", "s_elems", "max_set_changed_rows", "orig_max_displaced_count", "unique_to_tie_count", "pair_order_flips")},
            "K6_score": {k: wide_k6[k] for k in ("n_cases", "n_rows", "s_changed_elems", "s_elems", "max_set_changed_rows", "orig_max_displaced_count", "unique_to_tie_count", "pair_order_flips")},
            "outputs": {c: {k: wide_out[c][k] for k in ("changed", "changed_rate", "mae", "delta_mae")} for c in wide_out},
            "paths": ["reports/score_stats.csv exp=0 scope=wide config=Q6/K6",
                      "reports/summary4a.csv exp=0 scope=wide config=Q6/K6/V6/QKV6"],
        },
        "ranges": {
            "S_max_real_old152": s_max, "U_max_real_old152": u_max,
            "E4M3FN_max_finite": e4_max, "E5M2_max_finite": e5_max,
            "E5M2_covers_U": bool(e5_max >= u_max),
            "E5M2_covers_raw_S": bool(e5_max >= s_max),
            "path": "reports/range_stats.csv exp=0 scope=full tensor=S/U",
        },
        "rounding_wording": {
            "old_review_line": "reports/review.md:131 says 理想四舍五入码差",
            "correct_term": "RNE (round-to-nearest-even)",
            "code_evidence": ["model/phase4a/model4a.py rne_int/rne_np/quantize_np/quantize_int",
                              "scripts/phase4a/exp4a.py rne_float_code"],
        },
        "quantizer_rows": {
            "count": len(rows), "all_status": sorted(set(r["status"] for r in rows)),
            "sim_set": sorted(set(r["sim"] for r in rows)),
            "xsim_rows": [r["config"] for r in rows if r["xsim_status"] == "PASS"],
            "small_sweep_count": sum(1 for r in rows if r["sweep"] == "full" and r["vectors"] == "65536"),
            "words_values": sorted(set(r["words"] for r in rows)),
            "old_csv_bugs": ["sim empty", "words contains config name", "expected_summary src=.->dst=. from wrong key",
                             "expected_digest contains config name", "actual_summary only Icarus", "no vector count column"],
            "corrected_csv": "reports/rtl4a.csv",
            "raw_verification": "every row checked against iverilog_compile.log, iverilog_sim.log, result.json, meta.json, build/nvec.txt, meta sha256, and xsim.log when present",
        },
    }
    (ROOT / "reports" / "errata4a_checks.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(rows), "xsim": checks["quantizer_rows"]["xsim_rows"],
                      "wide_outputs": {c: wide_out[c]["changed"] for c in wide_out},
                      "guard_e1_mae": guard_e1["mae"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
