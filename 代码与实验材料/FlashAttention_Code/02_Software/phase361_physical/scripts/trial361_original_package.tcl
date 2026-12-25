# Vivado 2018.1 candidate. Launch in a NEW work dir with -tclargs DCP A|B|C|D.
# Check the input SHA and stage externally BEFORE launch. Never edit original DCP.
proc snapshot361 {dir routed} {
    file mkdir $dir
    report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file $dir/route_timing.rpt
    report_timing -delay_type max -max_paths 50 -nworst 1 -input_pins -file $dir/route_paths_max.rpt
    report_timing -delay_type min -max_paths 20 -nworst 1 -input_pins -file $dir/route_paths_min.rpt
    check_timing -verbose -file $dir/route_check.rpt
    report_clocks -file $dir/route_clocks.rpt
    report_utilization -file $dir/route_util.rpt
    report_utilization -hierarchical -file $dir/route_util_hier.rpt
    if {$routed} {
        report_route_status -file $dir/route_status.rpt
        report_drc -file $dir/route_drc.rpt
    }
}
proc do361 {dcp step} {
    if {$step ni {A B C D}} {error "unsupported step"}
    if {![file isfile $dcp]} {error "DCP unavailable"}
    foreach f {before after result.dcp} {if {[file exists $f]} {error "reuse of old work dir"}}
    set_param general.maxThreads 4
    open_checkpoint $dcp
    set part [get_property PART [current_design]]
    set clk [get_clocks clk]
    if {$part ne "xc7a35tcpg236-1" || [llength $clk]!=1 || [llength [get_clocks]]!=1} {error "part or clock mismatch"}
    if {abs([get_property PERIOD $clk]-10.0)>0.00001} {error "wrong period"}
    if {[get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "wrong clock source"}
    puts "P361 INPUT $dcp STEP=$step PART=$part TOP=[current_design]"
    snapshot361 before [expr {$step in {A B}}]
    if {$step in {A B}} {
        if {[llength [get_nets -hierarchical -quiet -filter {ROUTE_STATUS == UNROUTED}]]} {error "input has unrouted nets; inspect route status"}
        puts "P361_BEGIN_PHYS"
        if {$step eq "A"} {phys_opt_design -directive Default} else {phys_opt_design -directive Explore}
        puts "P361_END_PHYS"
    } elseif {$step eq "C"} {
        route_design -directive Explore
    } else {
        place_design -directive Explore
        route_design -directive Default
    }
    write_checkpoint result.dcp
    snapshot361 after 1
    puts "P361_REPORTS_COMPLETE"
}
if {[catch {
    if {$argc!=2} {error "usage: DCP A|B|C|D"}
    do361 [file normalize [lindex $argv 0]] [lindex $argv 1]
} msg]} {
    puts stderr "P361_ERROR $msg"
    puts stderr $::errorInfo
    exit 1
}
exit 0
