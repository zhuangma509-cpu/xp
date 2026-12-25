#!/usr/bin/env python3
"""Phase 4A Stage E: eight independent Vivado 2018.1 OOC synthesis configurations.

Four narrow 32-term dot units are synthesized, placed and routed; four
quantizer variants are synthesis-only. All share xc7a35tcpg236-1, clk 10.000 ns,
HD.CLK_SRC BUFGCTRL_X0Y16, 2.000 ns min/max I/O boundary delays and no timing
exceptions (no false_path / multicycle / clock-group). Reports are preserved.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C

PART = "xc7a35tcpg236-1"
CLK_SITE = "BUFGCTRL_X0Y16"
PERIOD_NS = 10.0
MAX_THREADS = 4
VIVADO_BAT = C.VIVADO_BIN / "vivado.bat"
SHORT_ROOT = Path("C:/fa4a_syn4a")
RUNS = C.RUNS / "synth"
TIMEOUT_S = 7200

DOT_SOURCES = ["rtl/phase4a/dot32_4a.v", "rtl/phase4a/synth4a_tops.v"]
QUANT_SOURCES = ["rtl/phase4a/quantizer4a.v", "rtl/phase4a/synth4a_tops.v"]

CONFIGS = [
    {
        "id": "dot_ref", "section": "dot_unit", "kind": "dot", "label": "dot REF",
        "name": "REF", "top": "synth_dot_ref", "sources": DOT_SOURCES,
        "acc_width": 37, "mult_input_bits": 16, "sum_frac": 16, "shift": 0,
        "ii": 1, "first_latency_periods": 32, "first_latency_edges": 33,
        "place_route": True, "operand": "a",
    },
    {
        "id": "dot_qkv4", "section": "dot_unit", "kind": "dot", "label": "dot QKV4",
        "name": "QKV4", "top": "synth_dot_qkv4", "sources": DOT_SOURCES,
        "acc_width": 29, "mult_input_bits": 12, "sum_frac": 8, "shift": 8,
        "ii": 1, "first_latency_periods": 32, "first_latency_edges": 33,
        "place_route": True, "operand": "a",
    },
    {
        "id": "dot_qkv2", "section": "dot_unit", "kind": "dot", "label": "dot QKV2",
        "name": "QKV2", "top": "synth_dot_qkv2", "sources": DOT_SOURCES,
        "acc_width": 25, "mult_input_bits": 10, "sum_frac": 4, "shift": 12,
        "ii": 1, "first_latency_periods": 32, "first_latency_edges": 33,
        "place_route": True, "operand": "a",
    },
    {
        "id": "dot_qkv0", "section": "dot_unit", "kind": "dot", "label": "dot QKV0",
        "name": "QKV0", "top": "synth_dot_qkv0", "sources": DOT_SOURCES,
        "acc_width": 21, "mult_input_bits": 8, "sum_frac": 0, "shift": 16,
        "ii": 1, "first_latency_periods": 32, "first_latency_edges": 33,
        "place_route": True, "operand": "a",
    },
    {
        "id": "quant_uq8_4_rne", "section": "quantizer_unit", "kind": "quant",
        "label": "UQ8.4 RNE", "name": "UQ8.4 RNE", "top": "synth_quant_uq8_4_rne",
        "sources": QUANT_SOURCES, "acc_width": "", "mult_input_bits": "",
        "sum_frac": "", "shift": "", "ii": 1, "first_latency_periods": 1,
        "first_latency_edges": 1, "place_route": False, "operand": "x",
    },
    {
        "id": "quant_uq8_4_floor", "section": "quantizer_unit", "kind": "quant",
        "label": "UQ8.4 floor", "name": "UQ8.4 floor", "top": "synth_quant_uq8_4_floor",
        "sources": QUANT_SOURCES, "acc_width": "", "mult_input_bits": "",
        "sum_frac": "", "shift": "", "ii": 1, "first_latency_periods": 1,
        "first_latency_edges": 1, "place_route": False, "operand": "x",
    },
    {
        "id": "quant_uq2_6_rne", "section": "quantizer_unit", "kind": "quant",
        "label": "UQ2.6 RNE", "name": "UQ2.6 RNE", "top": "synth_quant_uq2_6_rne",
        "sources": QUANT_SOURCES, "acc_width": "", "mult_input_bits": "",
        "sum_frac": "", "shift": "", "ii": 1, "first_latency_periods": 1,
        "first_latency_edges": 1, "place_route": False, "operand": "x",
    },
    {
        "id": "quant_uq1_15_to_uq1_7_rne", "section": "quantizer_unit", "kind": "quant",
        "label": "UQ1.15->UQ1.7 RNE", "name": "UQ1.15->UQ1.7 RNE",
        "top": "synth_quant_uq1_15_to_uq1_7_rne", "sources": QUANT_SOURCES,
        "acc_width": "", "mult_input_bits": "", "sum_frac": "", "shift": "",
        "ii": 1, "first_latency_periods": 1, "first_latency_edges": 1,
        "place_route": False, "operand": "x",
    },
]
BY_ID = {c["id"]: c for c in CONFIGS}

CSV_HEADER = [
    "section", "item_id", "kind", "label", "top", "part", "clock_ns", "clk_site",
    "stage", "lut", "ff", "dsp", "bram", "bram36_equiv", "acc_width",
    "mult_input_bits", "sum_frac", "shift", "ii", "first_latency_periods",
    "first_latency_edges", "wns_ns", "tns_ns", "setup_fail", "setup_total",
    "whs_ns", "ths_ns", "hold_fail", "hold_total", "wpws_ns", "pw_fail",
    "pw_total", "route_status", "route_complete", "routable_nets", "routed_nets",
    "routing_errors", "fail_endpoints", "hold_fail_endpoints", "key_path",
    "key_path_slack_ns", "key_path_levels", "reg2reg_slack_ns", "reg2reg_path",
    "reg2reg_levels", "operand_port_bits", "operand_fanout_cells", "dsp_cells",
    "div_mod_cells", "rtl_div_tokens", "rtl_mod_tokens", "constraint_exceptions",
    "status", "mapping_notes", "log_path", "report_dir",
]


def xdc_text() -> str:
    templ = (C.ROOT / "constraints" / "phase4a_ooc.template.xdc").read_text(encoding="utf-8")
    return templ.replace("@@PERIOD@@", f"{PERIOD_NS:.3f}")


def tcl_text(cfg: dict) -> str:
    srcs = " ".join("{" + f"src/{s}" + "}" for s in cfg["sources"])
    place_block = ""
    if cfg["place_route"]:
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
    # synthesis-only quantizer configuration: no opt/place/route stages
    log_event "SYNTH_ONLY_NOT_RUN opt/place/route"
'''
    body = r'''# generated by scripts/phase4a/synth4a.py for @@ID@@
set_param general.maxThreads @@THREADS@@
if {[file exists stage_status.txt]} { file delete stage_status.txt }
if {[file exists stage_failure.txt]} { file delete stage_failure.txt }
proc log_event {msg} {
    set fh [open stage_status.txt a]
    puts $fh $msg
    flush $fh
    close $fh
    puts "P4A_EVENT $msg"
}
proc opt_report {script} {
    if {[catch {uplevel 1 $script} err]} { puts "P4A_OPT_WARN $err" }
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
    puts $fh "stage=$stage top=@@TOP@@ kind=@@KIND@@ part=xc7a35tcpg236-1 clock_ns=@@PERIOD@@ clk_site=@@SITE@@"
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
    set div [get_cells -quiet -hier -filter {REF_NAME =~ *DIV*}]
    set modc [get_cells -quiet -hier -filter {REF_NAME =~ *MOD*}]
    set rem [get_cells -quiet -hier -filter {REF_NAME =~ *REM*}]
    puts $fh "div_cells=[llength $div]"
    puts $fh "mod_cells=[llength $modc]"
    puts $fh "rem_cells=[llength $rem]"
    set pbits [get_ports -quiet {@@OPERAND@@[*]}]
    puts $fh "operand_port_bits=[llength $pbits]"
    if {[llength $pbits] > 0} {
        if {[catch {set fo [llength [all_fanout -from $pbits -only_cells -flat]]} err]} {
            puts $fh "operand_fanout_cells=UNAVAILABLE error=$err"
        } else {
            puts $fh "operand_fanout_cells=$fo"
        }
        if {[catch {set nets [get_nets -quiet -of_objects $pbits]; puts $fh "operand_nets=[llength $nets]"} err]} {
            puts $fh "operand_nets=UNAVAILABLE error=$err"
        }
    }
    if {[catch {set fp [llength [get_timing_paths -from $pbits -max_paths 1]]} err]} {
        puts $fh "operand_timing_paths=UNAVAILABLE error=$err"
    } else {
        puts $fh "operand_timing_paths=$fp"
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
    puts "P4A_FAIL_ENDPOINT_EXPORT delay=$delay rows=$n error=$errmsg"
}
set failed 0
puts "P4A_RUN_REQUEST id=@@ID@@ top=@@TOP@@ kind=@@KIND@@ part=xc7a35tcpg236-1 mode=out_of_context period=@@PERIOD@@ clk_site=@@SITE@@"
if {[catch {
    log_event "BEGIN synth"
    read_verilog -sv [list @@SRC_LIST@@]
    read_xdc design.xdc
    puts "P4A_XDC_READ design.xdc"
    synth_design -top @@TOP@@ -part xc7a35tcpg236-1 -mode out_of_context -flatten_hierarchy none
    set_property HD.CLK_SRC @@SITE@@ [get_ports clk]
    puts "P4A_HD_CLK_SRC=[get_property HD.CLK_SRC [get_ports clk]]"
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
    body = (body.replace("@@ID@@", cfg["id"]).replace("@@TOP@@", cfg["top"])
                .replace("@@KIND@@", cfg["kind"]).replace("@@SRC_LIST@@", srcs)
                .replace("@@PERIOD@@", f"{PERIOD_NS:.3f}").replace("@@SITE@@", CLK_SITE)
                .replace("@@THREADS@@", str(MAX_THREADS)).replace("@@OPERAND@@", cfg["operand"])
                .replace("@@PLACE_BLOCK@@", place_block))
    return body


def rtl_div_mod_tokens(sources: list[str]) -> tuple[int, int]:
    div = mod = 0
    for s in sources:
        text = (C.ROOT / s).read_text(encoding="utf-8")
        text = re.sub(r"//.*", "", text)
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        text = re.sub(r"^\s*`.*$", "", text, flags=re.M)
        div += len(re.findall(r"(?<!/)/(?!/)", text))
        mod += len(re.findall(r"%", text))
    return div, mod


def sha256_file(p: Path) -> str:
    return C.sha256_file(p)


def stage_one(cfg: dict) -> tuple[Path, dict]:
    for s in cfg["sources"]:
        if not (C.ROOT / s).is_file():
            raise FileNotFoundError(s)
    short = SHORT_ROOT / cfg["id"]
    if short.exists():
        shutil.rmtree(short)
    (short / "src").mkdir(parents=True)
    dest = RUNS / cfg["id"]
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for s in cfg["sources"]:
        dst = short / "src" / s
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(C.ROOT / s, dst)
    (short / "design.xdc").write_text(xdc_text(), encoding="utf-8")
    (short / "run.tcl").write_text(tcl_text(cfg), encoding="utf-8")
    info = {
        "id": cfg["id"], "kind": cfg["kind"], "top": cfg["top"], "part": PART,
        "mode": "out_of_context", "period_ns": PERIOD_NS, "clk_site": CLK_SITE,
        "max_threads": MAX_THREADS, "place_route": cfg["place_route"],
        "sources": cfg["sources"], "source_sha256": {s: sha256_file(C.ROOT / s) for s in cfg["sources"]},
        "staged_at": C.now_iso(), "short_workdir": str(short),
        "command": [str(VIVADO_BAT), "-mode", "batch", "-nojournal", "-log", "vivado.log",
                    "-source", "run.tcl"],
    }
    (dest / "run_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return short, info


def run_one(cfg_id: str, force: bool = False) -> dict:
    cfg = BY_ID[cfg_id]
    dest = RUNS / cfg_id
    summary_path = dest / "summary.json"
    if summary_path.is_file() and not force:
        old = json.loads(summary_path.read_text(encoding="utf-8"))
        if old.get("finished"):
            print(f"[skip] {cfg_id} finished rc={old.get('rc')}", flush=True)
            return old
    short, info = stage_one(cfg)
    for fn in ("design.xdc", "run.tcl"):
        shutil.copy2(short / fn, dest / fn)
    t0 = time.time()
    timed_out = False
    cmd = info["command"]
    print(f"[run] {cfg_id} cwd={short}", flush=True)
    out = err = ""
    try:
        proc = subprocess.Popen(cmd, cwd=str(short), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ob, eb = proc.communicate(timeout=TIMEOUT_S)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            rc = -999
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               capture_output=True, timeout=60)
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
        f"cwd={short}\nargv={cmd}\nstarted={info['staged_at']}\nrc={rc}\n"
        f"duration_s={elapsed}\ntimed_out={timed_out}\n", encoding="utf-8")
    warn_lines = [ln for ln in (out + "\n" + err).splitlines()
                  if re.search(r"\b(WARNING|CRITICAL WARNING|ERROR)\b", ln)]
    (dest / "warnings.txt").write_text("\n".join(warn_lines) + "\n", encoding="utf-8")
    # copy all output files except staged sources and checkpoints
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
    # parse result
    timing_stage = "route" if cfg["place_route"] else "synth"
    util = parse_util(dest / f"{timing_stage}_util.rpt")
    timing = parse_timing_summary(dest / f"{timing_stage}_timing.rpt")
    if not cfg["place_route"]:
        t2 = parse_timing_summary(dest / "synth_timing.rpt")
        timing.update({k: v for k, v in t2.items() if k in ("wns_ns", "tns_ns", "setup_fail", "setup_total",
                                                              "whs_ns", "ths_ns", "hold_fail", "hold_total",
                                                              "wpws_ns", "pw_fail", "pw_total") and k not in timing})
    rs = parse_route_status(dest / "route_status.rpt") if cfg["place_route"] else {
        "route_status_present": False, "route_complete": False}
    rp = parse_path_report(dest / f"{timing_stage}_paths_max.rpt")
    rr = parse_path_report(dest / f"{timing_stage}_paths_reg2reg.rpt") if cfg["place_route"] else {}
    checks = parse_checks_txt(dest / f"{timing_stage}_design_checks.txt")
    fm = parse_meta_int(dest / "route_fail_endpoint_meta.txt") if cfg["place_route"] else {}
    hm = parse_meta_int(dest / "route_hold_fail_endpoint_meta.txt") if cfg["place_route"] else {}
    tcl_res = parse_meta_int(dest / "tcl_stage_result.txt")
    fail_txt = (dest / "stage_failure.txt").read_text(encoding="utf-8", errors="replace")[:1000] if (dest / "stage_failure.txt").exists() else ""
    route_complete = bool(cfg["place_route"] and rs.get("routable_nets") is not None
                          and rs.get("fully_routed_nets") == rs.get("routable_nets")
                          and rs.get("routing_errors") == 0)
    status = "PASS"
    if rc != 0 or tcl_res.get("failed", 1) != 0 or timed_out or fail_txt:
        status = "FAIL"
    if cfg["place_route"] and not route_complete:
        status = "FAIL"
    div_t, mod_t = rtl_div_mod_tokens(cfg["sources"])
    res = {
        "id": cfg["id"], "section": cfg["section"], "kind": cfg["kind"], "label": cfg["label"],
        "name": cfg["name"], "top": cfg["top"], "part": PART, "clock_ns": PERIOD_NS,
        "clk_site": CLK_SITE, "stage": ("synth_place_route" if cfg["place_route"] else "synthesis_only"),
        "rc": rc, "timed_out": timed_out, "duration_s": elapsed, "finished": True,
        "status": status, "timing_stage": timing_stage if timing else "",
        "util": util, "timing": timing, "route": rs,
        "route_complete": route_complete, "last_ok_stage": last_ok_stage(dest, cfg),
        "key_path": rp, "reg2reg": rr, "checks": checks,
        "fail_endpoints": fm.get("fail_endpoint_rows", 0),
        "hold_fail_endpoints": hm.get("fail_endpoint_rows", 0),
        "tcl_stage_result": tcl_res, "failure_text": fail_txt,
        "rtl_div_tokens": div_t, "rtl_mod_tokens": mod_t,
        "source_sha256": info["source_sha256"], "info": info,
        "config": {k: cfg[k] for k in ("acc_width", "mult_input_bits", "sum_frac", "shift",
                                        "ii", "first_latency_periods", "first_latency_edges",
                                        "place_route", "operand")},
    }
    summary_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"[done] {cfg_id} rc={rc} status={status} elapsed={elapsed}s "
          f"lut={util.get('lut')} ff={util.get('ff')} dsp={util.get('dsp')} bram={util.get('bram36_equiv')} "
          f"wns={timing.get('wns_ns')} route_complete={route_complete}", flush=True)
    return res


def last_ok_stage(dest: Path, cfg: dict) -> str:
    p = dest / "stage_status.txt"
    if not p.is_file():
        return ""
    stages = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        t = ln.strip()
        if t.startswith("OK "):
            stages.append(t[3:])
    return stages[-1] if stages else ""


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
    d["lutram"] = num(get(["LUT as Distributed RAM"]))
    d["lut_srl"] = num(get(["LUT as Shift Register"]))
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
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    in_block = False
    for ln in lines:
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
    m = re.search(r"timing constraints (are not met|are met)", path.read_text(encoding="utf-8", errors="replace"), re.I)
    if m:
        d["timing_constraints_text"] = m.group(0)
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
        if "=" in ln:
            k, v = ln.split("=", 1)
            k = k.strip()
            if k.startswith("  "):
                continue
            d[k.strip()] = v.strip()
    return d


def parse_meta_int(path: Path) -> dict:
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


def mapping_notes(cfg: dict, res: dict) -> str:
    if res["status"] != "PASS":
        return "FAILED; see failure_text/log; " + res.get("failure_text", "")[:120].replace("\n", " ")
    u, t, ck = res["util"], res["timing"], res["checks"]
    if cfg["kind"] == "dot":
        return (
            f"W={cfg['mult_input_bits']} input operands exposed as top ports a/b; accum width {cfg['acc_width']} = 2W+5; "
            f"sum frac {cfg['sum_frac']}, SHIFT={cfg['shift']}; II=1; first result after "
            f"{cfg['first_latency_periods']} periods ({cfg['first_latency_edges']} capture edges); "
            f"mapped DSP48E1={u.get('dsp')} LUT={u.get('lut')} FF={u.get('ff')} BRAM={u.get('bram36_equiv')}; "
            f"operand port bits={ck.get('operand_port_bits')} fanout cells={ck.get('operand_fanout_cells')} "
            f"timing paths from operand={ck.get('operand_timing_paths')}; div/mod cells={ck.get('div_cells')}/"
            f"{ck.get('mod_cells')}/{ck.get('rem_cells')}; standalone single-output micro-unit only, "
            f"not multiplied by 64 and not ranked against full-machine WNS; reg-to-reg path reported separately"
        )
    return (
        f"synthesis only (no place/route; stage=synth_estimate); registered wrapper valid latency=1 II=1; "
        f"top exposes full input x and all outputs; mapped DSP48E1={u.get('dsp')} LUT={u.get('lut')} "
        f"FF={u.get('ff')} BRAM={u.get('bram36_equiv')}; operand port bits={ck.get('operand_port_bits')} "
        f"fanout cells={ck.get('operand_fanout_cells')}; div/mod cells={ck.get('div_cells')}/"
        f"{ck.get('mod_cells')}/{ck.get('rem_cells')}; synthesis-only marked"
    )


def csv_row(cfg: dict, res: dict) -> list:
    res["rtl_div_tokens"], res["rtl_mod_tokens"] = rtl_div_mod_tokens(cfg["sources"])
    u, t, rs, kp, rr, ck = res["util"], res["timing"], res["route"], res["key_path"], res["reg2reg"], res["checks"]
    div_mod = (ck.get("div_cells") or "0")
    return [
        cfg["section"], cfg["id"], cfg["kind"], cfg["label"], cfg["top"], PART, f"{PERIOD_NS:.3f}",
        CLK_SITE, res["stage"], u.get("lut"), u.get("ff"), u.get("dsp"), u.get("bram36_equiv"),
        u.get("bram36_equiv"), cfg["acc_width"], cfg["mult_input_bits"], cfg["sum_frac"], cfg["shift"],
        cfg["ii"], cfg["first_latency_periods"], cfg["first_latency_edges"],
        t.get("wns_ns"), t.get("tns_ns"), t.get("setup_fail"), t.get("setup_total"),
        t.get("whs_ns"), t.get("ths_ns"), t.get("hold_fail"), t.get("hold_total"),
        t.get("wpws_ns"), t.get("pw_fail"), t.get("pw_total"),
        ("fully_routed" if res["route_complete"] else
         ("NOT_RUN_SYNTHESIS_ONLY" if not cfg["place_route"] else "route_incomplete")),
        res["route_complete"] if cfg["place_route"] else "", rs.get("routable_nets"),
        rs.get("fully_routed_nets"), rs.get("routing_errors"),
        res["fail_endpoints"] if cfg["place_route"] else "", res["hold_fail_endpoints"] if cfg["place_route"] else "",
        (f"{kp.get('from', '')} -> {kp.get('to', '')}" if kp else ""), kp.get("slack_ns"), kp.get("levels"),
        rr.get("slack_ns") if rr else "", (f"{rr.get('from', '')} -> {rr.get('to', '')}" if rr else ""),
        rr.get("levels") if rr else "", ck.get("operand_port_bits"), ck.get("operand_fanout_cells"),
        ck.get("dsp_cells"), div_mod, res["rtl_div_tokens"], res["rtl_mod_tokens"], "none: no false_path/multicycle/clock_group",
        res["status"], mapping_notes(cfg, res),
        C.rel(RUNS / cfg["id"] / "vivado.log"), C.rel(RUNS / cfg["id"]),
    ]


def main(args=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="comma-separated config ids")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--report-only", action="store_true", help="rebuild reports from existing summary.json without rerunning Vivado")
    a = ap.parse_args(args)
    ids = [x.strip() for x in a.only.split(",") if x.strip()] if a.only else [c["id"] for c in CONFIGS]
    for i in ids:
        if i not in BY_ID:
            raise ValueError(i)
    t0 = time.time()
    RUNS.mkdir(parents=True, exist_ok=True)
    results = []
    if a.report_only:
        ids = []
    if a.workers > 1 and len(ids) > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as ex:
            futs = {ex.submit(run_one, i, a.force): i for i in ids}
            for fut in concurrent.futures.as_completed(futs):
                i = futs[fut]
                try:
                    results.append(fut.result())
                except Exception as exc:
                    print(f"[FAIL] {i} exception={exc}", flush=True)
                    results.append({"id": i, "status": "FAIL", "exception": str(exc), "finished": True})
    else:
        for i in ids:
            results.append(run_one(i, a.force))
    # merge all available summaries into final report
    rows = []
    ok = True
    for cfg in CONFIGS:
        sp = RUNS / cfg["id"] / "summary.json"
        if sp.is_file():
            res = json.loads(sp.read_text(encoding="utf-8"))
            if res.get("status") != "PASS":
                ok = False
            res["rtl_div_tokens"], res["rtl_mod_tokens"] = rtl_div_mod_tokens(cfg["sources"])
            if a.report_only:
                C.write_json(sp, res)
            rows.append(csv_row(cfg, res))
    C.write_csv(C.REPORTS / "synth4a.csv", CSV_HEADER, rows)
    prev_summary = {}
    if a.report_only and (RUNS / "synth_summary.json").is_file():
        prev_summary = json.loads((RUNS / "synth_summary.json").read_text(encoding="utf-8"))
    elapsed = prev_summary.get("elapsed_s", round(time.time() - t0, 1)) if a.report_only else round(time.time() - t0, 1)
    summary = {
        "schema": "phase4a_synth_v1", "tool": "Vivado 2018.1",
        "part": PART, "period_ns": PERIOD_NS, "clk_site": CLK_SITE,
        "max_threads": MAX_THREADS,
        "xdc_template": "constraints/phase4a_ooc.template.xdc",
        "constraints": "create_clock 10.000 ns; nonclock input/output max/min 2.000 ns; no timing exceptions",
        "configs": len(CONFIGS), "rows": len(rows), "all_pass": ok and len(rows) == 8,
        "elapsed_s": elapsed,
        "elapsed_note": ("report-only rebuild preserves the full Vivado batch duration from the prior summary; "
                         "see runs/phase4a/synth_run_stdout.log" if a.report_only else
                         "full batch wall time of this invocation"),
        "note": ("Four dot versions are placed and routed with identical Default directives; four quantizers are "
                 "synthesis-only and marked accordingly. Standalone micro-units only; no x64 chip-area claim."),
    }
    C.write_json(RUNS / "synth_summary.json", summary)
    print(json.dumps(summary, indent=2), flush=True)
    if a.report_only:
        return 0 if ok and len(rows) == len(CONFIGS) else 1
    return 0 if (ok and len(rows) == len(CONFIGS) and all(i in ids for i in [c["id"] for c in CONFIGS])) or a.only else 1


if __name__ == "__main__":
    raise SystemExit(main())
