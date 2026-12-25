#!/usr/bin/env python3
"""Build Phase-3.6.1 CSV reports from raw evidence in this package.

Usage: python scripts/build_reports361.py [--root .]
No timing signoff is performed here; all numbers come from included raw reports.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def parse_float(s: str):
    try:
        return float(s)
    except Exception:
        return None


def parse_util(folder: Path) -> dict:
    txt = read_text(folder / "route_util.rpt")
    vals = {}
    for ln in txt.splitlines():
        m = re.match(r"^\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|", ln)
        if m:
            k, v = m.group(1).strip(), int(m.group(2))
            vals.setdefault(k, v)
    rvals = {}
    ram_p = folder / "route_ram.rpt"
    if ram_p.exists():
        ram_txt = read_text(ram_p)
        for ln in ram_txt.splitlines():
            m = re.match(r"^\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|", ln)
            if m:
                rvals.setdefault(m.group(1).strip(), int(m.group(2)))
    out = {
        "lut_total": vals.get("Slice LUTs"),
        "lut_logic": vals.get("LUT as Logic"),
        "lut_memory": vals.get("LUT as Memory"),
        "lutram": vals.get("LUT as Distributed RAM"),
        "srl": vals.get("LUT as Shift Register"),
        "ff_total": vals.get("Slice Registers"),
        "ff_flipflop": vals.get("Register as Flip Flop"),
        "ff_latch": vals.get("Register as Latch"),
        "f7": vals.get("F7 Muxes"),
        "f8": vals.get("F8 Muxes"),
        "bram36_equiv": vals.get("Block RAM Tile"),
        "ramb36e1": rvals.get("RAMB36E1", vals.get("RAMB36/FIFO*")),
        "ram32m": rvals.get("RAM32M"),
        "dsp": vals.get("DSPs"),
    }
    if out["bram36_equiv"] is not None:
        out["bram36_margin"] = 50 - out["bram36_equiv"]
    else:
        out["bram36_margin"] = None
    if out["lut_total"] is not None:
        out["lut_margin"] = 20800 - out["lut_total"]
    else:
        out["lut_margin"] = None
    if out["ff_total"] is not None:
        out["ff_margin"] = 41600 - out["ff_total"]
    else:
        out["ff_margin"] = None
    if out["dsp"] is not None:
        out["dsp_margin"] = 90 - out["dsp"]
    else:
        out["dsp_margin"] = None
    return out


def parse_drc(folder: Path) -> dict:
    txt = read_text(folder / "route_drc.rpt")
    m = re.search(r"Violations found:\s*(\d+)", txt)
    total = int(m.group(1)) if m else None
    rules = []
    warn = err = crit = 0
    for ln in txt.splitlines():
        m = re.match(r"^\|\s*([A-Za-z0-9-]+)\s*\|\s*([^|]+?)\s*\|\s*[^|]*\|\s*(\d+)\s*\|", ln)
        if not m:
            continue
        rule, sev, n = m.group(1), m.group(2).strip(), int(m.group(3))
        if sev == "Warning":
            warn += n
        elif sev == "Critical Warning":
            crit += n
        elif sev == "Error":
            err += n
        rules.append(f"{rule}({sev}):{n}")
    return {
        "drc_total": total,
        "drc_final_status_count": total,
        "drc_warnings": warn,
        "drc_errors": err,
        "drc_critical_warnings": crit,
        "drc_blocking": err + crit,
        "drc_rules": ";".join(rules),
    }


def parse_check(folder: Path) -> dict:
    txt = read_text(folder / "route_check.rpt")
    nums = [int(x) for x in re.findall(r"There are (\d+) ", txt)]
    nonzero = sum(1 for x in nums if x != 0)
    total = sum(nums)
    m = re.search(r"checking unconstrained_internal_endpoints\s*\n-+\s*\n There are (\d+) pins that are not constrained for maximum delay\.", txt)
    uncon = int(m.group(1)) if m else None
    return {
        "route_check_nonzero_total": total,
        "route_check_nonzero_items": nonzero,
        "route_check_item_count": len(nums),
        "unconstrained_internal_endpoints": uncon,
    }


def parse_clocks(folder: Path) -> dict:
    txt = read_text(folder / "route_clocks.rpt")
    clocks = re.findall(r"(?m)^(clk)\s+([0-9.]+)\s+\{[^}]+\}\s+P\s+\{clk\}\s*$", txt)
    return {
        "clock_count": len(clocks),
        "clock_period_ns": clocks[0][1] if clocks else None,
    }


def parse_exceptions(folder: Path) -> dict:
    p = folder / "route_exceptions.rpt"
    if not p.exists():
        return {"exception_count": "", "exception_lines": "report not exported in frozen old branch"}
    txt = read_text(p)
    if "Exceptions Report" in txt:
        after = txt.split("Exceptions Report", 1)[1]
    else:
        after = ""
    lines = [ln.strip() for ln in after.splitlines() if ln.strip()]
    return {"exception_count": len(lines), "exception_lines": " | ".join(lines)}


def parse_async(folder: Path) -> dict:
    txt = read_text(folder / "route_timing.rpt")
    m = re.search(r"(?m)^\*\*async_default\*\*\s+\S+\s+\S+\s+(.+?)\s*$", txt)
    if not m:
        return {}
    toks = m.group(1).split()
    if len(toks) < 8:
        return {}
    vals = toks[:8]
    return {
        "async_wns_ns": float(vals[0]),
        "async_tns_ns": float(vals[1]),
        "async_setup_fail": int(vals[2]),
        "async_setup_total": int(vals[3]),
        "async_whs_ns": float(vals[4]),
        "async_ths_ns": float(vals[5]),
        "async_hold_fail": int(vals[6]),
        "async_hold_total": int(vals[7]),
    }


def parse_directed(folder: Path) -> dict:
    out = {}
    for p in sorted(folder.glob("route_directed_*.rpt")):
        name = p.stem.replace("route_directed_", "")
        txt = read_text(p)
        if "NO_MATCHING" in txt:
            out[f"directed_{name}"] = None
            continue
        m = re.search(r"Slack \((MET|VIOLATED)\)\s*:\s*([-0-9.]+)ns", txt)
        if m:
            out[f"directed_{name}"] = float(m.group(2))
    return out


def parse_detailed_paths(report_path: Path) -> list[dict]:
    txt = read_text(report_path)
    matches = list(re.finditer(r"(?m)^Slack \((MET|VIOLATED)\)\s*:\s*([-0-9.]+)ns", txt))
    out = []
    for i, m in enumerate(matches):
        block = txt[m.start(): matches[i + 1].start() if i + 1 < len(matches) else len(txt)]
        src = re.search(r"(?m)^\s*Source:\s+(\S+)", block)
        dst = re.search(r"(?m)^\s*Destination:\s+(\S+)", block)
        req = re.search(r"Requirement:\s+([0-9.]+)ns", block)
        lvl = re.search(r"Logic Levels:\s+(\d+)", block)
        dly = re.search(
            r"Data Path Delay:\s+([0-9.]+)ns\s+\(logic\s+([0-9.]+)ns\s+\(([0-9.]+)%\)\s+route\s+([0-9.]+)ns\s+\(([0-9.]+)%\)\)",
            block,
        )
        ptype = re.search(r"Path Type:\s+(.+)", block)
        pg = re.search(r"Path Group:\s+(\S+)", block)
        nets = re.findall(
            r"net \(fo=(\d+), (routed|unset)\)\s+[-0-9.]+\s+[-0-9.]+\s+(\S+)", block
        )
        routed = [(int(fo), nm) for fo, st, nm in nets if st == "routed"]
        first_net_fo, first_net_name = (routed[0] if routed else (None, ""))
        max_net = max(routed, key=lambda x: x[0]) if routed else (None, "")
        out.append({
            "slack_ns": float(m.group(2)),
            "slack_status": m.group(1),
            "startpoint_pin": src.group(1) if src else "",
            "endpoint_pin": dst.group(1) if dst else "",
            "requirement_ns": float(req.group(1)) if req else None,
            "logic_levels": int(lvl.group(1)) if lvl else None,
            "data_path_delay_ns": float(dly.group(1)) if dly else None,
            "logic_delay_ns": float(dly.group(2)) if dly else None,
            "logic_percent": float(dly.group(3)) if dly else None,
            "route_delay_ns": float(dly.group(4)) if dly else None,
            "route_percent": float(dly.group(5)) if dly else None,
            "path_type": ptype.group(1).strip() if ptype else "",
            "path_group": pg.group(1) if pg else "",
            "source_net_name": first_net_name,
            "source_net_fanout": first_net_fo,
            "max_path_net_name": max_net[1],
            "max_path_net_fanout": max_net[0],
        })
    return out


def endpoint_category(source: str, dest: str) -> tuple[str, str]:
    s = source.split("/C")[0]
    if dest.startswith("sram_addr"):
        ecat = "sram_addr_output"
    elif dest.startswith("sram_en"):
        ecat = "sram_en_output"
    elif dest.startswith("sram_wdata"):
        ecat = "sram_wdata_output"
    elif "/u_vpu/" in dest:
        ecat = "vpu_dsp_input"
    elif "/u_array/" in dest:
        ecat = "array_pe_accum"
    else:
        ecat = "other"
    if "pending_row_reg" in s:
        scat = "backend_pending_row_high_fanout"
    elif "fifo_f_reg[3]" in s:
        scat = "backend_fifo_f_to_sram"
    elif "fifo_f_reg[7]" in s:
        scat = "backend_fifo_f7_to_sram"
    elif "cur_kind_reg" in s:
        scat = "loader_kind_to_sram_en"
    elif "FSM_sequential_state_reg" in s:
        scat = "core_fsm_to_array"
    elif "d_rescale_issued_reg" in s:
        scat = "backend_rescale_issued"
    elif "a_arr_reg" in s:
        scat = "backend_a_arr"
    else:
        scat = "other"
    return scat, ecat


def slack_bucket(x: float) -> str:
    if x < 0:
        return "fail_lt_0"
    if x < 0.05:
        return "near_0_to_0.05"
    if x < 0.10:
        return "near_0.05_to_0.10"
    return "ge_0.10"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    scripts = root / "scripts"
    sys.path.insert(0, str(scripts))
    import audit361  # type: ignore

    reports = root / "reports"
    reports.mkdir(exist_ok=True)

    def rel(p: Path) -> str:
        return p.resolve().relative_to(root).as_posix()

    def rel_exists(p: Path) -> str:
        if not p.exists():
            raise FileNotFoundError(f"missing referenced evidence: {p}")
        return rel(p)

    # ---------------- state metrics ----------------
    states = [
        # state_id, run_id, version, exp, report folder, log folder, evidence_kind
        ("old_branch_route", "OLD_BRANCH_P36", "V4-RH", "0", root / "runs/old_branch_physopt_post_place",
         root / "runs/old_branch_physopt_post_place/vivado.log", "phase36_old_branch_non_dcp_evidence"),
        ("A_before", "A_V4-RH_lut10_route_physopt_default", "V4-RH", "0",
         root / "runs/A_V4-RH_lut10_route_physopt_default/before", None, "fresh_reopen_before"),
        ("A_result", "A_V4-RH_lut10_route_physopt_default", "V4-RH", "0",
         root / "runs/reopen_A_result", root / "runs/A_V4-RH_lut10_route_physopt_default/vivado.log",
         "fresh_process_reopen_result"),
        ("REPLAY_A_before", "REPLAY_A_V4-RH_lut10_route_physopt_default", "V4-RH", "0",
         root / "runs/REPLAY_A_V4-RH_lut10_route_physopt_default/before", None, "fresh_reopen_before"),
        ("REPLAY_A_result", "REPLAY_A_V4-RH_lut10_route_physopt_default", "V4-RH", "0",
         root / "runs/reopen_REPLAY_A_result",
         root / "runs/REPLAY_A_V4-RH_lut10_route_physopt_default/vivado.log",
         "fresh_process_reopen_result"),
        ("E_before", "E_V3_lut10_route_physopt_default", "V3", "0",
         root / "runs/E_V3_lut10_route_physopt_default/before", None, "fresh_reopen_before"),
        ("E_result", "E_V3_lut10_route_physopt_default", "V3", "0",
         root / "runs/reopen_E_result", root / "runs/E_V3_lut10_route_physopt_default/vivado.log",
         "fresh_process_reopen_result"),
        ("F_before", "F_V4-RH_base2_10ns_route_physopt_default", "V4-RH", "1",
         root / "runs/F_V4-RH_base2_10ns_route_physopt_default/before", None, "fresh_reopen_before"),
        ("F_result", "F_V4-RH_base2_10ns_route_physopt_default", "V4-RH", "1",
         root / "runs/reopen_F_result", root / "runs/F_V4-RH_base2_10ns_route_physopt_default/vivado.log",
         "fresh_process_reopen_result"),
    ]
    metrics = []
    metric_by_state = {}
    for sid, run_id, ver, exp, folder, logp, kind in states:
        a = audit361.audit(folder, str(logp) if logp and logp.exists() else None)
        row = {
            "state_id": sid, "run_id": run_id, "version": ver, "exp": exp,
            "report_dir": rel_exists(folder),
            "log_path": rel_exists(logp) if logp and logp.exists() else "",
            "evidence_kind": kind,
        }
        row.update(a)
        row.update(parse_util(folder))
        drc = parse_drc(folder)
        chk = parse_check(folder)
        clk = parse_clocks(folder)
        exc = parse_exceptions(folder)
        asy = parse_async(folder)
        dirs = parse_directed(folder)
        row.update(drc)
        row.update(chk)
        row.update(clk)
        row.update(exc)
        row.update(asy)
        for name in ("sram_outputs", "sram_addr", "sram_en", "sram_wdata", "sram_wr_mode",
                     "h_fifo", "h_head_out", "loader_addr", "loader_out", "top_inputs"):
            key = f"directed_{name}"
            val = dirs.get(key)
            outname = {
                "sram_outputs": "sram_outputs_min_slack_ns",
                "sram_addr": "sram_addr_min_slack_ns",
                "sram_en": "sram_en_min_slack_ns",
                "sram_wdata": "sram_wdata_min_slack_ns",
                "sram_wr_mode": "sram_wr_mode_min_slack_ns",
                "h_fifo": "h_fifo_min_slack_ns",
                "h_head_out": "h_head_out_min_slack_ns",
                "loader_addr": "loader_addr_min_slack_ns",
                "loader_out": "loader_out_min_slack_ns",
                "top_inputs": "top_inputs_min_slack_ns",
            }[name]
            row[outname] = "" if val is None else val
        metrics.append(row)
        metric_by_state[sid] = row
    metric_cols = list(metrics[0].keys())
    for row in metrics:
        for k in metric_cols:
            row.setdefault(k, "")
    with (reports / "metrics361.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=metric_cols)
        w.writeheader()
        w.writerows(metrics)

    # ---------------- endpoints ----------------
    endpoint_rows = []
    endpoint_groups = [
        ("old_branch_route", "OLD_BRANCH_P36", "old_branch_route",
         root / "runs/old_branch_physopt_post_place/route_fail_endpoints.csv",
         root / "runs/old_branch_physopt_post_place/route_paths_max.rpt",
         "old_branch_fail_endpoint", False),
        ("A_result", "A_V4-RH_lut10_route_physopt_default", "A_result",
         root / "runs/reopen_A_result/route_near_endpoints_max.csv",
         root / "runs/reopen_A_result/route_paths_near_max.rpt", "reopen_setup_near", True),
        ("REPLAY_A_result", "REPLAY_A_V4-RH_lut10_route_physopt_default", "REPLAY_A_result",
         root / "runs/reopen_REPLAY_A_result/route_near_endpoints_max.csv",
         root / "runs/reopen_REPLAY_A_result/route_paths_near_max.rpt", "reopen_setup_near", True),
        ("E_result", "E_V3_lut10_route_physopt_default", "E_result",
         root / "runs/reopen_E_result/route_near_endpoints_max.csv",
         root / "runs/reopen_E_result/route_paths_near_max.rpt", "reopen_setup_near", True),
        ("F_result", "F_V4-RH_base2_10ns_route_physopt_default", "F_result",
         root / "runs/reopen_F_result/route_near_endpoints_max.csv",
         root / "runs/reopen_F_result/route_paths_near_max.rpt", "reopen_setup_near", True),
    ]
    for state_id, run_id, exp_label, csv_path, detail_path, source_kind, use_detail_all in endpoint_groups:
        csv_rows = list(csv.DictReader(csv_path.open(encoding="utf-8-sig", newline="")))
        detail = parse_detailed_paths(detail_path)
        # For old branch, route_paths_max only top-50; match by endpoint.
        if detail:
            dmatch = {(d["endpoint_pin"], d["startpoint_pin"]): d for d in detail}
        else:
            dmatch = {}
        for rank, r in enumerate(csv_rows, 1):
            ep = r["endpoint_pin"]
            sp = r["startpoint_pin"]
            slack = float(r["slack_ns"])
            d = dmatch.get((ep, sp))
            if d is None and detail_path.name == "route_paths_max.rpt":
                # fallback endpoint-only match for old branch detailed report
                for cand in detail:
                    if cand["endpoint_pin"] == ep and cand["startpoint_pin"] == sp:
                        d = cand
                        break
            src_cat, ep_cat = endpoint_category(sp, ep)
            row = {
                "group_id": exp_label,
                "state_id": state_id,
                "run_id": run_id,
                "check_type": "setup_max",
                "slack_bucket": slack_bucket(slack),
                "endpoint_pin": ep,
                "endpoint_category": ep_cat,
                "startpoint_pin": sp,
                "source_category": src_cat,
                "slack_ns": f"{slack:.6f}",
                "slack_display_ns": r.get("slack_display_ns", ""),
                "requirement_ns": r.get("requirement_ns", ""),
                "logic_levels": r.get("logic_levels", ""),
                "data_path_delay_ns": r.get("data_path_delay_ns", ""),
                "logic_delay_ns": f"{d['logic_delay_ns']:.3f}" if d and d["logic_delay_ns"] is not None else "",
                "route_delay_ns": f"{d['route_delay_ns']:.3f}" if d and d["route_delay_ns"] is not None else "",
                "logic_percent": f"{d['logic_percent']:.3f}" if d and d["logic_percent"] is not None else "",
                "route_percent": f"{d['route_percent']:.3f}" if d and d["route_percent"] is not None else "",
                "source_net_name": d["source_net_name"] if d else "",
                "source_net_fanout": d["source_net_fanout"] if d and d["source_net_fanout"] is not None else "",
                "max_path_net_name": d["max_path_net_name"] if d else "",
                "max_path_net_fanout": d["max_path_net_fanout"] if d and d["max_path_net_fanout"] is not None else "",
                "raw_endpoint_csv": rel_exists(csv_path),
                "raw_detailed_report": rel_exists(detail_path),
                "source_kind": source_kind,
                "detail_matched": "yes" if d else "no",
            }
            endpoint_rows.append(row)
    endpoint_cols = list(endpoint_rows[0].keys())
    with (reports / "endpoints361.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=endpoint_cols)
        w.writeheader()
        w.writerows(endpoint_rows)

    # ---------------- tracked paths ----------------
    tracked_rows = []

    def add_track(state_id, run_id, group, rank, d, report_path, note):
        tracked_rows.append({
            "state_id": state_id, "run_id": run_id, "tracking_group": group, "rank": rank,
            "source_pin": d["startpoint_pin"], "destination_pin": d["endpoint_pin"],
            "slack_ns": f"{d['slack_ns']:.3f}", "logic_levels": d["logic_levels"] if d["logic_levels"] is not None else "",
            "data_path_delay_ns": f"{d['data_path_delay_ns']:.3f}" if d["data_path_delay_ns"] is not None else "",
            "logic_delay_ns": f"{d['logic_delay_ns']:.3f}" if d["logic_delay_ns"] is not None else "",
            "route_delay_ns": f"{d['route_delay_ns']:.3f}" if d["route_delay_ns"] is not None else "",
            "route_percent": f"{d['route_percent']:.3f}" if d["route_percent"] is not None else "",
            "source_net_name": d["source_net_name"], "source_net_fanout": d["source_net_fanout"],
            "max_path_net_name": d["max_path_net_name"], "max_path_net_fanout": d["max_path_net_fanout"],
            "report_path": rel_exists(report_path), "note": note,
        })

    track_specs = [
        ("A_input", "A_V4-RH_lut10_route_physopt_default", "runs/supplement_A_input",
         "route_track_orig_worst_in.rpt", "orig_worst", "pending_row[0] -> g_mul[7] B[3]"),
        ("A_input", "A_V4-RH_lut10_route_physopt_default", "runs/supplement_A_input",
         "route_pending_row0_from_max.rpt", "orig_source_top10", "pending_row[0] source top 10"),
        ("A_result", "A_V4-RH_lut10_route_physopt_default", "runs/supplement_A_result",
         "route_track_orig_worst_out.rpt", "orig_worst", "transformed path tracked at original endpoints"),
        ("A_result", "A_V4-RH_lut10_route_physopt_default", "runs/supplement_A_result",
         "route_pending_row0_from_max.rpt", "orig_source_top10", "pending_row[0] source top 10 after A"),
        ("E_result", "E_V3_lut10_route_physopt_default", "runs/supplement_E_result",
         "route_track_orig_worst_out.rpt", "orig_worst", "original V3 worst tracked after E"),
        ("E_result", "E_V3_lut10_route_physopt_default", "runs/supplement_E_result",
         "route_fifo_f7_0_from_max.rpt", "orig_source_top10", "original fifo_f[7][0] source top 10"),
        ("F_input", "F_V4-RH_base2_10ns_route_physopt_default", "runs/supplement_F_input",
         "route_track_orig_worst_in.rpt", "orig_worst", "BASE2 original worst before F"),
        ("F_input", "F_V4-RH_base2_10ns_route_physopt_default", "runs/supplement_F_input",
         "route_d_rescale_from_max.rpt", "orig_source_top10", "d_rescale_issued_reg source top 10 before F"),
        ("F_result", "F_V4-RH_base2_10ns_route_physopt_default", "runs/supplement_F_result",
         "route_track_orig_worst_out.rpt", "orig_worst", "BASE2 original worst tracked after F"),
        ("F_result", "F_V4-RH_base2_10ns_route_physopt_default", "runs/supplement_F_result",
         "route_d_rescale_from_max.rpt", "orig_source_top10", "d_rescale_issued_reg source top 10 after F"),
    ]
    for state_id, run_id, folder_rel, fname, group, note in track_specs:
        p = root / folder_rel / fname
        det = parse_detailed_paths(p)
        if group == "orig_worst":
            det = det[:1]
        for i, d in enumerate(det, 1):
            add_track(state_id, run_id, group, i, d, p, note)
    # current global worst paths from reopened results (first path in route_paths_max.rpt)
    for state_id, run_id, folder_rel in [
        ("A_result", "A_V4-RH_lut10_route_physopt_default", "runs/reopen_A_result"),
        ("REPLAY_A_result", "REPLAY_A_V4-RH_lut10_route_physopt_default", "runs/reopen_REPLAY_A_result"),
        ("E_result", "E_V3_lut10_route_physopt_default", "runs/reopen_E_result"),
        ("F_result", "F_V4-RH_base2_10ns_route_physopt_default", "runs/reopen_F_result"),
    ]:
        p = root / folder_rel / "route_paths_max.rpt"
        det = parse_detailed_paths(p)[:1]
        for i, d in enumerate(det, 1):
            add_track(state_id, run_id, "current_global_worst", i, d, p, "first/worst path in reopened route_paths_max.rpt")
    # E input original worst from E before/route_paths_max.rpt (first path)
    p = root / "runs/E_V3_lut10_route_physopt_default/before/route_paths_max.rpt"
    det = parse_detailed_paths(p)[:1]
    if det:
        add_track("E_before", "E_V3_lut10_route_physopt_default", "orig_worst", 1, det[0], p,
                  "V3 before E: first/worst path in fresh before route_paths_max.rpt")
    # Old branch original worst path from its route_paths_max first block
    p = root / "runs/old_branch_physopt_post_place/route_paths_max.rpt"
    det = parse_detailed_paths(p)[:1]
    if det:
        add_track("old_branch_route", "OLD_BRANCH_P36", "current_global_worst", 1, det[0], p,
                  "old skipped branch route result worst path")
    tracked_cols = list(tracked_rows[0].keys())
    with (reports / "tracked_paths361.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=tracked_cols)
        w.writeheader()
        w.writerows(tracked_rows)

    # ---------------- DCP table ----------------
    dcp_rows = []
    dcp_index = list(csv.DictReader((root / "manifests/dcp_index.csv").open(encoding="utf-8-sig")))
    used_inputs = {
        "V4-RH_lut_10ns/route": "input to A and REPLAY_A; SHA unchanged before/after",
        "V3_lut_10ns/route": "input to E; SHA unchanged before/after",
        "V4-RH_base2_10ns/route": "input to F; SHA unchanged before/after",
    }
    for r in dcp_index:
        cfg, stage = r["config_id"], r["stage"]
        key = f"{cfg}/{stage}"
        ver = "V3" if cfg.startswith("V3") else "V4-RH"
        exp = "1" if "base2" in cfg else "0"
        note = used_inputs.get(key, "frozen Phase-3.6 input DCP; identity checked by runs/preflight/baseline_verify361.json")
        if stage in ("opt", "place", "route"):
            note += "; local read-only copy hash checked"
        dcp_rows.append({
            "dcp_id": f"input_{cfg}_{stage}",
            "version": ver, "exp": exp, "stage": stage, "role": "frozen_input",
            "source": "frozen_phase36_original",
            "source_relative_path": r["path"],
            "source_index": f"manifests/dcp_index.csv#{cfg}/{stage}",
            "size_bytes": r["size_bytes"], "sha256": r["sha256"],
            "retention": "local_only_excluded_from_zip; frozen original preserved",
            "package_included": "no",
            "notes": note,
        })
    preflight = json.loads(read_text(root / "runs/preflight/baseline_verify361.json"))
    res_info = {x["tag"]: x for x in preflight.get("result_dcps", [])}
    reopen_meta = {
        "A": json.loads(read_text(root / "runs/reopen_A_result/reopen_meta.json")),
        "REPLAY_A": json.loads(read_text(root / "runs/reopen_REPLAY_A_result/reopen_meta.json")),
        "E": json.loads(read_text(root / "runs/reopen_E_result/reopen_meta.json")),
        "F": json.loads(read_text(root / "runs/reopen_F_result/reopen_meta.json")),
    }
    out_notes = {
        "A": "PASS; phys_opt_design -directive Default transformed u_mul_i_32/u_mul_i_69 pair; reopened in fresh process",
        "REPLAY_A": "PASS; replay from same original input DCP; metrics identical to A; checkpoint binary SHA differs from A",
        "E": "FAIL; same strategy on V3 LUT; WNS -0.584 ns, 66 setup failing endpoints; reopened for failure evidence",
        "F": "PASS; same strategy on V4-RH BASE2; +2 LUT3 replicated cells netlist probe; reopened in fresh process",
    }
    for tag in ("A", "REPLAY_A", "E", "F"):
        info = res_info[tag]
        meta = reopen_meta[tag]
        if tag == "A":
            run_id = "A_V4-RH_lut10_route_physopt_default"; ver = "V4-RH"; exp = "0"
        elif tag == "REPLAY_A":
            run_id = "REPLAY_A_V4-RH_lut10_route_physopt_default"; ver = "V4-RH"; exp = "0"
        elif tag == "E":
            run_id = "E_V3_lut10_route_physopt_default"; ver = "V3"; exp = "0"
        else:
            run_id = "F_V4-RH_base2_10ns_route_physopt_default"; ver = "V4-RH"; exp = "1"
        dcp_rows.append({
            "dcp_id": f"result_{tag}",
            "version": ver, "exp": exp, "stage": "route_after_phys_opt_Default",
            "role": "trial_output",
            "source": "phase361_trial",
            "source_relative_path": meta["dcp"],
            "source_index": f"runs/reopen_{tag}_result/reopen_meta.json",
            "size_bytes": info["size"], "sha256": info["sha256"],
            "retention": "local_only_excluded_from_zip; retained on original host and reopened",
            "package_included": "no",
            "notes": out_notes[tag] + f"; run_id={run_id}",
        })
    old_dcps = [
        ("old_branch_post_place_physopt", "place_after_physopt_Default_SKIPPED", "13033036",
         "1d297cffbe0f82a6466aeaead5b75f2e940266a8ae7909aea66ea0828734a545",
         "runs/physical/V4-RH_lut_10ns_physopt_post_place/post_place_physopt.dcp",
         "old skipped branch checkpoint; no netlist change; not used as input"),
        ("old_branch_route_result", "route", "16113746",
         "2382386340ac3086d1a9bf2bb2ddde0c5689d2422c05663a92a7dd9200d1e058",
         "runs/physical/V4-RH_lut_10ns_physopt_post_place/route.dcp",
         "old skipped branch route result; WNS -0.055 ns FAIL; not used as input"),
    ]
    for did, stage, size, sha, rp, note in old_dcps:
        dcp_rows.append({
            "dcp_id": did, "version": "V4-RH", "exp": "0", "stage": stage,
            "role": "old_skipped_branch_evidence_not_used_as_input",
            "source": "frozen_phase36_old_branch",
            "source_relative_path": rp,
            "source_index": "runs/old_branch_physopt_post_place/branch_dcp_identity.txt",
            "size_bytes": size, "sha256": sha,
            "retention": "local_only_excluded_from_zip; frozen Phase-3.6 original",
            "package_included": "no", "notes": note,
        })
    dcp_cols = list(dcp_rows[0].keys())
    with (reports / "dcp361.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=dcp_cols)
        w.writeheader()
        w.writerows(dcp_rows)

    # ---------------- trials table ----------------
    trial_header = read_text(root / "manifests/trials_header.csv").strip("\ufeff\r\n").split(",")
    m = metric_by_state
    def f3(x):
        if x is None or x == "":
            return ""
        return f"{float(x):.3f}"
    def intv(x):
        if x is None or x == "":
            return ""
        return str(int(x))

    def make_row(run_id, branch, version, exp, build_id, input_stage, input_sha, source_kind,
                 command, command_status, change_status, change_evidence, timing_status,
                 state_id, sram_key, critical_from, critical_to, output_sha, report_dir, log_path, notes):
        s = m[state_id]
        return {
            "run_id": run_id, "branch": branch, "version": version, "exp": exp, "build_id": build_id,
            "period_ns": "10.000", "input_stage": input_stage, "input_sha256": input_sha,
            "source_kind": source_kind, "command": command, "command_status": command_status,
            "change_status": change_status, "change_evidence": change_evidence,
            "timing_status": timing_status,
            "wns_ns": f3(s["wns"]), "tns_ns": f3(s["tns"]), "setup_fail": intv(s["setup_fail"]),
            "whs_ns": f3(s["whs"]), "ths_ns": f3(s["ths"]), "hold_fail": intv(s["hold_fail"]),
            "wpws_ns": f3(s["wpws"]), "pulse_fail": intv(s["pulse_fail"]),
            "route_errors": intv(s["errors"]), "unconstrained": intv(s["unconstrained_internal_endpoints"]),
            "blocking_drc": intv(s["drc_blocking"]),
            "lut": intv(s["lut_total"]), "ff": intv(s["ff_total"]),
            "bram36": intv(s["bram36_equiv"]), "dsp": intv(s["dsp"]),
            "sram_min_slack_ns": f3(s.get(sram_key)) if s.get(sram_key) not in (None, "") else "",
            "critical_from": critical_from, "critical_to": critical_to,
            "output_sha256": output_sha,
            "report_dir": report_dir, "log_path": log_path, "notes": notes,
        }

    # critical paths from endpoint CSV first row (sorted worst) or old CSV
    def first_endpoint(csvp):
        rows = list(csv.DictReader(csvp.open(encoding="utf-8-sig", newline="")))
        return rows[0]["startpoint_pin"], rows[0]["endpoint_pin"]
    a_cf, a_ct = first_endpoint(root / "runs/reopen_A_result/route_near_endpoints_max.csv")
    e_cf, e_ct = first_endpoint(root / "runs/reopen_E_result/route_fail_endpoints.csv")
    f_cf, f_ct = first_endpoint(root / "runs/reopen_F_result/route_near_endpoints_max.csv")
    old_cf, old_ct = first_endpoint(root / "runs/old_branch_physopt_post_place/route_fail_endpoints.csv")

    trials = []
    trials.append(make_row(
        "OLD_BRANCH_P36", "OLD", "V4-RH", "0", "p36-joint-590ef4d17082", "place",
        "6ca9e52ca9f0535fadc0d30e1e8524cad2170f7b9a51387475246e45dc7f57df",
        "phase36_old_branch_post_place_physopt", "phys_opt_design -directive Default",
        "SKIPPED", "NO_CHANGE",
        "vivado.log lines 3728-3736: Command seen; Vivado_Tcl 4-383 WNS>=0.250 ns skipped all physical synthesis optimizations; 4-232 netlist was not modified; completed successfully",
        "FAIL", "old_branch_route", "sram_outputs_min_slack_ns", old_cf, old_ct,
        "2382386340ac3086d1a9bf2bb2ddde0c5689d2422c05663a92a7dd9200d1e058",
        "runs/old_branch_physopt_post_place", "runs/old_branch_physopt_post_place/vivado.log",
        "Prior Phase-3.6 branch evidence (not a new 3.6.1 trial): place WNS +0.509 ns triggered auto-skip; route result WNS -0.055 ns, 1 failing endpoint; failed to fix timing; deprecated as failed attempt; not used as A input"))
    trials.append(make_row(
        "A_V4-RH_lut10_route_physopt_default", "A", "V4-RH", "0", "p36-joint-590ef4d17082",
        "route", "16f8ec025f48d1d164f4b59a91ef8fbe6af7a7a1e991d3e0a97b929bbd882738",
        "local_input_route_dcp", "phys_opt_design -directive Default",
        "EXECUTED", "CHANGED",
        "Log lines 147-148,164: Physopt 32-710 logic transformation on g_mul[7].u_mul_i_32_comp; 32-735 optimization on u_mul_i_69_n_0; Summary WNS gain 0.118 ns, TNS gain 0.055 ns, Added 0, Removed 0, Optimized Cells/Nets 1, DontTouch 0, Iterations 1; probes show LUT5/LUT6 pair renamed _comp LUT6/_comp LUT5 at same SLICE_X53Y83/SLICE_X52Y83, net ROUTE unchanged",
        "PASS", "A_result", "sram_outputs_min_slack_ns", a_cf, a_ct,
        "94b279c6cdfd42ac5806228c206a85ff940a0aec6092034da55f9e47ef927e89",
        "runs/reopen_A_result", "runs/A_V4-RH_lut10_route_physopt_default/vivado.log",
        "First strict post-route 10 ns PASS; result DCP reopened in fresh process; WNS +0.063 ns 0 failing endpoints; original worst path improved -0.055 -> +0.654 ns; search stopped at A; SRAM outputs +0.615 ns unchanged from default; capacity margins LUT 5947/FF 17363/BRAM46/DSP10"))
    trials.append(make_row(
        "REPLAY_A_V4-RH_lut10_route_physopt_default", "REPLAY", "V4-RH", "0", "p36-joint-590ef4d17082",
        "route", "16f8ec025f48d1d164f4b59a91ef8fbe6af7a7a1e991d3e0a97b929bbd882738",
        "replay_from_original_input_route_dcp", "phys_opt_design -directive Default",
        "EXECUTED", "CHANGED",
        "Fresh process, same original input and command; log lines 148-149,165 show same transformation/summary as A (WNS gain 0.118, TNS gain 0.055, Optimized Cells/Nets 1, Added 0, Removed 0); reopened timing/resources/paths identical to A",
        "PASS", "REPLAY_A_result", "sram_outputs_min_slack_ns", a_cf, a_ct,
        "2b3d91525ed0b27f60724f74ce3fd22b55da5dc01b8c831103108d3bef35c748",
        "runs/reopen_REPLAY_A_result", "runs/REPLAY_A_V4-RH_lut10_route_physopt_default/vivado.log",
        "Replay consistent with A: all reported timing/resource/path values identical; result DCP binary SHA differs from A (94b2... vs 2b3d...) so byte difference alone is not used as change proof"))
    trials.append(make_row(
        "E_V3_lut10_route_physopt_default", "E", "V3", "0", "p35-ram-1d87c9ee66ac",
        "route", "da537fdcbc52a719140cfe920c19e1c1f750c387b7bfdeeef7f103bafc6b3cfd",
        "local_input_route_dcp", "phys_opt_design -directive Default",
        "EXECUTED", "CHANGED",
        "Log lines 143,161,165,183: WARNING Physopt 32-745 WNS below -0.5 ns; 32-735 improves out_f[0] and sram_addr[86]; Summary WNS gain 0.037 ns, TNS gain 0.633 ns, Optimized Cells/Nets 2, Added 0, Removed 0, Iterations 1; probes show cell/net changes in out_f/sram_addr cone",
        "FAIL", "E_result", "sram_outputs_min_slack_ns", e_cf, e_ct,
        "b656437c9f57902a92eda4edf2bbf6d02291170f39af34fccfe8ff3f8068c78c",
        "runs/reopen_E_result", "runs/E_V3_lut10_route_physopt_default/vivado.log",
        "Control E same strategy on V3 LUT fails: WNS -0.584 ns, TNS -12.595 ns, 66 setup failing endpoints (33 sram_addr, 8 sram_en, 18 VPU DSP, 7 array PE); endpoint slack sum -12.596 vs reported TNS -12.595 rounding 0.001 ns; physopt log final TNS -12.613 differs from reopened -12.595 by 0.018 ns; SRAM outputs -0.584 ns still FAIL (default was -0.621 ns, not worsened but not fixed)"))
    trials.append(make_row(
        "F_V4-RH_base2_10ns_route_physopt_default", "F", "V4-RH", "1", "p36-joint-590ef4d17082",
        "route", "ff336066f6a8f5045a7f5ba860a49e9a3c4bec2fe97e389f476f4a0e676556ec",
        "local_input_route_dcp", "phys_opt_design -directive Default",
        "EXECUTED", "CHANGED",
        "Log lines 148-149,166: Physopt 32-710 transform on g_mul[0].u_mul_i_84_comp; 32-735 on u_mul_i_104_n_0; tool Summary WNS gain 0.030 ns, TNS gain 0.022 ns, Added 0, Removed 0, Optimized Cells/Nets 1; netlist probe shows u_mul_i_84 LUT6 renamed _comp same site plus two new LUT3 replication cells u_mul_i_104_comp/_comp_1 (total primitive +2, LUT3 1575->1577), old LUT5 u_mul_i_104 retained with fanout 3->2",
        "PASS", "F_result", "sram_outputs_min_slack_ns", f_cf, f_ct,
        "88f44eb260e0498e0b5d4056c7257a23304ebf9c039f3fe5087bfd9cc94cf52b",
        "runs/reopen_F_result", "runs/F_V4-RH_base2_10ns_route_physopt_default/vivado.log",
        "Control F V4-RH BASE2 same strategy PASS: WNS +0.008 ns 0 failing endpoints; original worst improved -0.022 -> +0.168 ns; current worst a_arr_reg[1][7] -> g_mul[4].u_mul/lo_reg/A[5] +0.008 ns; SRAM outputs +0.367 ns unchanged from default; extra hardware cost vs BASE2 input: +2 LUT3, total LUT 15791->15793, FF/BRAM/DSP unchanged"))
    # NOT_RUN rows
    for branch, version, exp, stage, sha, cmd, report_note in [
        ("B", "V4-RH", "0", "route", "16f8ec025f48d1d164f4b59a91ef8fbe6af7a7a1e991d3e0a97b929bbd882738",
         "phys_opt_design -directive Explore", "A passed strict post-route acceptance, so B/C/D search stopped by rule"),
        ("C", "V4-RH", "0", "place", "7e576920109a7817bbc1b047fddd9702c4a46c959c2244a1532a4476d5ff3534",
         "route_design -directive Explore", "A passed strict post-route acceptance, so B/C/D search stopped by rule"),
        ("D", "V4-RH", "0", "opt", "ec1694b914e6e5454c86239f72b1a030b57d824d86b80f22c03eca531fa101b1",
         "place_design -directive Explore then route_design -directive Default",
         "A passed strict post-route acceptance, so B/C/D search stopped by rule"),
    ]:
        trials.append({
            "run_id": f"{branch}_NOT_RUN", "branch": branch, "version": version, "exp": exp,
            "build_id": "p36-joint-590ef4d17082", "period_ns": "10.000",
            "input_stage": stage, "input_sha256": sha, "source_kind": "planned_not_run",
            "command": cmd, "command_status": "NOT_RUN", "change_status": "NA",
            "change_evidence": "", "timing_status": "INCOMPLETE",
            "wns_ns": "", "tns_ns": "", "setup_fail": "", "whs_ns": "", "ths_ns": "",
            "hold_fail": "", "wpws_ns": "", "pulse_fail": "", "route_errors": "",
            "unconstrained": "", "blocking_drc": "", "lut": "", "ff": "", "bram36": "",
            "dsp": "", "sram_min_slack_ns": "", "critical_from": "", "critical_to": "",
            "output_sha256": "", "report_dir": "", "log_path": "",
            "notes": report_note,
        })
    trials.append({
        "run_id": "G_NOT_TRIGGERED", "branch": "G", "version": "V4-RH-G(planned)", "exp": "0",
        "build_id": "", "period_ns": "10.000", "input_stage": "rtl_lut_planned",
        "input_sha256": "", "source_kind": "planned_not_triggered",
        "command": "pending_row (* max_fanout = 64 *) attribute experiment (planned; not run)",
        "command_status": "NOT_RUN", "change_status": "NA", "change_evidence": "",
        "timing_status": "INCOMPLETE",
        "wns_ns": "", "tns_ns": "", "setup_fail": "", "whs_ns": "", "ths_ns": "",
        "hold_fail": "", "wpws_ns": "", "pulse_fail": "", "route_errors": "",
        "unconstrained": "", "blocking_drc": "", "lut": "", "ff": "", "bram36": "",
        "dsp": "", "sram_min_slack_ns": "", "critical_from": "", "critical_to": "",
        "output_sha256": "", "report_dir": "", "log_path": "",
        "notes": "G_NOT_TRIGGERED: A passed (mainline success is mutually exclusive with G), and A-D were not all failed; no V4-RH-G source/build created; no G simulation run",
    })
    trials.append({
        "run_id": "DEFAULT_DCP_RECOVERY_NOT_NEEDED", "branch": "RECOVERY", "version": "ALL", "exp": "",
        "build_id": "", "period_ns": "10.000", "input_stage": "", "input_sha256": "",
        "source_kind": "default_dcp_recovery", "command": "not needed; default DCP recovery not run",
        "command_status": "NOT_RUN", "change_status": "NA", "change_evidence": "",
        "timing_status": "INCOMPLETE",
        "wns_ns": "", "tns_ns": "", "setup_fail": "", "whs_ns": "", "ths_ns": "",
        "hold_fail": "", "wpws_ns": "", "pulse_fail": "", "route_errors": "",
        "unconstrained": "", "blocking_drc": "", "lut": "", "ff": "", "bram36": "",
        "dsp": "", "sram_min_slack_ns": "", "critical_from": "", "critical_to": "",
        "output_sha256": "", "report_dir": "", "log_path": "",
        "notes": "Default DCP recovery count 0/3 groups: frozen Phase-3.6 16/16 DCP hashes verified and required local copies verified; no REBUILT checkpoint needed",
    })
    with (reports / "trials361.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=trial_header)
        w.writeheader()
        for r in trials:
            w.writerow({k: r.get(k, "") for k in trial_header})

    # ---------------- physopt action excerpts ----------------
    for run_dir in ["A_V4-RH_lut10_route_physopt_default",
                    "REPLAY_A_V4-RH_lut10_route_physopt_default",
                    "E_V3_lut10_route_physopt_default",
                    "F_V4-RH_base2_10ns_route_physopt_default"]:
        logp = root / "runs" / run_dir / "vivado.log"
        txt = read_text(logp)
        a = txt.find("\nP361_BEGIN_PHYS\n")
        b = txt.find("\nP361_END_PHYS\n")
        if a == -1:
            a = txt.find("P361_BEGIN_PHYS")
        if b == -1:
            b = txt.find("P361_END_PHYS")
        excerpt = txt[a:b + len("\nP361_END_PHYS")] if a != -1 and b != -1 else "P361 markers not found"
        (root / "runs" / run_dir / "physopt_actions.txt").write_text(
            f"Source raw log: runs/{run_dir}/vivado.log (P361_BEGIN_PHYS..P361_END_PHYS excerpt)\n"
            + excerpt.strip() + "\n", encoding="utf-8", newline="\n")
    # old branch skip excerpt
    old_log = read_text(root / "runs/old_branch_physopt_post_place/vivado.log").splitlines()
    excerpt = "\n".join(f"{i}: {old_log[i-1]}" for i in range(3726, 3738))
    (root / "runs/old_branch_physopt_post_place/physopt_skip_excerpt.txt").write_text(
        "Source raw log: runs/old_branch_physopt_post_place/vivado.log lines 3726-3737\n"
        + excerpt + "\n", encoding="utf-8", newline="\n")

    # ---------------- validation ----------------
    print("metrics states:", len(metrics))
    print("endpoints rows:", len(endpoint_rows), "buckets:",
          {g: {b: sum(1 for r in endpoint_rows if r["group_id"] == g and r["slack_bucket"] == b)
               for b in ("fail_lt_0", "near_0_to_0.05", "near_0.05_to_0.10", "ge_0.10")}
           for g in sorted({r["group_id"] for r in endpoint_rows})})
    print("tracked rows:", len(tracked_rows))
    print("dcp rows:", len(dcp_rows))
    print("trial rows:", len(trials))
    # quick audit vs trials compare
    for r in trials:
        if r["report_dir"]:
            a = audit361.audit(root / r["report_dir"], str(root / r["log_path"]) if r["log_path"] else None)
            assert f"{a['wns']:.3f}" == r["wns_ns"], (r["run_id"], a["wns"], r["wns_ns"])
            assert f"{a['tns']:.3f}" == r["tns_ns"], (r["run_id"], a["tns"], r["tns_ns"])
            assert str(a["setup_fail"]) == r["setup_fail"], (r["run_id"], a["setup_fail"])
            assert str(a["errors"]) == r["route_errors"]
    print("audit-vs-trials numeric check: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
