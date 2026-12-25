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
    # Local 2018.1 adaptation: open_checkpoint leaves the live HD.CLK_SRC query empty even though the
    # checkpoint-embedded flash_attention_top_late.xdc declares BUFGCTRL_X0Y16. Reapply that same
    # property (no read_xdc, no create_clock) so optimization and restored-clock checks match the source run.
    set hd_now ""
    catch {set hd_now [get_property HD.CLK_SRC [get_ports clk]]}
    if {$hd_now eq ""} {
        puts "P361_HD_CLK_SRC_RESTORE expected=BUFGCTRL_X0Y16 source=checkpoint_late_xdc"
        set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
        set hd_now [get_property HD.CLK_SRC [get_ports clk]]
    }
    if {$hd_now ne "BUFGCTRL_X0Y16"} {error "wrong clock source: $hd_now"}
    if {[llength [get_ports *]] != 402 || [llength [all_outputs]] != 227 || [llength [all_inputs]] != 175} {
        error "interface width mismatch"
    }
    puts "P361_CONSTRAINTS step=$step part=$part top=[get_property NAME [current_design]] period=[get_property PERIOD $clk] clocks=[llength [get_clocks]] hd_clk_src=$hd_now ports=[llength [get_ports *]] outputs=[llength [all_outputs]] inputs=[llength [all_inputs]]"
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
