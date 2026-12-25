#!/usr/bin/env python3
"""Generate Phase-3.6 physical/endpoint/resource/warning/acceptance report tables."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHYS = ROOT / "runs" / "physical"
REPORTS = ROOT / "reports"
sys.path.insert(0, str(ROOT / "scripts"))


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def write_csv(name: str, fields: list[str], rows: list[dict]):
    out = REPORTS / name
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"wrote {out} rows={len(rows)}")


def load_summaries():
    out = []
    for p in sorted(PHYS.glob("*/summary.json")):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"warning: cannot read {p}: {exc}")
            continue
        if "stages" not in j:
            continue
        out.append((p.parent, j))
    return out


def parse_async(report_path: Path):
    res = {"async_wns_ns": "N/A", "async_tns_ns": "N/A", "async_fail_endpoints": "N/A",
           "async_total_endpoints": "N/A", "hold_async_wns_ns": "N/A",
           "hold_async_tns_ns": "N/A", "hold_async_fail_endpoints": "N/A"}
    if not report_path.exists():
        return res
    txt = report_path.read_text(encoding="utf-8", errors="replace")
    for ln in txt.splitlines():
        if "**async_default**" in ln:
            nums = re.findall(r"-?\d+\.\d+|-?\d+", ln.replace("**async_default**", " "))
            # Order: group, from, to, setupWNS,TNS,fail,total, holdWNS,TNS,fail,total
            vals = ln.split()
            # find index of group token
            try:
                i = vals.index("**async_default**")
                # Usually clk clk then 8 numbers
                nums_tail = [v for v in vals[i + 1:] if re.fullmatch(r"-?\d+(?:\.\d+)?", v)]
                if len(nums_tail) >= 8:
                    res["async_wns_ns"] = nums_tail[0]
                    res["async_tns_ns"] = nums_tail[1]
                    res["async_fail_endpoints"] = nums_tail[2]
                    res["async_total_endpoints"] = nums_tail[3]
                    res["hold_async_wns_ns"] = nums_tail[4]
                    res["hold_async_tns_ns"] = nums_tail[5]
                    res["hold_async_fail_endpoints"] = nums_tail[6]
            except Exception:
                pass
            break
    return res


def parse_command_timing(dest: Path):
    cmd = dest / "command.txt"
    rc = ""
    total = ""
    started = ""
    if cmd.exists():
        for ln in cmd.read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith("rc="):
                rc = ln.split("=", 1)[1].strip()
            elif ln.startswith("duration_s="):
                total = ln.split("=", 1)[1].strip()
            elif ln.startswith("started="):
                started = ln.split("=", 1)[1].strip()
    stage_dur = {}
    if started:
        try:
            t0 = datetime.fromisoformat(started).timestamp()
            prev = t0
            for st in ("synth", "opt", "place", "route"):
                rp = dest / f"{st}_timing.rpt"
                if rp.exists():
                    mt = rp.stat().st_mtime
                    stage_dur[st] = round(max(0.0, mt - prev), 1)
                    prev = mt
        except Exception:
            pass
    return rc, total, stage_dur


def main():
    sums = load_summaries()
    run_rows, worst_rows, directed_rows = [], [], []
    resource_rows, warning_rows, accept_rows = [], [], []
    endpoint_summary, endpoint_classes, endpoint_groups, endpoint_detail_rows = [], [], [], []
    for dest, j in sums:
        cfg = j.get("id") or dest.name
        ver = j.get("version", "")
        exp = j.get("exp", "")
        period = j.get("period_ns", "")
        part = j.get("part", "")
        build_id = j.get("build_id", "")
        params = j.get("params", {}) or {}
        run_info_p = dest / "run_info.json"
        run_info = json.loads(run_info_p.read_text(encoding="utf-8")) if run_info_p.exists() else {}
        sources = run_info.get("sources", [])
        rc, total, stage_dur = parse_command_timing(dest)
        dcp = dest / "route.dcp"
        dcp_sha = sha256(dcp) if dcp.exists() else ""
        route_st = j.get("stages", {}).get("route", {})
        rt = route_st.get("timing", {}) or {}
        rs = route_st.get("route_status", {}) or {}
        reused = bool(j.get("reused_from_phase35"))
        notes = []
        if reused:
            notes.append("reused Phase-3.5 identical V3 config; original raw reports/DCP preserved")
        notes.append("stage durations derived from report mtimes and command start; total from command.txt")
        run_rows.append({
            "config_id": cfg, "version": ver, "exp": exp, "prefetch": j.get("prefetch", 1),
            "cross": j.get("cross", 1), "part": part, "period_ns": period,
            "strategy": j.get("strategy") or run_info.get("strategy", "default"), "source": "phase35_reused" if reused else "phase36_new",
            "build_id": build_id, "tool_rc": rc, "total_duration_s": total,
            "stage_durations_s": json.dumps(stage_dur, sort_keys=True),
            "stage_status": json.dumps(j.get("stage_status_raw", {}), sort_keys=True),
            "route_dcp_sha256": dcp_sha,
            "route_dcp_path": (dcp.relative_to(ROOT).as_posix() if dcp.exists() else ""),
            "report_dir": dest.relative_to(ROOT).as_posix(),
            "run_log": (dest / "vivado.log").relative_to(ROOT).as_posix(),
            "sources": ";".join(sources),
            "notes": " | ".join(notes),
        })
        # Worst setup/hold paths per stage.
        for st in ("synth", "opt", "place", "route"):
            s = j.get("stages", {}).get(st, {})
            tm = s.get("timing", {}) or {}
            for kind, pref in (("setup", "setup_"), ("hold", "hold_")):
                if tm.get(pref + "slack_ns") is None:
                    continue
                worst_rows.append({
                    "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
                    "stage": st, "path_type": kind, "slack_ns": tm.get(pref + "slack_ns"),
                    "startpoint": tm.get(pref + "from", "N/A"),
                    "endpoint": tm.get(pref + "to", "N/A"),
                    "logic_levels": tm.get(pref + "levels", "N/A"),
                    "data_path_delay_ns": tm.get(pref + "data_delay_ns", "N/A"),
                    "logic_delay_ns": tm.get(pref + "logic_delay_ns", "N/A"),
                    "route_delay_ns": tm.get(pref + "route_delay_ns", "N/A"),
                    "report_path": (dest / f"{st}_timing.rpt").relative_to(ROOT).as_posix(),
                })
        # Resources (all stages) with budget checks.
        for st in ("synth", "opt", "place", "route"):
            s = j.get("stages", {}).get(st, {})
            u = s.get("util", {}) or {}
            if not u:
                continue
            rom = s.get("rom_init", {}) or {}
            raw = u.get("raw_rows", {}) or {}
            lut, ff, bram, dsp = u.get("lut"), u.get("ff"), u.get("bram36_equiv"), u.get("dsp")
            resource_rows.append({
                "config_id": cfg, "version": ver, "exp": exp, "prefetch": j.get("prefetch", 1),
                "cross": j.get("cross", 1), "part": part, "period_ns": period,
                "strategy": j.get("strategy") or run_info.get("strategy", "default"), "stage": st,
                "lut": lut, "lut_logic": u.get("lut_logic"), "lut_memory": u.get("lut_memory"),
                "lutram": u.get("lutram"), "lut_srl": u.get("lut_srl"),
                "ff": ff, "latch": u.get("latch"), "bram36_equiv": bram,
                "bram36": u.get("bram36"), "bram18": u.get("bram18"), "dsp": dsp,
                "ram32m": raw.get("RAM32M", "N/A"), "iob": u.get("iob"),
                "bufgctrl": u.get("bufgctrl"), "f7": u.get("f7"), "f8": u.get("f8"),
                "slice": raw.get("Slice", "N/A"),
                "rom_init_rows": rom.get("rom_init_rows", "N/A"),
                "rom_init_nonzero": rom.get("rom_init_nonzero", "N/A"),
                "over_budget_lut": (lut is not None and lut > 20800),
                "over_budget_ff": (ff is not None and ff > 41600),
                "over_budget_bram": (bram is not None and bram > 50),
                "over_budget_dsp": (dsp is not None and dsp > 90),
                "budget_lut": 20800, "budget_ff": 41600,
                "budget_bram36_equiv": 50, "budget_dsp": 90,
                "notes": ("DSP expected 80=64 array+16 VPU; " +
                          ("ROM retained" if rom.get("rom_init_nonzero", 0) else "ROM init N/A")),
            })
        # Route endpoint tables.
        ea = j.get("endpoint_analysis", {}) or {}
        meta_p = dest / "route_fail_endpoint_meta.txt"
        meta = {}
        if meta_p.exists():
            for ln in meta_p.read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in ln:
                    k, v = ln.split("=", 1)
                    meta[k.strip()] = v.strip()
        hd_clk = meta.get("hd_clk_src")
        if not hd_clk:
            dc = dest / "route_design_checks.txt"
            if dc.exists():
                for ln in dc.read_text(encoding="utf-8", errors="replace").splitlines():
                    if ln.startswith("hd_clk_src="):
                        hd_clk = ln.split("=", 1)[1].strip()
                        break
        endpoint_summary.append({
            "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
            "endpoint_rows": ea.get("rows"), "unique_endpoints": ea.get("unique_endpoints"),
            "meta_rows": ea.get("meta_rows"), "summary_setup_fail": ea.get("summary_setup_fail"),
            "count_reconcile": ea.get("count_reconcile"),
            "summary_wns_ns": ea.get("summary_wns_ns"),
            "min_endpoint_slack_ns": ea.get("min_endpoint_slack_ns"),
            "wns_reconcile": ea.get("wns_reconcile"),
            "summary_tns_ns": ea.get("summary_tns_ns"),
            "sum_endpoint_slack_ns": ea.get("sum_endpoint_slack_ns"),
            "tns_reconcile": ea.get("tns_reconcile"),
            "hd_clk_src": hd_clk or "N/A",
            "export_error": meta.get("export_error", ea.get("meta_export_error", "N/A")),
            "raw_csv": (dest / "route_fail_endpoints.csv").relative_to(ROOT).as_posix(),
            "classified_csv": (dest / "route_fail_endpoints_classified.csv").relative_to(ROOT).as_posix(),
            "analysis_txt": (dest / "route_endpoint_analysis.txt").relative_to(ROOT).as_posix(),
        })
        for dim in ("endpoint_classes", "source_classes"):
            for cls, v in sorted((ea.get(dim) or {}).items()):
                endpoint_classes.append({
                    "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
                    "dimension": "endpoint" if dim == "endpoint_classes" else "source",
                    "class": cls, "count": v.get("count"), "min_slack_ns": v.get("min_slack_ns"),
                    "sample_endpoints": ";".join(v.get("sample", [])[:5]),
                })
        classified = dest / "route_fail_endpoints_classified.csv"
        if classified.exists():
            groups = {}
            with classified.open(encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    reason = r.get("missing_property_reason", "")
                    extra_note = ("logic_delay_ns/route_delay_ns split is not in the compact negative-endpoint export; "
                                  "worst-path split is in worst_paths36.csv route_paths_max.rpt and directed reports; "
                                  "output_delay_ns N/A means internal endpoint")
                    if extra_note not in reason:
                        reason = (reason + "; " if reason else "") + extra_note
                    endpoint_detail_rows.append({
                        **r,
                        "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
                        "logic_delay_ns": r.get("logic_delay_ns", "N/A"),
                        "route_delay_ns": r.get("route_delay_ns", "N/A"),
                        "missing_property_reason": reason,
                    })
                    key = (r.get("endpoint_class", ""), r.get("source_class", ""))
                    sl = float(r.get("slack_ns", 0.0))
                    g = groups.setdefault(key, {"count": 0, "min_slack_ns": sl, "samples": []})
                    g["count"] += 1
                    g["min_slack_ns"] = min(g["min_slack_ns"], sl)
                    if len(g["samples"]) < 5:
                        g["samples"].append(r.get("endpoint_pin", ""))
            for (ec, sc), g in sorted(groups.items()):
                endpoint_groups.append({
                    "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
                    "endpoint_class": ec, "source_class": sc, "count": g["count"],
                    "min_slack_ns": g["min_slack_ns"],
                    "sample_endpoints": ";".join(g["samples"]),
                })
        # Directed path reports: first (worst) path per report.
        for rp in sorted(dest.glob("route_directed_*.rpt")):
            txt = rp.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"Slack\s*\(([^)]+)\)\s*:\s*(-?\d+(?:\.\d+)?)\s*ns", txt)
            srcm = re.search(r"Source:\s+(\S+)", txt)
            dstm = re.search(r"Destination:\s+(\S+)", txt)
            if m or "NO_MATCHING" in txt:
                directed_rows.append({
                    "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
                    "report": rp.name, "status": m.group(1) if m else "NO_MATCHING",
                    "worst_slack_ns": m.group(2) if m else "N/A",
                    "source": srcm.group(1) if srcm else "N/A",
                    "destination": dstm.group(1) if dstm else "N/A",
                    "raw_report": rp.relative_to(ROOT).as_posix(),
                })
        # Warnings: DRC rules and tool warnings from vivado log.
        for rule, sev in sorted((route_st.get("drc", {}).get("drc_severity", {}) or {}).items()):
            count = route_st.get("drc", {}).get("drc_rules", {}).get(rule, 0)
            warning_rows.append({
                "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
                "source": "route_drc.rpt", "stage": "route", "code": rule, "severity": sev,
                "count": count, "category": "drc_nonblocking_warning",
                "example": "see raw route_drc.rpt",
            })
        logp = dest / "vivado.log"
        if logp.exists():
            ltxt = logp.read_text(encoding="utf-8", errors="replace")
            wc = Counter(re.findall(r"WARNING: \[([^\]]+)\]", ltxt))
            for code, cnt in sorted(wc.items()):
                warning_rows.append({
                    "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
                    "source": "vivado.log", "stage": "tool", "code": code,
                    "severity": "Warning", "count": cnt,
                    "category": "tool_warning",
                    "example": "see raw vivado.log",
                })
        # Acceptance row.
        route_completed = j.get("route_completed")
        route_complete = j.get("route_complete")
        route_timing_met = j.get("route_timing_met")
        check_ok = j.get("route_check_clean")
        drc_blocking = j.get("route_drc_blocking")
        async_info = parse_async(dest / "route_timing.rpt")
        setup_pass = bool(rt.get("wns_ns") is not None and rt.get("wns_ns") >= 0
                          and rt.get("tns_ns") == 0 and rt.get("setup_fail") == 0)
        hold_pass = bool(rt.get("whs_ns") is not None and rt.get("whs_ns") >= 0
                         and rt.get("ths_ns") == 0 and rt.get("hold_fail") == 0)
        pw_pass = bool(rt.get("wpws_ns") is not None and rt.get("wpws_ns") >= 0
                       and rt.get("tpws_ns") == 0 and rt.get("pw_fail") == 0)
        async_pass = (async_info["async_fail_endpoints"] == "0" and
                      async_info["hold_async_fail_endpoints"] == "0" and
                      async_info["async_wns_ns"] != "N/A" and
                      float(async_info["async_wns_ns"]) >= 0 and
                      float(async_info["hold_async_wns_ns"]) >= 0)
        routing_errors = rs.get("routing_errors", "N/A")
        accept = bool(route_completed and route_complete and routing_errors == 0
                      and drc_blocking == 0 and check_ok and setup_pass and hold_pass
                      and pw_pass and async_pass and route_timing_met)
        reasons = []
        if not route_completed:
            reasons.append(f"route stage not OK ({j.get('stage_status_raw', {}).get('route')})")
        if not route_complete:
            reasons.append("route incomplete/routing errors")
        if drc_blocking != 0:
            reasons.append(f"blocking DRC {drc_blocking}")
        if not check_ok:
            reasons.append("check_timing issues: " + ";".join(j.get("route_check_issues", [])))
        if not setup_pass:
            reasons.append(f"setup WNS={rt.get('wns_ns')} TNS={rt.get('tns_ns')} fail={rt.get('setup_fail')}")
        if not hold_pass:
            reasons.append(f"hold WHS={rt.get('whs_ns')} THS={rt.get('ths_ns')} fail={rt.get('hold_fail')}")
        if not pw_pass:
            reasons.append("pulse width fail")
        if not async_pass:
            reasons.append("async recovery/removal check not proven pass")
        if not route_timing_met:
            reasons.append("Vivado route_timing_met false")
        accept_rows.append({
            "config_id": cfg, "version": ver, "exp": exp, "period_ns": period,
            "strategy": j.get("strategy") or run_info.get("strategy", "default"),
            "route_completed": route_completed, "route_complete": route_complete,
            "routing_errors": routing_errors, "blocking_drc": drc_blocking,
            "check_timing_clean": check_ok, "constraint_coverage_ok": rt.get("unconstrained_table_rows") == 0,
            "setup_pass": setup_pass, "hold_pass": hold_pass, "pulse_width_pass": pw_pass,
            "async_recovery_removal_pass": async_pass,
            "async_wns_ns": async_info["async_wns_ns"], "async_tns_ns": async_info["async_tns_ns"],
            "async_fail_endpoints": async_info["async_fail_endpoints"],
            "async_total_endpoints": async_info["async_total_endpoints"],
            "hold_async_wns_ns": async_info["hold_async_wns_ns"],
            "post_route_ooc_pass": accept,
            "wns_ns": rt.get("wns_ns"), "tns_ns": rt.get("tns_ns"),
            "setup_fail_endpoints": rt.get("setup_fail"),
            "whs_ns": rt.get("whs_ns"), "ths_ns": rt.get("ths_ns"),
            "hold_fail_endpoints": rt.get("hold_fail"),
            "reasons": "; ".join(reasons) if reasons else "pass",
            "report_dir": dest.relative_to(ROOT).as_posix(),
        })
    write_csv("run_index.csv", [
        "config_id", "version", "exp", "prefetch", "cross", "part", "period_ns", "strategy",
        "source", "build_id", "tool_rc", "total_duration_s", "stage_durations_s", "stage_status",
        "route_dcp_sha256", "route_dcp_path", "report_dir", "run_log", "sources", "notes"], run_rows)
    write_csv("worst_paths36.csv", [
        "config_id", "version", "exp", "period_ns", "stage", "path_type", "slack_ns",
        "startpoint", "endpoint", "logic_levels", "data_path_delay_ns", "logic_delay_ns",
        "route_delay_ns", "report_path"], worst_rows)
    write_csv("directed_paths36.csv", [
        "config_id", "version", "exp", "period_ns", "report", "status", "worst_slack_ns",
        "source", "destination", "raw_report"], directed_rows)
    write_csv("resources36.csv", [
        "config_id", "version", "exp", "prefetch", "cross", "part", "period_ns", "strategy",
        "stage", "lut", "lut_logic", "lut_memory", "lutram", "lut_srl", "ff", "latch",
        "bram36_equiv", "bram36", "bram18", "dsp", "ram32m", "iob", "bufgctrl", "f7", "f8",
        "slice", "rom_init_rows", "rom_init_nonzero", "budget_lut", "budget_ff",
        "budget_bram36_equiv", "budget_dsp", "over_budget_lut", "over_budget_ff",
        "over_budget_bram", "over_budget_dsp", "notes"], resource_rows)
    write_csv("warnings36.csv", [
        "config_id", "version", "exp", "period_ns", "source", "stage", "code", "severity",
        "count", "category", "example"], warning_rows)
    write_csv("physical_acceptance.csv", [
        "config_id", "version", "exp", "period_ns", "strategy", "route_completed", "route_complete",
        "routing_errors", "blocking_drc", "check_timing_clean", "constraint_coverage_ok",
        "setup_pass", "hold_pass", "pulse_width_pass", "async_recovery_removal_pass",
        "async_wns_ns", "async_tns_ns", "async_fail_endpoints", "async_total_endpoints",
        "hold_async_wns_ns", "post_route_ooc_pass", "wns_ns", "tns_ns",
        "setup_fail_endpoints", "whs_ns", "ths_ns", "hold_fail_endpoints",
        "reasons", "report_dir"], accept_rows)
    write_csv("endpoint_summary36.csv", [
        "config_id", "version", "exp", "period_ns", "endpoint_rows", "unique_endpoints",
        "meta_rows", "summary_setup_fail", "count_reconcile", "summary_wns_ns",
        "min_endpoint_slack_ns", "wns_reconcile", "summary_tns_ns", "sum_endpoint_slack_ns",
        "tns_reconcile", "hd_clk_src", "export_error", "raw_csv", "classified_csv",
        "analysis_txt"], endpoint_summary)
    write_csv("endpoint_classes36.csv", [
        "config_id", "version", "exp", "period_ns", "dimension", "class", "count",
        "min_slack_ns", "sample_endpoints"], endpoint_classes)
    write_csv("endpoint_groups36.csv", [
        "config_id", "version", "exp", "period_ns", "endpoint_class", "source_class",
        "count", "min_slack_ns", "sample_endpoints"], endpoint_groups)
    write_csv("endpoint_details36.csv", [
        "config_id", "version", "exp", "period_ns", "endpoint_pin", "startpoint_pin",
        "slack_ns", "slack_display_ns", "requirement_ns", "logic_levels",
        "data_path_delay_ns", "logic_delay_ns", "route_delay_ns", "path_group",
        "endpoint_class", "source_class",
        "output_delay_ns", "clock_skew_ns", "missing_property_reason"], endpoint_detail_rows)
    print(f"configs={len(sums)}")


if __name__ == "__main__":
    main()
