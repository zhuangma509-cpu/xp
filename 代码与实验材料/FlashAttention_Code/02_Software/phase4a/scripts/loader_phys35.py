#!/usr/bin/env python3
"""Supplemental Vivado OOC flow for standalone phase2_loader (Stage D/F loader cross-check)."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import physical35 as P
import common35 as C

ROOT = P.ROOT
PHYS = ROOT / "runs" / "physical_loader"
SHORT_ROOT = P.SHORT_ROOT
TOP = "phase2_loader"
PART = P.PART
CLK_SITE = P.CLK_SITE
MAX_THREADS = P.MAX_THREADS
TIMEOUT_S = P.TIMEOUT_S
VIVADO_BAT = P.VIVADO_BAT

CONFIGS = {
    "loader_v2_10ns": ("V2", "rtl/phase2/phase2_loader.v", 10.0),
    "loader_v3_10ns": ("V3", "rtl/phase35/phase2_loader_ram.v", 10.0),
    "loader_v2_20ns": ("V2", "rtl/phase2/phase2_loader.v", 20.0),
    "loader_v3_20ns": ("V3", "rtl/phase35/phase2_loader_ram.v", 20.0),
}


def tcl_text(exp_id: str, src: str, period: float) -> str:
    return f'''# supplemental standalone loader Vivado OOC run for {exp_id}
set_param general.maxThreads {MAX_THREADS}
if {{[file exists stage_status.txt]}} {{ file delete stage_status.txt }}
if {{[file exists stage_failure.txt]}} {{ file delete stage_failure.txt }}
proc log_event {{msg}} {{
    set fh [open stage_status.txt a]
    puts $fh $msg
    flush $fh
    close $fh
    puts "P35_EVENT $msg"
}}
proc opt_report {{script}} {{
    if {{[catch {{uplevel 1 $script}} err]}} {{ puts "P35_OPT_WARN $err" }}
}}
proc snapshot {{stage}} {{
    puts "P35_SNAPSHOT_BEGIN $stage"
    report_utilization -file ${{stage}}_util.rpt
    report_utilization -hierarchical -file ${{stage}}_util_hier.rpt
    opt_report {{report_ram_utilization -file ${{stage}}_ram.rpt}}
    report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file ${{stage}}_timing.rpt
    report_timing -delay_type max -max_paths 15 -sort_by slack -input_pins -file ${{stage}}_paths_max.rpt
    report_timing -delay_type min -max_paths 15 -sort_by slack -input_pins -file ${{stage}}_paths_min.rpt
    check_timing -verbose -file ${{stage}}_check.rpt
    report_clocks -file ${{stage}}_clocks.rpt
    opt_report {{report_drc -file ${{stage}}_drc.rpt}}
    # report_qor is not available in Vivado 2018.1; probed and omitted.
    opt_report {{report_clock_utilization -file ${{stage}}_clock_util.rpt}}
    write_checkpoint -force ${{stage}}.dcp
    puts "P35_SNAPSHOT_END $stage"
}}
proc custom_checks {{tag}} {{
    set fh [open ${{tag}}_design_checks.txt w]
    puts $fh "tag=$tag top={TOP} part={PART} mode=out_of_context requested_prefetch=1 period={period:.3f}"
    puts $fh "current_design=[get_property NAME [current_design]]"
    if {{[catch {{set dp [get_property PART [current_design]]}} err]}} {{ puts $fh "design_part=UNAVAILABLE error=$err" }} else {{ puts $fh "design_part=$dp" }}
    set clk [get_clocks -quiet clk]
    puts $fh "clk_count=[llength $clk]"
    if {{[llength $clk] > 0}} {{
        puts $fh "clk_period_ns=[get_property PERIOD $clk]"
        puts $fh "clk_sources=SEE_clocks_rpt"
    }}
    if {{[catch {{puts $fh "hd_clk_src=[get_property HD.CLK_SRC [get_ports clk]]"}} err]}} {{ puts $fh "hd_clk_src=UNAVAILABLE error=$err" }}
    set iobs [get_cells -quiet -hier -filter {{REF_NAME =~ IBUF* || REF_NAME =~ OBUF* || REF_NAME =~ IOBUF* || REF_NAME =~ OBUFT*}}]
    puts $fh "io_buffer_cells=[llength $iobs]"
    foreach ref {{FDRE FDCE FDSE FDPE LUT1 LUT2 LUT3 LUT4 LUT5 LUT6 RAM32M RAM32X1D RAM64X1D RAM64M RAM128X1D RAM128X1S RAMB18E1 RAMB36E1 SRL16E SRLC32E}} {{
        puts $fh "prim_${{ref}}=[llength [get_cells -quiet -hier -filter "REF_NAME == $ref"]]"
    }}
    close $fh
}}
proc record_fail {{stage err}} {{
    puts "P35_STAGE_FAIL $stage $err"
    puts "P35_ERRORINFO_BEGIN"
    puts $::errorInfo
    puts "P35_ERRORINFO_END"
    set fh [open stage_failure.txt a]
    puts $fh "STAGE=$stage"
    puts $fh "ERROR=$err"
    puts $fh "ERRORINFO_BEGIN"
    puts $fh $::errorInfo
    puts $fh "ERRORINFO_END"
    flush $fh
    close $fh
    log_event "FAIL $stage"
}}
array set st {{synth NOT_RUN opt NOT_RUN place NOT_RUN route NOT_RUN}}
set failed 0
puts "P35_RUN_REQUEST id={exp_id} top={TOP} part={PART} mode=out_of_context prefetch=1 period={period:.3f} clk_site={CLK_SITE}"
if {{[catch {{
    log_event "BEGIN synth"
    read_verilog -sv [list {{src/{src}}}]
    read_xdc design.xdc
    puts "P35_XDC_READ design.xdc"
    synth_design -top {TOP} -part {PART} -mode out_of_context -flatten_hierarchy none -generic ENABLE_PREFETCH=1
    set_property HD.CLK_SRC {CLK_SITE} [get_ports clk]
    puts "P35_HD_CLK_SRC=[get_property HD.CLK_SRC [get_ports clk]]"
    custom_checks synth
    snapshot synth
}} err]}} {{
    record_fail synth $err
    set failed 1
}} else {{
    set st(synth) OK
    log_event "OK synth"
}}
if {{!$failed}} {{
    if {{[catch {{
        log_event "BEGIN opt"
        opt_design -directive Default
        custom_checks opt
        snapshot opt
    }} err]}} {{
        record_fail opt $err
        set failed 1
    }} else {{
        set st(opt) OK
        log_event "OK opt"
    }}
}}
if {{!$failed}} {{
    if {{[catch {{
        log_event "BEGIN place"
        place_design -directive Default
        custom_checks place
        opt_report {{report_design_analysis -congestion -file place_congestion.rpt}}
        opt_report {{report_high_fanout_nets -timing -load_types -max_nets 25 -file place_high_fanout.rpt}}
        snapshot place
    }} err]}} {{
        record_fail place $err
        set failed 1
    }} else {{
        set st(place) OK
        log_event "OK place"
    }}
}}
if {{!$failed}} {{
    if {{[catch {{
        log_event "BEGIN route"
        route_design -directive Default
        custom_checks route
        report_route_status -file route_status.rpt
        opt_report {{report_design_analysis -congestion -file route_congestion.rpt}}
        opt_report {{report_high_fanout_nets -timing -load_types -max_nets 25 -file route_high_fanout.rpt}}
        snapshot route
    }} err]}} {{
        record_fail route $err
        set failed 1
    }} else {{
        set st(route) OK
        log_event "OK route"
    }}
}}
foreach s {{synth opt place route}} {{
    if {{$st($s) eq "NOT_RUN"}} {{ log_event "NOT_RUN $s" }}
}}
set hf [open tcl_stage_result.txt w]
puts $hf "synth=$st(synth)"
puts $hf "opt=$st(opt)"
puts $hf "place=$st(place)"
puts $hf "route=$st(route)"
puts $hf "failed=$failed"
close $hf
if {{$failed}} {{ exit 2 }} else {{ exit 0 }}
'''


def parse_design_checks(path: Path) -> dict:
    d = {}
    if not path.exists():
        return d
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def run_one(exp_id: str, force: bool = False) -> dict:
    ver, src, period = CONFIGS[exp_id]
    dest = PHYS / exp_id
    summary_path = dest / "summary.json"
    if summary_path.exists() and not force:
        try:
            old = json.loads(summary_path.read_text(encoding="utf-8"))
            if old.get("finished") and old.get("rc") in (0, 2):
                print(f"[skip] {exp_id} already finished rc={old.get('rc')}", flush=True)
                return old
        except Exception:
            pass
    manifest = C.load_manifest(ver)
    want = manifest["source_sha256"].get(src)
    got = P.sha256_file(ROOT / src)
    if want != got:
        raise RuntimeError(f"{exp_id}: source hash mismatch {src}: want={want} got={got}")
    short = SHORT_ROOT / exp_id
    if short.exists():
        shutil.rmtree(short)
    short.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.iterdir():
        if old.is_file():
            old.unlink()
        else:
            shutil.rmtree(old)
    dst = short / "src" / src
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / src, dst)
    (short / "design.xdc").write_text(P.xdc_text(period), encoding="utf-8")
    (short / "run.tcl").write_text(tcl_text(exp_id, src, period), encoding="utf-8")
    info = {
        "id": exp_id, "version": ver, "source": src, "source_sha256": got,
        "top": TOP, "part": PART, "mode": "out_of_context", "prefetch": 1,
        "period_ns": period, "clk_site": CLK_SITE, "max_threads": MAX_THREADS,
        "staged_at": P.now_iso(), "short_workdir": str(short),
        "command": [str(VIVADO_BAT), "-mode", "batch", "-nojournal", "-log", "vivado.log", "-source", "run.tcl"],
        "note": "standalone supplemental loader OOC run (Stage D/F loader mapping cross-check); formal top remains flash_attention_top",
    }
    (short / "run_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    (dest / "run_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    shutil.copy2(short / "design.xdc", dest / "design.xdc")
    shutil.copy2(short / "run.tcl", dest / "run.tcl")
    t0 = time.time()
    timed_out = False
    cmd = info["command"]
    print(f"[run] {exp_id} cwd={short}", flush=True)
    try:
        proc = subprocess.Popen(cmd, cwd=str(short), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out_b, err_b = proc.communicate(timeout=TIMEOUT_S)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            rc = -999
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=60)
            except Exception:
                pass
            try:
                out_b, err_b = proc.communicate(timeout=60)
            except Exception:
                out_b, err_b = b"", b""
    except OSError as exc:
        rc = -998
        out_b, err_b = b"", f"OSError: {exc}".encode("utf-8")
    elapsed = round(time.time() - t0, 1)
    (dest / "vivado.stdout.log").write_text(out_b.decode("utf-8", "replace"), encoding="utf-8", errors="replace")
    (dest / "vivado.stderr.log").write_text(err_b.decode("utf-8", "replace"), encoding="utf-8", errors="replace")
    (dest / "command.txt").write_text(
        f"cwd={short}\nargv={cmd}\nstarted={info['staged_at']}\nrc={rc}\nduration_s={elapsed}\ntimed_out={timed_out}\n", encoding="utf-8")
    for f in short.iterdir():
        if f.name == "src":
            continue
        if f.is_file():
            shutil.copy2(f, dest / f.name)
        elif f.is_dir():
            target = dest / f.name
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(f, target)
    # Parse stages using shared parsers.
    stages = {}
    for s in ("synth", "opt", "place", "route"):
        util = P.parse_util(dest / f"{s}_util.rpt")
        timing = P.parse_timing_summary(dest / f"{s}_timing.rpt")
        chk = P.parse_check(dest / f"{s}_check.rpt")
        checks = parse_design_checks(dest / f"{s}_design_checks.txt")
        drc = P.parse_drc(dest / f"{s}_drc.rpt")
        stages[s] = {"util": util, "timing": timing, "check": chk, "design_checks": checks, "drc": drc}
    # Stage status from tcl_stage_result.
    st = {}
    resf = dest / "tcl_stage_result.txt"
    if resf.exists():
        for ln in resf.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                st[k.strip()] = v.strip()
    route_util = stages["route"]["util"]
    route_timing = stages["route"]["timing"]
    rs = P.parse_route_status(dest / "route_status.rpt")
    wns = route_timing.get("wns_ns")
    whs = route_timing.get("whs_ns")
    route_complete = bool(st.get("route") == "OK" and rs.get("routable_nets") is not None
                          and rs.get("fully_routed_nets") == rs.get("routable_nets")
                          and rs.get("routing_errors") == 0)
    route_timing_met = bool(isinstance(wns, (int, float)) and isinstance(whs, (int, float))
                            and wns >= 0 and whs >= 0 and route_timing.get("tns_ns") == 0
                            and route_timing.get("ths_ns") == 0
                            and route_timing.get("setup_fail") == 0 and route_timing.get("hold_fail") == 0
                            and isinstance(route_timing.get("wpws_ns"), (int, float)) and route_timing.get("wpws_ns") >= 0
                            and route_timing.get("tpws_ns") == 0 and route_timing.get("pw_fail") == 0
                            and route_timing.get("timing_constraints_text", "").lower() == "timing constraints are met"
                            and route_timing.get("unconstrained_table_rows") == 0)
    check_ok, check_issues = P.check_timing_clean(stages["route"]["check"])
    drc_blocking = stages["route"]["drc"].get("drc_blocking")
    summary = {
        "id": exp_id, **info, "finished": True, "rc": rc, "timed_out": timed_out,
        "duration_s": elapsed, "stage_status": st, "stages": stages,
        "route_status": rs,
        "route_util": route_util,
        "route_timing": route_timing,
        "failure": P.parse_failure(dest / "stage_failure.txt"),
        "route_complete": route_complete,
        "route_timing_met": route_timing_met,
        "route_check_clean": check_ok, "route_check_issues": check_issues,
        "route_drc_blocking": drc_blocking,
        "ooc_pass": bool(route_complete and route_timing_met and check_ok and drc_blocking == 0),
    }
    (dest / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"[done] {exp_id} rc={rc} elapsed={elapsed}s route_complete={summary['route_complete']} "
          f"WNS={wns} WHS={whs} RAM32M={route_util.get('ram32m')} FF={route_util.get('ff')}", flush=True)
    return summary


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="append", default=[])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    ids = args.run or list(CONFIGS)
    for eid in ids:
        run_one(eid, force=args.force)


if __name__ == "__main__":
    main()
