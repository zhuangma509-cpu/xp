# Reopen each routed 14 ns DCP read-only. Keep every boundary constraint.
if {[catch {
    set_param general.maxThreads 2
    if {($argc < 2) || $argc % 2} {error "expected DCP NEW_OUTPUT pairs"}
    foreach {dcp dest} $argv {
        if {![file isfile $dcp] || [file exists $dest]} {error "not a fresh sweep"}
        open_checkpoint $dcp
        if {[get_property PART [current_design]] ne "xc7a35tcpg236-1" ||
           [get_property PERIOD [get_clocks clk]] != 14 ||
           [llength [all_inputs]] != 175 || [llength [all_outputs]] != 227} {error "boundary"}
        file mkdir $dest
        set fd [open $dest/dcp.sha w]
        puts $fd [exec sha256sum -- $dcp]
        close $fd
        config_timing_analysis -enable_preset_clear_arcs true
        foreach p {14 13 12 11} {
            if {$p!=14} {create_clock -name clk -period $p [get_ports clk]}
            if {[llength [get_clocks]]!=1 || [get_property PERIOD [get_clocks clk]]!=$p ||
             [get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "clock mismatch"}
            check_timing -verbose -file $dest/p$p.check
            write_xdc $dest/p$p.xdc
            report_timing_summary -delay_type min_max -report_unconstrained -file $dest/p$p.rpt
            report_timing -delay_type max -max_paths 4 -file $dest/p$p.path
        }
        close_design
        puts "SWEPT $dcp"
    }
} why]} {puts stderr $::errorInfo; exit 1}
exit 0
