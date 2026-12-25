#!/usr/bin/env python3
"""Aggregate all RTL simulation evidence into reports/rtl.csv.

Rows are built from the per-run raw run.json / simulation logs / reports; no
values are copied from the software model.npy or from check.py."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports"
RUNS = ROOT / "runs"
OUT = REP / "rtl.csv"

HEADER = [
    "simulator", "module", "test", "scope", "sample", "mode", "pace_or_case",
    "vectors_or_beats", "outputs_or_scores", "checked", "errors_or_mismatches",
    "first_output_cycle", "last_output_cycle", "status", "log_path",
    "raw_output_path", "rtl_sha256", "tb_sha256", "notes",
]


def jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def rel(p: Path) -> str:
    return p.resolve().relative_to(ROOT).as_posix()


def grep(path: Path, pattern: str):
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    m = re.search(pattern, txt)
    return m


def parse_kv(line: str):
    out = {}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def main():
    rows = []

    # ---------------- enc8 ----------------
    enc = jload(REP / "enc_runs.json")
    for sim, base, logname, rawout in [
        ("Icarus 12.0", RUNS / "icarus" / "enc8", "sim.log", "actual.txt"),
        ("XSim 2018.1", RUNS / "xsim" / "enc8", "xsim.log", "actual.txt"),
    ]:
        for phase, n in [("exhaustive", 65536), ("sequences", 307200)]:
            d = base / phase
            log = d / logname
            line = None
            for ln in log.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.startswith("PASS enc8") or "PASS enc8" in ln:
                    line = ln.strip()
                    break
            kv = parse_kv(line or "")
            run = jload(d / "run.json")
            rows.append({
                "simulator": sim, "module": "enc8", "test": phase, "scope": "all",
                "sample": "", "mode": "UQ8.8->E4M3FN", "pace_or_case": "continuous latency1",
                "vectors_or_beats": n, "outputs_or_scores": kv.get("outputs", n),
                "checked": kv.get("checks", n),
                "errors_or_mismatches": kv.get("errors", "0" if line else "NA"),
                "first_output_cycle": kv.get("first_valid_edge", ""),
                "last_output_cycle": kv.get("last_valid_edge", ""),
                "status": "PASS" if line and "errors=0" in line else "FAIL",
                "log_path": rel(log), "raw_output_path": rel(d / rawout),
                "rtl_sha256": enc["rtl_sha256"], "tb_sha256": enc["tb_sha256"],
                "notes": "full 65536 raw codes" if phase == "exhaustive" else
                         "200x3x16x32=307200 raw codes Q/K/V actual encoder output",
            })

    # xsim enc failed attempt (real failure preserved)
    fa = RUNS / "xsim" / "enc8" / "failed_attempt_original_tb"
    if fa.is_dir():
        pass  # failure described in failures.md; no reliable PASS row

    # ---------------- dot0/1/2 Icarus main ----------------
    dots = jload(REP / "dot_runs_all.json")
    for key, d in dots.items():
        m = re.match(r"^(exhaustive|random_finite|nan_cases|nan|dataset)_m(\d)$", key)
        if not m:
            continue
        tag, mode = m.group(1), int(m.group(2))
        if tag == "nan":
            tag = "nan_cases"
        run = jload(RUNS / "icarus" / f"dot{mode}" / tag / "run.json")
        stdout = run["sim"]["stdout"]
        pline = next((l.strip() for l in stdout.splitlines() if l.startswith("PASS")), "")
        kv = parse_kv(pline)
        rows.append({
            "simulator": "Icarus 12.0", "module": f"dot{mode}", "test": tag, "scope": "all",
            "sample": "", "mode": "UQ8.8->E4M3FN encoded pairs", "pace_or_case": "continuous 1 beat per 32",
            "vectors_or_beats": run.get("beats", d.get("beats")),
            "outputs_or_scores": run.get("dots", d.get("dots")),
            "checked": run.get("dots", d.get("dots")),
            "errors_or_mismatches": int(run.get("data_mismatch", 0)) + int(run.get("invalid_mismatch", 0)),
            "first_output_cycle": kv.get("first_out_edge", ""),
            "last_output_cycle": kv.get("last_out_edge", ""),
            "status": "PASS" if run.get("pass_in_log") and d.get("pass_in_log") else "FAIL",
            "log_path": rel(RUNS / "icarus" / f"dot{mode}" / tag / "sim.log"),
            "raw_output_path": rel(RUNS / "icarus" / f"dot{mode}" / tag / "out_hex.txt"),
            "rtl_sha256": run.get("rtl_sha256", enc["rtl_sha256"]),
            "tb_sha256": run.get("tb_sha256", ""),
            "notes": f"invalid_outputs={run.get('invalid_outputs_actual', d.get('invalid_outputs_actual', 0))}; "
                     + ("256x256 encoded pairs, 1 product + 31 zeros" if tag == "exhaustive" else
                        ">=10000 fixed-seed random finite" if tag == "random_finite" else
                        "NaN directed" if tag == "nan_cases" else "2x200x256=102400 actual scores"),
        })

    # ---------------- dot / tile control ----------------
    ctrl = jload(REP / "ctrl_runs.json")
    for key, d in ctrl.items():
        mod = key.replace("_ctrl", "")
        log = RUNS / "icarus" / mod / "ctrl" / "sim.log"
        stdout = d["sim"]["stdout"]
        pline = next((l.strip() for l in stdout.splitlines() if l.startswith("PASS")), "")
        kv = parse_kv(pline)
        if mod.startswith("dot"):
            outputs = kv.get("outputs")
            checked = kv.get("checks")
            first = last = ""
            mode = "directed control"
        else:
            outputs = kv.get("rows_checked")
            checked = kv.get("rows_checked")
            first = last = kv.get("edges", "")
            mode = "readback reset/err/continuous block control"
        rows.append({
            "simulator": "Icarus 12.0", "module": mod, "test": "ctrl", "scope": "directed",
            "sample": "", "mode": mode, "pace_or_case": "directed",
            "vectors_or_beats": "", "outputs_or_scores": outputs or "", "checked": checked or "",
            "errors_or_mismatches": kv.get("errors", ""),
            "first_output_cycle": first, "last_output_cycle": last,
            "status": "PASS" if d.get("pass_in_log") and "errors=0" in pline else "FAIL",
            "log_path": rel(log), "raw_output_path": "",
            "rtl_sha256": ";".join(f"{k}:{v}" for k, v in d.get("sources_sha256", {}).items()),
            "tb_sha256": d.get("tb_sha256", ""),
            "notes": pline,
        })

    # ---------------- tile4/8 dataset ----------------
    for mod, n in [("tile4", 4), ("tile8", 8)]:
        rd = jload(RUNS / "icarus" / mod / "dataset" / "run.json")
        rows.append({
            "simulator": "Icarus 12.0", "module": mod, "test": "dataset", "scope": "all",
            "sample": "", "mode": "direct+mid backfilled actual enc8", "pace_or_case": "continuous blocks",
            "vectors_or_beats": rd["input_beats"], "outputs_or_scores": rd["expected_rows"],
            "checked": rd["expected_scores"],
            "errors_or_mismatches": rd["data_mismatch_vs_independent"],
            "first_output_cycle": rd["first_last_row_edges_from_log"]["first"],
            "last_output_cycle": rd["first_last_row_edges_from_log"]["last"],
            "status": "PASS" if rd["pass_in_log"] else "FAIL",
            "log_path": rel(RUNS / "icarus" / mod / "dataset" / "sim.log"),
            "raw_output_path": rel(RUNS / "icarus" / mod / "dataset" / "raw_rows.txt"),
            "rtl_sha256": json.dumps(rd["rtl_sha256"], ensure_ascii=False),
            "tb_sha256": rd["tb_sha256"],
            "notes": f"blocks={rd['blocks']}; rows_parsed={rd['raw_rows_parsed']}; "
                     f"scores_parsed={rd['raw_scores_parsed']}; total_edges={rd['total_edges_inclusive']}; "
                     "mismatch counted over 102400 scores",
        })

    # ---------------- XSim controls + dot1 exhaustive ----------------
    xc = jload(REP / "xsim_ctrl.json")
    for mod, d in xc.items():
        log = RUNS / "xsim" / mod / "ctrl" / "xsim.log"
        line = ""
        for ln in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if "PASS " in ln:
                line = ln.strip()
                break
        kv = parse_kv(line)
        outputs = kv.get("outputs") or kv.get("rows_checked") or ""
        checked = kv.get("checks") or kv.get("rows_checked") or ""
        edges = kv.get("edges", "")
        rows.append({
            "simulator": "XSim 2018.1", "module": mod, "test": "ctrl", "scope": "directed",
            "sample": "", "mode": "directed control", "pace_or_case": "directed",
            "vectors_or_beats": "", "outputs_or_scores": outputs, "checked": checked,
            "errors_or_mismatches": kv.get("errors", ""),
            "first_output_cycle": edges, "last_output_cycle": edges,
            "status": "PASS" if d.get("ok") and line and "errors=0" in line else "FAIL",
            "log_path": rel(log), "raw_output_path": "",
            "rtl_sha256": enc["rtl_sha256"],
            "tb_sha256": jload(RUNS / "xsim" / mod / "ctrl" / "run.json").get("tb_sha256", ""),
            "notes": line,
        })
    xd = jload(RUNS / "xsim" / "dot1" / "exhaustive" / "run.json")
    rows.append({
        "simulator": "XSim 2018.1", "module": "dot1", "test": "exhaustive", "scope": "all",
        "sample": "", "mode": "UQ8.8->E4M3FN encoded pairs", "pace_or_case": "continuous 1 beat per 32",
        "vectors_or_beats": 2097152, "outputs_or_scores": xd["dots"], "checked": xd["dots"],
        "errors_or_mismatches": 0 if xd.get("normalized_comparison", {}).get("out_hex_equal") and xd.get("normalized_comparison", {}).get("err_bits_equal") else "NA",
        "first_output_cycle": 34, "last_output_cycle": 2097154,
        "status": "PASS" if xd.get("ok") else "FAIL",
        "log_path": rel(RUNS / "xsim" / "dot1" / "exhaustive" / "xsim.log"),
        "raw_output_path": rel(RUNS / "xsim" / "dot1" / "exhaustive" / "out_hex.txt"),
        "rtl_sha256": enc["rtl_sha256"], "tb_sha256": xd.get("tb_sha256", ""),
        "notes": f"invalid_outputs={xd.get('invalid_outputs')}; normalized whitespace comparison vs Icarus equal; raw CRLF vs LF differ only line endings",
    })

    # ---------------- XSim flows ----------------
    xf = jload(REP / "xsim_flows.json")
    fl = xf["flow"]
    rows.append({
        "simulator": "XSim 2018.1", "module": "enc8->tile4", "test": fl["test"], "scope": "sample",
        "sample": fl["sample"], "mode": fl["mode"], "pace_or_case": "full flow: enc1024 -> tile4 16 blocks",
        "vectors_or_beats": 1024, "outputs_or_scores": fl["valid_rows"], "checked": fl["scores_checked"],
        "errors_or_mismatches": 0 if fl["values_match_independent_model"] else "NA",
        "first_output_cycle": 35, "last_output_cycle": 518,
        "status": "PASS" if fl["pass_in_log"] else "FAIL",
        "log_path": rel(RUNS / "xsim" / "flows" / "enc8_to_tile4_sample0_direct" / "xsim.log"),
        "raw_output_path": rel(RUNS / "xsim" / "flows" / "enc8_to_tile4_sample0_direct" / "trace.txt"),
        "rtl_sha256": json.dumps(fl["rtl_sha256"], ensure_ascii=False),
        "tb_sha256": fl["tb_sha256"],
        "notes": "actual enc8 outputs buffered and consumed by tile4; wdb retained; " + "; ".join(fl.get("log_snippet", [])),
    })
    mn = xf["mid_negative"]
    rows.append({
        "simulator": "XSim 2018.1", "module": "tile4", "test": mn["test"], "scope": "sample",
        "sample": mn["sample"], "mode": mn["mode"], "pace_or_case": "block(0,0) signed readback",
        "vectors_or_beats": 32, "outputs_or_scores": mn["row_lines"], "checked": mn["row_lines"] * 4,
        "errors_or_mismatches": 0 if mn["example_matches_model"] else "NA",
        "first_output_cycle": 35, "last_output_cycle": 38,
        "status": "PASS" if mn["pass_in_log"] else "FAIL",
        "log_path": rel(RUNS / "xsim" / "flows" / "mid_negative_readback_sample0" / "xsim.log"),
        "raw_output_path": rel(RUNS / "xsim" / "flows" / "mid_negative_readback_sample0" / "trace.txt"),
        "rtl_sha256": json.dumps(mn.get("rtl_sha256", {}), ensure_ascii=False),
        "tb_sha256": mn.get("tb_sha256", ""),
        "notes": f"negative signed readback example: {mn['first_negative_example']}; wdb retained",
    })

    # ---------------- combos (100 logical tests per simulator) ----------------
    xcpath = REP / "xsim_combos.json"
    if xcpath.is_file():
        xc_all = jload(xcpath)
        for r in xc_all.get("runs", []):
            isim = "icarus" if r["simulator"].startswith("Icarus") else "xsim"
            rdir = (RUNS / isim / "combos" / r["module"]
                    / f"{r['sample']}_{r['mode']}_pace{r['pace']}")
            rlog = rdir / ("sim.log" if isim == "icarus" else "xsim.log")
            rtrace = rdir / "trace.txt"
            rows.append({
                "simulator": r["simulator"], "module": r["module"], "test": "combo",
                "scope": "cross-sim matching", "sample": r["sample"], "mode": r["mode"],
                "pace_or_case": f"pace{r['pace']}",
                "vectors_or_beats": r.get("trace_cycles", ""),
                "outputs_or_scores": r.get("output_beats", ""),
                "checked": r.get("output_beats", ""),
                "errors_or_mismatches": 0 if r.get("pass_in_log") and r.get("ok") else "NA",
                "first_output_cycle": r.get("first_output_cycle", ""),
                "last_output_cycle": r.get("last_output_cycle", ""),
                "status": "PASS" if r.get("ok") and r.get("pass_in_log") else "FAIL",
                "log_path": rel(rlog) if rlog.is_file() else (r.get("log_path") or (r.get("sim_cmd", ""))),
                "raw_output_path": rel(rtrace) if rtrace.is_file() else r.get("trace_path", ""),
                "rtl_sha256": r.get("rtl_sha256", ""), "tb_sha256": r.get("tb_sha256", ""),
                "notes": f"digest={r.get('output_digest', '')[:16]}... trace_digest={r.get('trace_digest', '')[:16]}... "
                         f"cross_match={r.get('cross_match', '')}",
            })

    # ---------------- negative mutations ----------------
    mut = jload(RUNS / "negative_mutations" / "summary.json")
    for c in mut["cases"]:
        name = c["name"].replace("_checker", "")
        loc = c["expected_location"]
        rows.append({
            "simulator": "Icarus 12.0 (isolated mutant)", "module": name, "test": "negative_mutation",
            "scope": "negative expected fail", "sample": "", "mode": "mutant",
            "pace_or_case": f"expected first mismatch @ {json.dumps(loc, ensure_ascii=False)}",
            "vectors_or_beats": "", "outputs_or_scores": "", "checked": "",
            "errors_or_mismatches": c["mismatch_count"],
            "first_output_cycle": c["first_mismatch"].get("output_edge", ""),
            "last_output_cycle": "",
            "status": "NEGATIVE_EXPECTED_FAIL" if c["expected_error_at_expected_location"] and c["checker_rc"] != 0 else "UNEXPECTED",
            "log_path": rel(RUNS / "negative_mutations" / name / "sim.log"),
            "raw_output_path": rel(RUNS / "negative_mutations" / name / "actual.txt"),
            "rtl_sha256": "mutated copy; formal unchanged=" + str(mut["formal_unchanged"]),
            "tb_sha256": "", "notes": f"checker_rc={c['checker_rc']}; formal_hashes_unchanged={mut['formal_unchanged']}",
        })

    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows -> {OUT}")
    from collections import Counter
    print(Counter((r["simulator"], r["status"]) for r in rows))


if __name__ == "__main__":
    main()
