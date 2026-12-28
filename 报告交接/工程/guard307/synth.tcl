# OOC only. Run through run.py in a fresh work directory.
proc synthesize {period} {
    if {$period ni {11.5 12}} {error "bad period"}
    if {[file exists synth.dcp]} {error "requires a fresh work directory"}
    set fd [open tool_version.txt w]
    puts $fd [version]
    close $fd
    set_param general.maxThreads 4
    set f [open synth.f r]
    set sources [split [string trim [read $f]] "\n"]
    close $f
    if {$sources ne [list rtl/exp_rom_lut.v rtl/exp_rom_base2.v rtl/opt_exp_lane.v rtl/opt_sm.v rtl/p3_inv_unit.v rtl/div.sv rtl/wave.sv rtl/direct4.sv rtl/course381.sv]} {error "unexpected filelist"}
    read_verilog -sv $sources
    read_xdc period-$period.xdc
    synth_design -top flash_attention_top -generic EXP_MODE=1 -part xc7a35tcpg236-1 \
        -mode out_of_context -flatten_hierarchy none
    set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1"} {error "device mismatch"}
    if {[llength [get_clocks]] != 1 || abs([get_property PERIOD [get_clocks clk]] - $period) > 1e-5} {
        error "clock mismatch"
    }
    if {[llength [all_inputs]] != 175 || [llength [all_outputs]] != 227} {error "port count mismatch"}
    if {[get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "clock source mismatch"}
    report_utilization -file utilization.rpt
    report_utilization -hierarchical -file hierarchy.rpt
    report_clocks -file clocks.rpt
    check_timing -verbose -file check_timing.rpt
    report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file timing.rpt
    write_checkpoint synth.dcp
    close_design
    puts "FA06_OOC guard307 EXP_MODE=1 period=$period"
}
if {[catch {synthesize {*}$argv} msg]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
