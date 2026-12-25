#!/usr/bin/env python3
"""Phase 4B Vivado 2018.1 out-of-context synthesis / implementation runner.

Targets use static Verilog wrappers (rtl/synth4b_tops.v) so tool commands do not
depend on parameter resolution in `synth_design -generic`. Every target shares
xc7a35tcpg236-1, 10.000 ns clock, HD.CLK_SRC BUFGCTRL_X0Y16, 2.000 ns min/max
I/O boundary delays and no timing exceptions. Full-implementation targets run
synth_design -mode out_of_context -flatten_hierarchy none, opt_design -directive
Default, place_design -directive Default and route_design -directive Default.
"""
from __future__ import annotations

import argparse
import os
import concurrent.futures
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs" / "vivado"
REPORTS = ROOT / "reports"
SHORT_ROOT = Path(os.environ.get("FA4B_WORK_ROOT", "C:/fa4b_work")) / "vivado"
VIVADO_BAT = Path(os.environ.get("FA4B_VIVADO_BIN", "D:/Xilinx/Vivado/2018.1/bin")) / "vivado.bat"
PART = "xc7a35tcpg236-1"
CLK_SITE = "BUFGCTRL_X0Y16"
PERIOD_NS = 10.0
MAX_THREADS = 4
TIMEOUT_S = 7200
XDC_SRC = "constraints/phase4b_ooc.xdc"
FP8_SRCS = ["rtl/fp8.v", "rtl/synth4b_tops.v"]
TILE_SRCS = ["rtl/fp8.v", "rtl/tile.v", "rtl/synth4b_tops.v"]
DOT4A_SRCS = ["rtl/dot32_4a.v", "rtl/synth4b_tops.v"]

CONFIGS = [
    {
        "id": "enc8", "priority": "P0", "section": "encoder", "kind": "enc8",
        "label": "enc8 UQ8.8 -> E4M3FN", "top": "synth_enc8", "sources": FP8_SRCS,
        "mode": "UQ8.8->E4M3FN", "array_n": "", "pe_count": "", "mult_width": "",
        "acc_width": "", "first_latency": "out_valid t+1", "steady_ii": 1,
        "ports": ["x"], "place_route": True,
    },
    {
        "id": "dot1", "priority": "P0", "section": "dot", "kind": "dot8",
        "label": "dot8 MODE=1 (shift low3 then high2)", "top": "synth_dot1", "sources": FP8_SRCS,
        "mode": 1, "array_n": "", "pe_count": 1, "mult_width": "4x4 significand",
        "acc_width": 42, "first_latency": "32nd beat t -> out_valid t+3", "steady_ii": 32,
        "ports": ["a", "b"], "place_route": True,
    },
    {
        "id": "tile4", "priority": "P0", "section": "tile", "kind": "tile",
        "label": "tile N=4 (dot8 MODE=1 x 16 PE)", "top": "synth_tile4", "sources": TILE_SRCS,
        "mode": 1, "array_n": 4, "pe_count": 16, "mult_width": "4x4 significand/PE",
        "acc_width": "42x16", "first_latency": "32nd beat t -> row0 t+4", "steady_ii": "N rows/block",
        "ports": ["q", "k"], "place_route": True,
    },
    {
        "id": "dot0", "priority": "P1", "section": "dot", "kind": "dot8",
        "label": "dot8 MODE=0 (single shift)", "top": "synth_dot0", "sources": FP8_SRCS,
        "mode": 0, "array_n": "", "pe_count": 1, "mult_width": "4x4 significand",
        "acc_width": 42, "first_latency": "32nd beat t -> out_valid t+3", "steady_ii": 32,
        "ports": ["a", "b"], "place_route": True,
    },
    {
        "id": "dot2", "priority": "P1", "section": "dot", "kind": "dot8",
        "label": "dot8 MODE=2 (expand significand to 18b)", "top": "synth_dot2", "sources": FP8_SRCS,
        "mode": 2, "array_n": "", "pe_count": 1, "mult_width": "4x4 significand",
        "acc_width": 42, "first_latency": "32nd beat t -> out_valid t+3", "steady_ii": 32,
        "ports": ["a", "b"], "place_route": True,
    },
    {
        "id": "dot_ref", "priority": "P1", "section": "dot4a", "kind": "dot32_4a",
        "label": "4A dot REF W=16 SUM_F=16 SHIFT=0", "top": "synth_dot_ref",
        "sources": DOT4A_SRCS, "mode": "", "array_n": "", "pe_count": 1,
        "mult_width": 16, "acc_width": 37, "first_latency": "32 terms + align", "steady_ii": 32,
        "ports": ["a", "b"], "place_route": True,
    },
    {
        "id": "dot_qkv0", "priority": "P1", "section": "dot4a", "kind": "dot32_4a",
        "label": "4A dot QKV0 W=8 SUM_F=0 SHIFT=16", "top": "synth_dot_qkv0",
        "sources": DOT4A_SRCS, "mode": "", "array_n": "", "pe_count": 1,
        "mult_width": 8, "acc_width": 21, "first_latency": "32 terms + align", "steady_ii": 32,
        "ports": ["a", "b"], "place_route": True,
    },
    {
        "id": "tile8", "priority": "P2", "section": "tile", "kind": "tile",
        "label": "tile N=8 (dot8 MODE=1 x 64 PE)", "top": "synth_tile8", "sources": TILE_SRCS,
        "mode": 1, "array_n": 8, "pe_count": 64, "mult_width": "4x4 significand/PE",
        "acc_width": "42x64", "first_latency": "32nd beat t -> row0 t+4", "steady_ii": "N rows/block",
        "ports": ["q", "k"], "place_route": False,  # synthesis-first per P2 rule
    },
]
BY_ID = {c["id"]: c for c in CONFIGS}

CSV_HEADER = [
    "priority", "target", "section", "kind", "label", "top", "part", "clock_ns", "clk_site",
    "stage", "lut", "ff", "dsp", "bram", "carry4", "mode", "array_n", "pe_count_expected",
    "pe_cells_in_netlist", "mult_width", "acc_width", "first_latency", "steady_ii",
    "wns_ns", "tns_ns", "setup_fail", "setup_total", "whs_ns", "ths_ns", "hold_fail",
    "hold_total", "wpws_ns", "pw_fail", "pw_total", "unconstrained_paths",
    "failed_endpoints", "hold_failed_endpoints", "route_status", "route_complete",
    "routable_nets", "routed_nets", "routing_errors", "blocking_drc",
    "route_pct", "full_key_path", "full_key_slack_ns", "full_key_levels",
    "full_route_delay_pct", "reg2reg_slack_ns", "reg2reg_levels", "reg2reg_path",
    "input_port_bits", "input_port_fanout_cells", "check_timing_summary",
    "constraint_exceptions", "status", "notes", "log_path", "report_dir",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def rel(p: Path) -> str:
    return p.resolve().relative_to(ROOT).as_posix()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def xdc_text() -> str:
    return (ROOT / XDC_SRC).read_text(encoding="utf-8")


def tcl_text(cfg: dict, place_route: bool, tag: str) -> str:
    srcs = " ".join("{" + f"src/{s}" + "}" for s in cfg["sources"])
    if place_route:
        place_block = r'''
    log_event "BEGIN opt"
    opt_design -directive Default
    snapshot synth
    log_event "OK opt"
    log_event "BEGIN place"
    place_design -directive Default
    report_design_analysis -congestion -file place_congestion.rpt
    log_event "OK place"
    log_event "BEGIN route"
    route_design -directive Default
    report_route_status -file route_status.rpt
    timing_reports route
    report_design_analysis -congestion -file route_congestion.rpt
    snapshot route
    export_fail max route_fail_endpoints.csv route_fail_endpoint_meta.txt
    export_fail min route_hold_fail_endpoints.csv route_hold_fail_endpoint_meta.txt
    custom_checks route
    log_event "OK route"
'''
    else:
        place_block = r'''
    log_event "SYNTH_ONLY_NOT_RUN opt/place/route"
'''
    body = r'''# generated by scripts/phase4b/vivado4b.py for @@ID@@ @@TAG@@
set_param general.maxThreads @@THREADS@@
if {[file exists stage_status.txt]} { file delete stage_status.txt }
if {[file exists stage_failure.txt]} { file delete stage_failure.txt }
proc log_event {msg} {
    set fh [open stage_status.txt a]
    puts $fh $msg
    flush $fh
    close $fh
    puts "P4B_EVENT $msg"
}
proc opt_report {script} {
    if {[catch {uplevel 1 $script} err]} { puts "P4B_OPT_WARN $err" }
}
proc timing_reports {stage} {
    report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file ${stage}_timing.rpt
    report_timing -delay_type max -max_paths 15 -sort_by slack -input_pins -file ${stage}_paths_max.rpt
    report_timing -delay_type min -max_paths 15 -sort_by slack -input_pins -file ${stage}_paths_min.rpt
    opt_report {report_timing -delay_type max -from [all_registers -clock_pins] -to [all_registers -data_pins] -max_paths 15 -sort_by slack -input_pins -file ${stage}_paths_reg2reg.rpt}
    opt_report {report_timing -delay_type max -from [get_ports clk] -max_paths 10 -sort_by slack -input_pins -file ${stage}_paths_clk.rpt}
}
proc snapshot {stage} {
    report_utilization -file ${stage}_util.rpt
    report_utilization -hierarchical -file ${stage}_util_hier.rpt
    check_timing -verbose -file ${stage}_check_timing.rpt
    report_clocks -file ${stage}_clocks.rpt
    opt_report {report_drc -file ${stage}_drc.rpt}
}
proc custom_checks {stage} {
    set fh [open ${stage}_design_checks.txt w]
    puts $fh "stage=$stage top=@@TOP@@ kind=@@KIND@@ part=xc7a35tcpg236-1 clock_ns=@@PERIOD@@ clk_site=@@SITE@@ priority=@@PRIORITY@@"
    puts $fh "current_design=[get_property NAME [current_design]]"
    set clk [get_clocks -quiet clk]
    puts $fh "clk_count=[llength $clk]"
    if {[llength $clk] > 0} { puts $fh "clk_period_ns=[get_property PERIOD $clk]" }
    if {[catch {puts $fh "hd_clk_src=[get_property HD.CLK_SRC [get_ports clk]]"} err]} { puts $fh "hd_clk_src=UNAVAILABLE error=$err" }
    puts $fh "top_ports=[llength [get_ports -quiet *]]"
    puts $fh "top_input_bits=[llength [all_inputs]]"
    puts $fh "top_output_bits=[llength [all_outputs]]"
    puts $fh "seq_cells=[llength [all_registers -cells]]"
    set dsp [get_cells -quiet -hier -filter {REF_NAME == DSP48E1}]
    puts $fh "dsp_cells=[llength $dsp]"
    foreach x $dsp { puts $fh "  dsp=[get_property NAME $x]" }
    set lur [get_cells -quiet -hier -filter {REF_NAME =~ LUT*}]
    puts $fh "lut_cells=[llength $lur]"
    set car [get_cells -quiet -hier -filter {REF_NAME == CARRY4}]
    puts $fh "carry4_cells=[llength $car]"
    set div [get_cells -quiet -hier -filter {REF_NAME =~ *DIV*}]
    set modc [get_cells -quiet -hier -filter {REF_NAME =~ *MOD*}]
    set rem [get_cells -quiet -hier -filter {REF_NAME =~ *REM*}]
    puts $fh "div_cells=[llength $div]"
    puts $fh "mod_cells=[llength $modc]"
    puts $fh "rem_cells=[llength $rem]"
    foreach pn {a b q k x out_valid invalid row_valid code sum row_sum row_err s_raw} {
        set pp [get_ports -quiet "${pn}*"]
        puts $fh "port_${pn}_bits=[llength $pp]"
    }
    foreach pn {a b q k x} {
        set pbits [get_ports -quiet "${pn}*"]
        if {[llength $pbits] > 0} {
            if {[catch {puts $fh "port_${pn}_fanout_cells=[llength [all_fanout -from $pbits -only_cells -flat]]"} err]} { puts $fh "port_${pn}_fanout_cells=UNAVAILABLE error=$err" }
            if {[catch {puts $fh "port_${pn}_nets=[llength [get_nets -quiet -of_objects $pbits]]"} err]} { puts $fh "port_${pn}_nets=UNAVAILABLE error=$err" }
            if {[catch {puts $fh "port_${pn}_timing_paths=[llength [get_timing_paths -from $pbits -max_paths 1]]"} err]} { puts $fh "port_${pn}_timing_paths=UNAVAILABLE error=$err" }
        }
    }
    set hier [get_cells -quiet -hier -filter {IS_PRIMITIVE == false}]
    puts $fh "hier_cells=[llength $hier]"
    set n 0
    foreach h $hier {
        set hn [get_property NAME $h]
        puts $fh "  hier=$hn"
        incr n
        if {$n > 400} { puts $fh "  hier=TRUNCATED"; break }
    }
    close $fh
}
proc export_fail {delay fname mname} {
    set fh [open $fname w]
    puts $fh "endpoint_pin,startpoint_pin,slack_ns,requirement_ns,logic_levels,data_path_delay_ns,path_group"
    set n 0
    set errmsg ""
    if {[catch {
        set paths [get_timing_paths -delay_type $delay -slack_lesser_than 0.0 -nworst 1 -max_paths 100000]
    } err]} {
        set paths [list]
        set errmsg $err
    }
    foreach tp $paths {
        set ep ""; catch {set ep [get_property ENDPOINT_PIN $tp]}
        set sp ""; catch {set sp [get_property STARTPOINT_PIN $tp]}
        set sl 0.0; catch {set sl [get_property SLACK $tp]}
        set req ""; catch {set req [get_property REQUIREMENT $tp]}
        set ll ""; catch {set ll [get_property LOGIC_LEVELS $tp]}
        set dly ""; catch {set dly [get_property DATAPATH_DELAY $tp]}
        set pg ""; catch {set pg [get_property PATH_GROUP $tp]}
        puts $fh [join [list $ep $sp [format "%.6f" $sl] $req $ll $dly $pg] ","]
        incr n
    }
    close $fh
    set mf [open $mname w]
    puts $mf "delay_type=$delay"
    puts $mf "fail_endpoint_rows=$n"
    puts $mf "export_error=$errmsg"
    close $mf
    puts "P4B_FAIL_ENDPOINT_EXPORT delay=$delay rows=$n error=$errmsg"
}
set failed 0
puts "P4B_RUN_REQUEST id=@@ID@@ top=@@TOP@@ kind=@@KIND@@ part=xc7a35tcpg236-1 mode=out_of_context period=@@PERIOD@@ clk_site=@@SITE@@ place_route=@@PLACE_ROUTE@@"
if {[catch {
    log_event "BEGIN synth"
    read_verilog -sv [list @@SRC_LIST@@]
    read_xdc design.xdc
    puts "P4B_XDC_READ design.xdc"
    synth_design -top @@TOP@@ -part xc7a35tcpg236-1 -mode out_of_context -flatten_hierarchy none
    set_property HD.CLK_SRC @@SITE@@ [get_ports clk]
    puts "P4B_HD_CLK_SRC=[get_property HD.CLK_SRC [get_ports clk]]"
    custom_checks synth
    snapshot synth
    timing_reports synth
    log_event "OK synth"
} err] == 1} {
    set fh [open stage_failure.txt w]; puts $fh "STAGE=synth"; puts $fh "ERROR=$err"; puts $fh "ERRORINFO_BEGIN"; puts $fh $::errorInfo; puts $fh "ERRORINFO_END"; close $fh
    log_event "FAIL synth"
    set failed 1
} else {
@@PLACE_BLOCK@@
}
set hf [open tcl_stage_result.txt w]
puts $hf "failed=$failed"
close $hf
if {$failed} { exit 2 } else { exit 0 }
'''
    return (body.replace("@@ID@@", cfg["id"]).replace("@@TAG@@", tag)
                .replace("@@TOP@@", cfg["top"]).replace("@@KIND@@", cfg["kind"])
                .replace("@@PRIORITY@@", cfg["priority"])
                .replace("@@SRC_LIST@@", srcs).replace("@@PERIOD@@", f"{PERIOD_NS:.3f}")
                .replace("@@SITE@@", CLK_SITE).replace("@@THREADS@@", str(MAX_THREADS))
                .replace("@@PLACE_ROUTE@@", "true" if place_route else "false")
                .replace("@@PLACE_BLOCK@@", place_block))


def parse_util(path: Path) -> dict:
    d = {}
    if not path.is_file():
        return d
    rows = {}
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip().startswith("|"):
            continue
        cells = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        key = cells[0].replace("*", "").strip()
        if key in rows:
            continue
        m = re.match(r"([0-9]+(?:\.[0-9]+)?)", cells[1].replace(",", ""))
        if m:
            try:
                rows[key] = float(m.group(1))
            except ValueError:
                pass
    def get(names):
        for n in names:
            for k, v in rows.items():
                if k == n or k.startswith(n):
                    return v
        return None
    def num(v):
        if v is None:
            return None
        return int(v) if float(v).is_integer() else v
    d["lut"] = num(get(["Slice LUTs", "LUT as Logic"]))
    d["lut_logic"] = num(get(["LUT as Logic"]))
    d["lut_memory"] = num(get(["LUT as Memory"]))
    d["ff"] = num(get(["Slice Registers", "Register as Flip Flop"]))
    d["latch"] = num(get(["Register as Latch"]))
    d["bram36_equiv"] = num(get(["Block RAM Tile"]))
    d["bram36"] = num(get(["RAMB36/FIFO", "RAMB36E1"]))
    d["bram18"] = num(get(["RAMB18", "RAMB18E1"]))
    d["dsp"] = num(get(["DSPs", "DSP48E1"]))
    d["iob"] = num(get(["Bonded IOB"]))
    d["bufgctrl"] = num(get(["BUFGCTRL"]))
    d["raw_rows"] = {k: num(v) for k, v in rows.items() if v is not None}
    return d


def parse_timing_summary(path: Path) -> dict:
    d = {}
    if not path.is_file():
        return d
    text = path.read_text(encoding="utf-8", errors="replace")
    in_block = False
    for ln in text.splitlines():
        if "Design Timing Summary" in ln:
            in_block = True
            continue
        if in_block:
            if "Timing constraints are" in ln or "Clock Summary" in ln:
                break
            toks = ln.split()
            if (len(toks) >= 8 and re.fullmatch(r"-?\d+(?:\.\d+)?", toks[0])
                    and re.fullmatch(r"-?\d+(?:\.\d+)?", toks[1])):
                try:
                    d["wns_ns"] = float(toks[0])
                    d["tns_ns"] = float(toks[1])
                    d["setup_fail"] = int(toks[2])
                    d["setup_total"] = int(toks[3])
                    d["whs_ns"] = float(toks[4])
                    d["ths_ns"] = float(toks[5])
                    d["hold_fail"] = int(toks[6])
                    d["hold_total"] = int(toks[7])
                    if len(toks) >= 12:
                        d["wpws_ns"] = float(toks[8])
                        d["tpws_ns"] = float(toks[9])
                        d["pw_fail"] = int(toks[10])
                        d["pw_total"] = int(toks[11])
                except ValueError:
                    pass
                break
    m = re.search(r"timing constraints (are not met|are met)", text, re.I)
    if m:
        d["timing_constraints_text"] = m.group(0)
    d["unconstrained_in_summary"] = len(re.findall(r"unconstrained", text, re.I))
    return d


def parse_path_report(path: Path) -> dict:
    d = {}
    if not path.is_file():
        return d
    text = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Slack \((?:VIOLATED|MET)\)\s*:\s*(-?[\d.]+)\s*ns", text)
    if m:
        d["slack_ns"] = float(m.group(1))
    m = re.search(r"Source:\s+(\S+)", text)
    if m:
        d["from"] = m.group(1)
    m = re.search(r"Destination:\s+(\S+)", text)
    if m:
        d["to"] = m.group(1)
    m = re.search(r"Logic Levels:\s+(\d+)", text)
    if m:
        d["levels"] = int(m.group(1))
    m = re.search(r"Data Path Delay:\s+([\d.]+)\s*ns\s*\(logic\s+([\d.]+)\s*ns\s*\(([\d.]+)%\)\s*route\s+([\d.]+)\s*ns\s*\(([\d.]+)%\)\)", text)
    if m:
        d["data_delay_ns"] = float(m.group(1))
        d["logic_delay_ns"] = float(m.group(2))
        d["route_delay_ns"] = float(m.group(4))
        d["logic_delay_pct"] = float(m.group(3))
        d["route_delay_pct"] = float(m.group(5))
    return d


def parse_route_status(path: Path) -> dict:
    d = {"route_status_present": path.is_file()}
    if not path.is_file():
        return d
    text = path.read_text(encoding="utf-8", errors="replace")
    pats = {
        "logical_nets": r"# of logical nets[.\s]*:\s*(\d+)",
        "not_needing_routing": r"# of nets not needing routing[.\s]*:\s*(\d+)",
        "internally_routed_nets": r"# of internally routed nets[.\s]*:\s*(\d+)",
        "implicitly_routed_ports": r"# of implicitly routed ports[.\s]*:\s*(\d+)",
        "routable_nets": r"# of routable nets[.\s]*:\s*(\d+)",
        "fully_routed_nets": r"# of fully routed nets[.\s]*:\s*(\d+)",
        "routing_errors": r"# of nets with routing errors[.\s]*:\s*(\d+)",
    }
    for k, p in pats.items():
        m = re.search(p, text)
        if m:
            d[k] = int(m.group(1))
    return d


def parse_checks_txt(path: Path) -> dict:
    d = {}
    if not path.is_file():
        return d
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in ln and not ln.startswith("  "):
            k, v = ln.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def parse_hier(path: Path) -> list:
    out = []
    if not path.is_file():
        return out
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = ln.strip()
        if s.startswith("hier="):
            v = s[5:]
            if v != "TRUNCATED":
                out.append(v)
    return out


def parse_meta(path: Path) -> dict:
    d = {}
    if not path.is_file():
        return d
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            try:
                d[k.strip()] = int(v.strip())
            except ValueError:
                d[k.strip()] = v.strip()
    return d


def parse_check_timing(path: Path) -> dict:
    d = {"present": path.is_file(), "sections": {}, "nonzero_total": 0, "unconstrained_paths": None}
    if not path.is_file():
        return d
    sec = ""
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s*\d+\.\s+checking\s+(\S+)", ln)
        if m:
            sec = m.group(1)
            continue
        m = re.search(r"There are\s+(\d+)\s", ln)
        if m and sec:
            n = int(m.group(1))
            d["sections"].setdefault(sec, []).append(n)
            if sec == "unconstrained_internal_endpoints" and "maximum delay." in ln:
                d["unconstrained_paths"] = (d["unconstrained_paths"] or 0) + n
    for sec, vals in d["sections"].items():
        if sec == "pulse_width_clock":
            continue
        d["nonzero_total"] += sum(vals)
    return d


def parse_drc(path: Path) -> dict:
    d = {"present": path.is_file(), "violations": 0, "errors": 0, "critical": 0,
         "warnings": 0, "rules": [], "blocking_drc": None}
    if not path.is_file():
        return d
    text = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Violations found:\s*(\d+)", text)
    if m:
        d["violations"] = int(m.group(1))
    for ln in text.splitlines():
        if ln.strip().startswith("|") and "Violations" not in ln and "---" not in ln and "Rule" not in ln:
            cells = [x.strip() for x in ln.strip().strip("|").split("|")]
            if len(cells) >= 4:
                rule, sev, desc = cells[0], cells[1], cells[2]
                try:
                    cnt = int(cells[3])
                except ValueError:
                    continue
                d["rules"].append({"rule": rule, "severity": sev, "description": desc, "violations": cnt})
                low = sev.lower()
                if "error" in low:
                    d["errors"] += cnt
                if "critical" in low:
                    d["critical"] += cnt
                if low.startswith("warning") or low == "advisory":
                    d["warnings"] += cnt
    d["blocking_drc"] = (d["errors"] + d["critical"]) if d["present"] else None
    return d


def stage_one(cfg: dict, place_route: bool, tag: str, dest: Path) -> tuple[Path, dict]:
    for s in cfg["sources"] + [XDC_SRC]:
        if not (ROOT / s).is_file():
            raise FileNotFoundError(s)
    short = SHORT_ROOT / tag
    if short.exists():
        shutil.rmtree(short)
    (short / "src").mkdir(parents=True)
    for s in cfg["sources"]:
        dst = short / "src" / s
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / s, dst)
    (short / "design.xdc").write_text(xdc_text(), encoding="utf-8")
    (short / "run.tcl").write_text(tcl_text(cfg, place_route, tag), encoding="utf-8")
    info = {
        "id": cfg["id"], "tag": tag, "priority": cfg["priority"], "kind": cfg["kind"], "top": cfg["top"],
        "part": PART, "mode": "out_of_context", "period_ns": PERIOD_NS, "clk_site": CLK_SITE,
        "max_threads": MAX_THREADS, "place_route": place_route,
        "sources": cfg["sources"], "xdc_source": XDC_SRC,
        "source_sha256": {s: sha256_file(ROOT / s) for s in cfg["sources"] + [XDC_SRC]},
        "staged_at": now_iso(), "short_workdir": str(short),
        "vivado_version": "2018.1",
        "command": [str(VIVADO_BAT), "-mode", "batch", "-nojournal", "-log", "vivado.log", "-source", "run.tcl"],
    }
    (dest / "run_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return short, info


def export_fail_count_csv(path: Path) -> int:
    if not path.is_file():
        return 0
    n = 0
    for i, ln in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines()):
        if i == 0 or not ln.strip():
            continue
        n += 1
    return n


def run_one(cfg_id: str, place_route: bool, force: bool = False, tag: str | None = None,
            keep_to: Path | None = None) -> dict:
    cfg = BY_ID[cfg_id]
    tag = tag or cfg_id
    dest = RUNS / cfg_id / tag if tag != cfg_id else RUNS / cfg_id
    summary_path = dest / "summary.json"
    if summary_path.is_file() and not force:
        old = json.loads(summary_path.read_text(encoding="utf-8"))
        if old.get("finished"):
            print(f"[skip] {cfg_id} finished status={old.get('status')}", flush=True)
            return old
    if keep_to and dest.exists():
        if keep_to.exists():
            shutil.rmtree(keep_to)
        shutil.copytree(dest, keep_to)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    short, info = stage_one(cfg, place_route, tag, dest)
    for fn in ("design.xdc", "run.tcl"):
        shutil.copy2(short / fn, dest / fn)
    t0 = time.time()
    timed_out = False
    out = err = ""
    print(f"[run] {cfg_id} tag={tag} place_route={place_route} cwd={short}", flush=True)
    try:
        proc = subprocess.Popen(info["command"], cwd=str(short), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ob, eb = proc.communicate(timeout=TIMEOUT_S)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            rc = -999
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=60)
            except Exception:
                pass
            try:
                ob, eb = proc.communicate(timeout=60)
            except Exception:
                ob, eb = b"", b""
        out = (ob or b"").decode("utf-8", "replace")
        err = (eb or b"").decode("utf-8", "replace")
    except OSError as exc:
        rc = -998
        err = f"OSError: {exc}"
    elapsed = round(time.time() - t0, 1)
    (dest / "vivado.stdout.log").write_text(out, encoding="utf-8", errors="replace")
    (dest / "vivado.stderr.log").write_text(err, encoding="utf-8", errors="replace")
    (dest / "command.txt").write_text(
        f"cwd={short}\nargv={info['command']}\nstarted={info['staged_at']}\nrc={rc}\n"
        f"duration_s={elapsed}\ntimed_out={timed_out}\n", encoding="utf-8")
    warn_lines = [ln for ln in (out + "\n" + err).splitlines()
                  if re.search(r"\b(WARNING|CRITICAL WARNING|ERROR)\b", ln)]
    (dest / "warnings.txt").write_text("\n".join(warn_lines) + "\n", encoding="utf-8")
    for f in short.iterdir():
        if f.name == "src" or f.name.endswith(".dcp") or f.name.endswith(".jou"):
            continue
        if f.is_file():
            shutil.copy2(f, dest / f.name)
        elif f.is_dir():
            target = dest / f.name
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(f, target)
    timing_stage = "route" if place_route else "synth"
    util = parse_util(dest / f"{timing_stage}_util.rpt")
    timing = parse_timing_summary(dest / f"{timing_stage}_timing.rpt")
    rs = parse_route_status(dest / "route_status.rpt") if place_route else {"route_status_present": False, "route_complete": False}
    rp = parse_path_report(dest / f"{timing_stage}_paths_max.rpt")
    rr = parse_path_report(dest / f"{timing_stage}_paths_reg2reg.rpt") if place_route else {}
    ck = parse_checks_txt(dest / f"{timing_stage}_design_checks.txt")
    ct = parse_check_timing(dest / f"{timing_stage}_check_timing.rpt")
    drc = parse_drc(dest / f"{timing_stage}_drc.rpt")
    fm = parse_meta(dest / "route_fail_endpoint_meta.txt") if place_route else {}
    hm = parse_meta(dest / "route_hold_fail_endpoint_meta.txt") if place_route else {}
    tcl_res = parse_meta(dest / "tcl_stage_result.txt")
    fail_txt = (dest / "stage_failure.txt").read_text(encoding="utf-8", errors="replace")[:2000] if (dest / "stage_failure.txt").exists() else ""
    hier = parse_hier(dest / f"{timing_stage}_design_checks.txt")
    pe_cells = sum(1 for h in hier if re.search(r"rows.*cols.*pe($|/)", h))
    route_complete = bool(place_route and rs.get("routable_nets") is not None
                          and rs.get("fully_routed_nets") == rs.get("routable_nets")
                          and rs.get("routing_errors") == 0)
    route_pct = None
    if place_route and rs.get("routable_nets"):
        route_pct = round(100.0 * rs.get("fully_routed_nets", 0) / rs["routable_nets"], 3)
    synth_ok = rc == 0 or place_route
    setup_ok = (timing.get("wns_ns") is not None and timing["wns_ns"] >= 0.0
                and timing.get("setup_fail", 1) == 0)
    hold_ok = (timing.get("whs_ns") is not None and timing["whs_ns"] >= 0.0
               and timing.get("hold_fail", 1) == 0)
    pulse_ok = (timing.get("wpws_ns") is not None and timing["wpws_ns"] >= 0.0
                and timing.get("pw_fail", 1) == 0)
    timing_ok = setup_ok and hold_ok and pulse_ok
    if not place_route:
        status = "SYNTH_ONLY" if (rc == 0 and tcl_res.get("failed", 1) == 0 and not fail_txt and not timed_out) else "SYNTH_FAIL"
    else:
        if rc != 0 or tcl_res.get("failed", 1) != 0 or timed_out or fail_txt:
            status = "FAIL"
        elif not route_complete or (drc.get("blocking_drc") or 0) > 0:
            status = "ROUTE_FAIL"
        elif not timing_ok:
            status = "TIMING_FAIL"
        else:
            status = "PASS"
    res = {
        "id": cfg["id"], "tag": tag, "priority": cfg["priority"], "section": cfg["section"], "kind": cfg["kind"],
        "label": cfg["label"], "top": cfg["top"], "part": PART, "clock_ns": PERIOD_NS, "clk_site": CLK_SITE,
        "stage": ("synth_place_route" if place_route else "synthesis_only"),
        "rc": rc, "timed_out": timed_out, "duration_s": elapsed, "finished": True,
        "status": status, "timing_stage": timing_stage,
        "util": util, "timing": timing, "route": rs, "route_complete": route_complete,
        "route_pct": route_pct, "drc": drc, "check_timing": ct,
        "key_path": rp, "reg2reg": rr, "checks": ck, "hier_cells": len(hier),
        "pe_cells_in_netlist": pe_cells if cfg["kind"] == "tile" else "",
        "fail_endpoints": (fm.get("fail_endpoint_rows", export_fail_count_csv(dest / "route_fail_endpoints.csv"))
                           if place_route else ""),
        "hold_fail_endpoints": (hm.get("fail_endpoint_rows", export_fail_count_csv(dest / "route_hold_fail_endpoints.csv"))
                                if place_route else ""),
        "tcl_stage_result": tcl_res, "failure_text": fail_txt,
        "setup_ok": setup_ok, "hold_ok": hold_ok, "pulse_ok": pulse_ok, "timing_ok": timing_ok,
        "source_sha256": info["source_sha256"], "info": info,
        "config": {k: cfg[k] for k in ("mode", "array_n", "pe_count", "mult_width", "acc_width",
                                        "first_latency", "steady_ii", "ports")},
    }
    summary_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"[done] {cfg_id} rc={rc} status={status} elapsed={elapsed}s "
          f"lut={util.get('lut')} ff={util.get('ff')} dsp={util.get('dsp')} "
          f"carry4={ck.get('carry4_cells')} wns={timing.get('wns_ns')} whs={timing.get('whs_ns')} "
          f"route_complete={route_complete} pe={pe_cells}", flush=True)
    return res


def csv_row(cfg: dict, res: dict, target: str | None = None,
            report_dir: Path | None = None, label_suffix: str = "") -> list:
    u, t, rs, kp, rr, ck, ct, drc = (res["util"], res["timing"], res["route"], res["key_path"],
                                     res["reg2reg"], res["checks"], res["check_timing"], res["drc"])
    full = res["stage"] == "synth_place_route"
    in_bits = {k: ck.get(f"port_{k}_bits") for k in ("a", "b", "q", "k", "x")}
    in_fan = {k: ck.get(f"port_{k}_fanout_cells") for k in ("a", "b", "q", "k", "x")}
    bits_s = ";".join(f"{k}={v}" for k, v in in_bits.items() if v not in (None, "0"))
    fan_s = ";".join(f"{k}={v}" for k, v in in_fan.items() if v not in (None, "0"))
    ct_sum = ";".join(f"{s}=" + ",".join(map(str, v)) for s, v in ct.get("sections", {}).items()) or ""
    drc_s = ""
    if drc.get("present"):
        drc_s = ";".join(f"{r['rule']}:{r['violations']}" for r in drc.get("rules", []))
    notes = "all constraints pass" if res["status"] == "PASS" else (
        "routed; timing violated; see failed endpoints and max/min reports" if res["status"] == "TIMING_FAIL" else
        ("synthesis only; no opt/place/route" if res["status"] == "SYNTH_ONLY" else
         ("see failure_text / logs" if res["status"] in ("FAIL", "SYNTH_FAIL") else "route incomplete or blocking DRC")))
    return [
        cfg["priority"], target or cfg["id"], cfg["section"], cfg["kind"],
        cfg["label"] + label_suffix, cfg["top"], PART,
        f"{PERIOD_NS:.3f}", CLK_SITE, res["stage"], u.get("lut"), u.get("ff"), u.get("dsp"),
        u.get("bram36_equiv"), ck.get("carry4_cells"), cfg["mode"], cfg["array_n"],
        cfg["pe_count"], res.get("pe_cells_in_netlist", ""), cfg["mult_width"], cfg["acc_width"],
        cfg["first_latency"], cfg["steady_ii"], t.get("wns_ns"), t.get("tns_ns"),
        t.get("setup_fail"), t.get("setup_total"), t.get("whs_ns"), t.get("ths_ns"),
        t.get("hold_fail"), t.get("hold_total"), t.get("wpws_ns"), t.get("pw_fail"), t.get("pw_total"),
        ct.get("unconstrained_paths") if full else "", res["fail_endpoints"], res["hold_fail_endpoints"],
        ("fully_routed" if res["route_complete"] else
         ("NOT_RUN_SYNTHESIS_ONLY" if not full else "route_incomplete")),
        res["route_complete"] if full else "", rs.get("routable_nets"), rs.get("fully_routed_nets"),
        rs.get("routing_errors"), drc.get("blocking_drc") if full else "",
        res.get("route_pct") if full else "",
        (f"{kp.get('from', '')} -> {kp.get('to', '')}" if kp else ""), kp.get("slack_ns"),
        kp.get("levels"), kp.get("route_delay_pct"),
        rr.get("slack_ns") if rr else "",
        rr.get("levels") if rr else "",
        (f"{rr.get('from', '')} -> {rr.get('to', '')}" if rr else ""),
        bits_s, fan_s, ct_sum, "none: no false_path/multicycle/clock_group", res["status"], notes,
        rel((report_dir or (RUNS / cfg["id"] / ("" if res["tag"] == cfg["id"] else res["tag"]))) / "vivado.log"),
        rel(report_dir or (RUNS / cfg["id"] / ("" if res["tag"] == cfg["id"] else res["tag"]))),
    ]


def write_reports() -> list:
    rows = []
    all_summaries = {}
    for cfg in CONFIGS:
        if cfg["id"] == "tile8":
            synthp = RUNS / "tile8" / "summary.json"
            fullp = RUNS / "tile8" / "tile8_full" / "summary.json"
            if synthp.is_file():
                sres = json.loads(synthp.read_text(encoding="utf-8"))
                all_summaries["tile8"] = sres
                rows.append(csv_row(cfg, sres, target="tile8", report_dir=RUNS / "tile8"))
            if fullp.is_file():
                fres = json.loads(fullp.read_text(encoding="utf-8"))
                all_summaries["tile8_full"] = fres
                rows.append(csv_row(cfg, fres, target="tile8_full",
                                    report_dir=RUNS / "tile8" / "tile8_full",
                                    label_suffix=" [default full attempt]"))
            continue
        cand = RUNS / cfg["id"] / "summary.json"
        if not cand.is_file():
            tag2 = RUNS / cfg["id"] / f"{cfg['id']}_full" / "summary.json"
            if tag2.is_file():
                cand = tag2
        if cand.is_file():
            res = json.loads(cand.read_text(encoding="utf-8"))
            all_summaries[cfg["id"]] = res
            rows.append(csv_row(cfg, res))
    REPORTS.mkdir(parents=True, exist_ok=True)
    with open(REPORTS / "synth.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        w.writerows(rows)
    summary = {
        "schema": "phase4b_synth_v1", "tool": "Vivado 2018.1",
        "part": PART, "period_ns": PERIOD_NS, "clk_site": CLK_SITE,
        "xdc": XDC_SRC,
        "constraints": "create_clock 10.000 ns; nonclock input/output max/min 2.000 ns; no timing exceptions",
        "targets": {tid: {"status": v["status"], "stage": v["stage"], "wns_ns": v["timing"].get("wns_ns"),
                        "whs_ns": v["timing"].get("whs_ns"), "wpws_ns": v["timing"].get("wpws_ns"),
                        "lut": v["util"].get("lut"), "ff": v["util"].get("ff"),
                        "dsp": v["util"].get("dsp"), "carry4": v["checks"].get("carry4_cells"),
                        "route_complete": v["route_complete"],
                        "report_dir": rel(RUNS / tid.split("_full")[0] / ("" if v["tag"] == tid.split("_full")[0] else v["tag"]))}
                    for tid, v in all_summaries.items()},
        "generated_at": now_iso(),
    }
    write_json(RUNS / "synth_summary.json", summary)
    return rows


def main(args=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--tile8-full", action="store_true", help="run tile8 default full implementation after synth resource check")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args(args)
    ids = [x.strip() for x in a.only.split(",") if x.strip()] if a.only else None
    RUNS.mkdir(parents=True, exist_ok=True)
    if a.report_only:
        rows = write_reports()
        print(f"[report] wrote {len(rows)} rows -> reports/synth.csv", flush=True)
        return 0
    if ids is None:
        # P0 first, then P1, then P2 synthesis-only (tile8 full requires explicit flag)
        p0 = [c["id"] for c in CONFIGS if c["priority"] == "P0"]
        p1 = [c["id"] for c in CONFIGS if c["priority"] == "P1"]
        p2 = [c["id"] for c in CONFIGS if c["priority"] == "P2"]
        seq = [p0, p1, p2]
    else:
        seq = [ids]
    for batch in seq:
        if not batch:
            continue
        jobs = []
        for i in batch:
            cfg = BY_ID[i]
            place = cfg["place_route"]
            tag = i
            if i == "tile8" and a.tile8_full:
                place = True
                tag = "tile8_full"
            if i == "tile8" and not a.tile8_full and not place:
                tag = "tile8"
            jobs.append((i, place, tag))
        if len(jobs) == 1:
            results = [run_one(i, pl, a.force, tag=tg) for i, pl, tg in jobs]
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(a.workers, len(jobs))) as ex:
                futs = {ex.submit(run_one, i, pl, a.force, tg): (i, tg) for i, pl, tg in jobs}
                results = []
                for fut in concurrent.futures.as_completed(futs):
                    i, tg = futs[fut]
                    try:
                        results.append(fut.result())
                    except Exception as exc:
                        print(f"[FAIL] {i} exception={exc}", flush=True)
                        results.append({"id": i, "tag": tg, "status": "FAIL", "finished": True, "exception": str(exc)})
    rows = write_reports()
    print(f"[summary] wrote {len(rows)} rows -> reports/synth.csv", flush=True)
    failed = [r[1] for r in rows if r[CSV_HEADER.index("status")] not in ("PASS", "TIMING_FAIL", "SYNTH_ONLY")]
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
