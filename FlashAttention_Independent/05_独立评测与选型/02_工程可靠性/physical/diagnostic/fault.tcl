# Diagnostic replay only. No change of constraints or netlist before phys_opt.
proc check {scope period} {
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1"} {error "wrong part"}
    if {[llength [get_clocks]] != 1 || [get_property PERIOD [get_clocks clk]] != $period} {error "wrong clock"}
    if {[get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "clock source"}
    set ni [expr {$scope eq "shell" ? 32 : 175}]
    set no [expr {$scope eq "shell" ? 19 : 227}]
    if {[llength [all_inputs]]!=$ni || [llength [all_outputs]]!=$no} {error "port count"}
    puts "BOUNDARY $scope $period $ni $no BUFGCTRL_X0Y16"
}
proc snapshot {stage} {
    file mkdir $stage
    report_timing_summary -delay_type min_max -report_unconstrained -max_paths 10 -file $stage/route_timing.rpt
    report_route_status -file $stage/route_status.rpt
    report_utilization -file $stage/route_util.rpt
    report_exceptions -file $stage/route_exceptions.rpt
    check_timing -verbose -file $stage/route_check.rpt
    write_xdc $stage/active.xdc
}
proc run {scope period threads method} {
    set_param general.maxThreads $threads
    puts "DIAG_THREADS [get_param general.maxThreads]"
    if {[get_param general.maxThreads]!=$threads} {error "threads"}
    open_checkpoint route.dcp
    check $scope $period
    snapshot before
    puts "DIAG_BEGIN $method"
    switch -- $method {
        standard {phys_opt_design -directive Default}
        pin {phys_opt_design -critical_pin_opt}
        place {phys_opt_design -placement_opt}
        route {phys_opt_design -routing_opt}
        restruct {phys_opt_design -restruct_opt}
        critical {phys_opt_design -critical_cell_opt}
        default {error "bad method"}
    }
    write_checkpoint diagnostic.dcp
    close_design
    open_checkpoint diagnostic.dcp
    check $scope $period
    snapshot after
    report_drc -file after/route_drc.rpt
    puts "DIAG_REOPEN_COMPLETE"
}
if {[catch {run {*}$argv} e]} {puts stderr $::errorInfo;exit 1}
exit 0
