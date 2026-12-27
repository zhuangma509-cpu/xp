# Read-only DCP report + independent SDF exports only. Never save the loaded design.
if {[catch {
    set_param general.maxThreads 2
    if {[version -short] ne "2025.2"} {error "expected Vivado 2025.2"}
    open_checkpoint [lindex $argv 0]
    set core [get_cells core]
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1" ||
        [llength $core] != 1 || [llength [get_clocks]] != 1 ||
        abs([get_property PERIOD [get_clocks clk]]-11.5)>1e-5 ||
        [llength [all_inputs]] != 175 || [llength [all_outputs]] != 227} {error "wrong DCP"}
    puts "REOPEN [current_design] [get_property REF_NAME $core] [get_clocks]"
    foreach cmd {
        {report_pulse_width -limit 50000 -significant_digits 3 -file pulse.rpt}
        {write_sdf -mode timesim -process_corner slow full.sdf}
        {write_sdf -mode timesim -process_corner slow -cell core core.sdf}
        {write_sdf -mode timesim -process_corner slow -gzip packed.sdf}
    } {
        puts "COMMAND $cmd"
        if {[catch $cmd why]} {puts stderr "TASK_FAILED $cmd $why";puts stderr $::errorInfo}
    }
    close_design
    puts "REOPEN_END"
} why]} {puts stderr $::errorInfo;exit 1}
exit 0
