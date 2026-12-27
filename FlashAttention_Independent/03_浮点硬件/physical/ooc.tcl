# Adapted from common/baseline/fa350/vivado/ooc.tcl. Same constraints,
# device, hierarchy, stage sequence and thread cap. Small FP8 DUTs only.
set base [file dirname [file dirname [file normalize [info script]]]]
proc stage {s routed} {
    file mkdir $s
    report_utilization -file $s/route_util.rpt
    report_utilization -hierarchical -file $s/route_util_hier.rpt
    report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file $s/route_timing.rpt
    report_timing -delay_type max -max_paths 50 -nworst 1 -input_pins -file $s/route_paths_max.rpt
    report_timing -delay_type min -max_paths 20 -nworst 1 -input_pins -file $s/route_paths_min.rpt
    check_timing -verbose -file $s/route_check.rpt
    report_clocks -file $s/route_clocks.rpt
    report_exceptions -file $s/route_exceptions.rpt
    if {$routed} {
        report_route_status -file $s/route_status.rpt
        report_drc -file $s/route_drc.rpt
    }
}
proc boundary {ins outs} {
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1"} {error "part changed"}
    if {[llength [get_clocks]] != 1 || abs([get_property PERIOD [get_clocks clk]]-14.000)>1.0e-5} {error "clock mismatch"}
    if {[llength [all_inputs]] != $ins || [llength [all_outputs]] != $outs} {error "wrong I/O"}
    set hd [get_property HD.CLK_SRC [get_ports clk]]
    if {$hd eq ""} {set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]}
    if {[get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "wrong CLK_SRC"}
    puts "FP8_BOUNDARY clk=[get_property PERIOD [get_clocks clk]] in=$ins out=$outs src=[get_property HD.CLK_SRC [get_ports clk]]"
}
proc run {top} {
    global base
    set counts [dict create fp8_quant {20 10} fp8_mul {20 39} fp8_dot {30 53} fp8_qk {46 54}]
    lassign [dict get $counts $top] ins outs
    set part xc7a35tcpg236-1
    if {[version -short] ne "2025.2"} {error "Expected Vivado 2025.2"}
    puts "FP8_TOOL [version -short] [get_parts -quiet $part] $top"
    set f [open [file join $base rtl synth.f] r]
    set files [split [string trim [read $f]] "\n"]
    close $f
    if {[llength [lsort -unique $files]] != 4} {error "expected four RTL sources"}
    set sources {}
    foreach rel $files {
        set path [file join $base $rel]
        if {![file isfile $path]} {error "Missing source $rel"}
        lappend sources $path
    }
    foreach name {synth opt place route physopt reopen synth.dcp route.dcp result.dcp post_func.v} {
        if {[file exists $name]} {error "use a fresh directory ($name exists)"}
    }
    set_param general.maxThreads 4
    read_verilog -sv $sources
    read_xdc [file join $base physical design.xdc]
    synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy none
    set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
    boundary $ins $outs
    stage synth 0
    write_checkpoint synth.dcp
    opt_design -directive Default
    stage opt 0
    place_design -directive Default
    stage place 0
    route_design -directive Default
    boundary $ins $outs
    stage route 1
    write_checkpoint route.dcp
    close_design
    open_checkpoint route.dcp
    boundary $ins $outs
    phys_opt_design -directive Default
    write_checkpoint result.dcp
    stage physopt 1
    close_design
    open_checkpoint result.dcp
    boundary $ins $outs
    stage reopen 1
    write_verilog -mode funcsim post_func.v
    write_xdc reopen/active.xdc
    report_methodology -file reopen/methodology.rpt
    report_design_analysis -congestion -file reopen/congestion.rpt
    set fd [open reopen/primitives.tsv w]
    puts $fd "name\tref\tloc\tbel"
    foreach cell [get_cells -hier -filter {IS_PRIMITIVE}] {
        puts $fd "$cell\t[get_property REF_NAME $cell]\t[get_property LOC $cell]\t[get_property BEL $cell]"
    }
    close $fd
    puts "FP8_COMPLETE $top"
}
if {[catch {
    if {$argc != 1} {error "pass exactly one top name"}
    run [lindex $argv 0]
} message]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
