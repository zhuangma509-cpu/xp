# Run in a new directory with Vivado batch mode. Optional argument: check.
set base [file dirname [file normalize [info script]]]
proc report_stage {s routed} {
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
proc check_boundary {inputs} {
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1"} {error "part changed"}
    if {[llength [get_clocks]] != 1 || abs([get_property PERIOD [get_clocks clk]]-14.000)>1.0e-5} {error "clock mismatch"}
    if {[llength [all_inputs]] != $inputs || [llength [all_outputs]] != 227} {error "wrong I/O"}
    set hd [get_property HD.CLK_SRC [get_ports clk]]
    if {$hd eq ""} {set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]}
    if {[get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "wrong CLK_SRC"}
}
proc run {dry} {
    global base
    source [file join $base files.tcl]
    set inputs 175
    source [file join $base post.tcl]
    if {$dry} {return}
    puts "TOOL [version -short]"
    puts "DEVICE [get_parts -quiet xc7a35tcpg236-1]" 
    foreach dest {synth opt place route physopt reopen synth.dcp route.dcp result.dcp} {
        if {[file exists $dest]} {error "use a new output directory ($dest exists)"}
    }
    set_param general.maxThreads 4
    read_verilog -sv $sources
    read_xdc $xdc
    set opts {}
    foreach generic $generics {lappend opts -generic $generic}
    synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy none {*}$opts
    set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
    check_boundary $inputs
    report_stage synth 0
    write_checkpoint synth.dcp
    opt_design -directive Default
    report_stage opt 0
    place_design -directive Default
    report_stage place 0
    route_design -directive Default
    check_boundary $inputs
    report_stage route 1
    write_checkpoint route.dcp
    close_design
    open_checkpoint route.dcp
    check_boundary $inputs
    phys_opt_design -directive Default
    write_checkpoint result.dcp
    report_stage physopt 1
    close_design
    open_checkpoint result.dcp
    check_boundary $inputs
    report_stage reopen 1
    simulation_exports
    foreach id {REQP-1839 REQP-1840} {set_property MAX_MESSAGES 10000 [get_drc_checks $id]}
    report_drc -file reopen/expanded_drc.rpt
    foreach script {cascade.tcl dsp_direct.tcl preset.tcl} {
        source -notrace [file join $base $script]
    }
    puts "COMPLETE reports only. Inspect route_status, DRC, checks and min_max before claiming timing."
}
if {[catch {
    if {$argc>1 || ($argc==1 && [lindex $argv 0] ne "check")} {error "optional argument: check"}
    run [expr {$argc==1}]
} message]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
