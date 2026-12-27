# Launch inside a fresh output directory. Never opens a board or creates a bitstream.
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
proc boundary {} {
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1"} {error "part"}
    if {[llength [get_clocks]] != 1 || [get_property PERIOD [get_clocks clk]] != 14.000} {error "clock"}
    if {[llength [all_inputs]] != 32 || [llength [all_outputs]] != 19} {error "wrong ports"}
    if {[get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "clock source"}
}
proc implement {} {
    set_param general.maxThreads 4
    set sources {rtl/exp_rom_lut.v rtl/exp_rom_base2.v rtl/opt_exp_lane.v rtl/opt_sm.v rtl/p3_inv_unit.v rtl/div.sv rtl/wave.sv rtl/direct4.sv rtl/course381.sv shell.sv}
    read_verilog -sv $sources
    read_xdc design.xdc
    synth_design -top fa_sram_top -part xc7a35tcpg236-1 -mode out_of_context -flatten_hierarchy none
    set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
    boundary
    report_stage synth 0
    write_checkpoint synth.dcp
    opt_design -directive Default
    report_stage opt 0
    place_design -directive Default
    report_stage place 0
    route_design -directive Default
    boundary
    report_stage route 1
    write_checkpoint route.dcp
    close_design
    open_checkpoint route.dcp
    boundary
    phys_opt_design -directive Default
    write_checkpoint result.dcp
    report_stage physopt 1
    close_design
    open_checkpoint result.dcp
    boundary
    report_stage reopen 1
    write_xdc reopen/active.xdc
    report_methodology -file reopen/methodology.rpt
    config_timing_analysis -enable_preset_clear_arcs true
    report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file reopen/extended.rpt
    set clr [get_pins -quiet -hierarchical -filter {REF_PIN_NAME == CLR || REF_PIN_NAME == PRE}]
    puts "PRE_OR_CLR_COUNT [llength $clr]"
    set ram_cells [get_cells -hierarchical -filter {NAME =~ banks* && IS_PRIMITIVE}]
    set fd [open reopen/banks.tsv w]
    puts $fd "cell\tprimitive\tpins"
    foreach cell $ram_cells {
        puts $fd "[get_property NAME $cell]\t[get_property REF_NAME $cell]\t[get_property REF_PIN_NAME [get_pins -of_objects $cell]]"
    }
    close $fd
    puts "INTEGRATION_COMPLETE"
}
if {[catch {implement} msg]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
