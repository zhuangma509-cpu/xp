#!/usr/bin/env python3
"""Render a compact acceptance report from generated physical CSV tables."""
from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REP = ROOT / "reports"


def rows(name: str):
    p = REP / name
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def table(headers, data):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in data:
        cells = [str(x).replace("|", "/").replace("\n", " ") for x in r]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def main():
    acc = rows("physical_acceptance.csv")
    res = [r for r in rows("resources36.csv") if r.get("stage") == "route"]
    eps = rows("endpoint_summary36.csv")
    y = rows("yosys36.csv")
    run = rows("run_index.csv")
    lines = ["# Phase-3.6 physical acceptance summary", ""]
    lines.append("Generated from `reports/physical_acceptance.csv`, `reports/resources36.csv`, "
                 "`reports/endpoint_summary36.csv`, `reports/run_index.csv` and "
                 "`reports/yosys36.csv`. Pass requires completed post-route, zero routing errors, "
                 "no blocking DRC, clean check_timing, complete constraint coverage, setup/hold/"
                 "pulse-width/async checks passing, and setup/hold WNS/WHS >= 0 with TNS/THS = 0. "
                 "Only the OOC boundary for the run period is claimed.")
    lines += ["", "## Acceptance by run", ""]
    lines.append(table(
        ["config", "period", "strategy", "route_ok", "routing_err", "block_drc", "check",
         "coverage", "setup", "hold", "pw", "async", "OOC pass", "WNS", "TNS", "fail_ep", "reasons"],
        [[r["config_id"], r["period_ns"], r.get("strategy", "default"), r["route_complete"],
          r["routing_errors"], r["blocking_drc"], r["check_timing_clean"],
          r["constraint_coverage_ok"], r["setup_pass"], r["hold_pass"],
          r["pulse_width_pass"], r["async_recovery_removal_pass"], r["post_route_ooc_pass"],
          r["wns_ns"], r["tns_ns"], r["setup_fail_endpoints"], r["reasons"]] for r in acc]))
    lines += ["", "## Route resources", ""]
    lines.append(table(
        ["config", "period", "strategy", "LUT", "LUT margin", "FF", "FF margin",
         "BRAM36-eq", "DSP", "DSP margin"],
        [[r["config_id"], r["period_ns"], r.get("strategy", "default"), r["lut"],
          20800 - int(float(r["lut"])) if r["lut"] else "", r["ff"],
          41600 - int(float(r["ff"])) if r["ff"] else "", r["bram36_equiv"], r["dsp"],
          90 - int(float(r["dsp"])) if r["dsp"] else ""] for r in res]))
    lines += ["", "## Negative setup endpoint reconciliation", ""]
    lines.append(table(
        ["config", "rows", "unique", "summary fail", "count", "wns", "tns", "hd_clk_src", "export_error"],
        [[r["config_id"], r["endpoint_rows"], r["unique_endpoints"], r["summary_setup_fail"],
          r["count_reconcile"], r["wns_reconcile"], r["tns_reconcile"], r["hd_clk_src"],
          r["export_error"] or "none"] for r in eps]))
    lines += ["", "## Run index (new and reused)", ""]
    lines.append(table(
        ["config", "version", "exp", "period", "strategy", "source", "build_id", "tool_rc",
         "total_s", "report_dir", "dcp_sha256 (prefix)", "notes"],
        [[r["config_id"], r["version"], r["exp"], r["period_ns"], r["strategy"], r["source"],
          r["build_id"], r["tool_rc"], r["total_duration_s"], r["report_dir"],
          r["route_dcp_sha256"][:16] or "N/A", r["notes"]] for r in run]))
    if y:
        lines += ["", "## Yosys structural cross-check (separate tool; not Vivado)", ""]
        lines.append(table(
            ["tag", "top", "params", "rc", "premap_ok", "postmap_ok", "pre_latches",
             "pre_divmod", "post_latches", "post_divmod", "check_problems", "non_memory_warnings",
             "DSP48E1", "RAM32M", "FDRE", "FDCE", "RAMB36E1", "log"],
            [[r.get("tag"), r.get("top"), r.get("params"), r.get("rc"),
              r.get("premap_check_ok"), r.get("postmap_check_ok"), r.get("premap_latches"),
              r.get("premap_divmod"), r.get("postmap_latches"), r.get("postmap_divmod"),
              r.get("check_problem_reports"), r.get("log_warnings_non_memory"),
              r.get("post_dsp48e1"), r.get("post_ram32m"), r.get("post_fdre"),
              r.get("post_fdce"), r.get("post_ramb36e1"), r.get("log_path")] for r in y]))
    out = REP / "acceptance36.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
