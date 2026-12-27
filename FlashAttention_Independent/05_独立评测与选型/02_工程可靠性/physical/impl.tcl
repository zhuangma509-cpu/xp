# Independent out-of-context build in a new working directory. No bitstream.
proc stage {s} {
    set fd [open phases.tsv a]
    puts $fd "[clock seconds]\t$s"
    close $fd
    puts "FA_PHASE $s"
}
proc reports {s routed} {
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
proc boundary {scope period} {
    set inputs [expr {$scope eq "bare" ? 175 : 32}]
    set outputs [expr {$scope eq "bare" ? 227 : 19}]
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1"} {error "device mismatch"}
    if {[llength [get_clocks]] != 1 || abs([get_property PERIOD [get_clocks clk]]-$period)>1e-5} {error "clock mismatch"}
    if {[llength [all_inputs]] != $inputs || [llength [all_outputs]] != $outputs} {error "port mismatch"}
    if {[get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {error "clock source mismatch"}
    puts "FA_BOUNDARY $scope $period $inputs $outputs BUFGCTRL_X0Y16"
}
proc fingerprint {} {
    set fd [open footprint.txt w]
    foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE}] {
        puts $fd [list C [get_property NAME $c] [get_property REF_NAME $c] [get_property LOC $c] [get_property BEL $c]]
    }
    foreach n [get_nets -hierarchical] {
        puts $fd [list N [get_property NAME $n] [string map [list "\n" " " "\r" " "] [get_property ROUTE $n]]]
    }
    close $fd
}
proc implement {scope period threads} {
    if {$scope ni {bare orig overlap} || $threads ni {1 4}} {error "bad arguments"}
    if {[version -short] ne "2025.2"} {error "unexpected version"}
    foreach dest {synth opt place route physopt reopen synth.dcp route.dcp final.dcp phases.tsv} {
        if {[file exists $dest]} {error "requires a fresh directory"}
    }
    stage prepare
    set_param general.maxThreads $threads
    puts "FA_THREADS [get_param general.maxThreads]"
    if {[get_param general.maxThreads] != $threads} {error "thread setting"}
    set f [open synth.f r]
    set sources [split [string trim [read $f]] "\n"]
    close $f
    if {[llength $sources] != 9} {error "nine RTL sources required"}
    set opts {}
    if {$scope eq "bare"} {
        set top flash_attention_top
        lappend opts -generic EXP_MODE=1
    } else {
        set top fa_sram_top
        lappend sources shell.sv
    }
    read_verilog -sv $sources
    read_xdc design.xdc
    stage synth
    synth_design -top $top -part xc7a35tcpg236-1 -mode out_of_context -flatten_hierarchy none {*}$opts
    set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
    boundary $scope $period
    reports synth 0
    write_checkpoint synth.dcp
    stage opt
    opt_design -directive Default
    reports opt 0
    stage place
    place_design -directive Default
    reports place 0
    stage route
    route_design -directive Default
    boundary $scope $period
    reports route 1
    write_checkpoint route.dcp
    close_design
    stage open_route
    open_checkpoint route.dcp
    boundary $scope $period
    stage physopt
    phys_opt_design -directive Default
    write_checkpoint final.dcp
    reports physopt 1
    close_design
    stage reopen
    open_checkpoint final.dcp
    boundary $scope $period
    reports reopen 1
    write_xdc reopen/active.xdc
    report_methodology -file reopen/methodology.rpt
    config_timing_analysis -enable_preset_clear_arcs true
    report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file reopen/extended.rpt
    set clr [get_pins -quiet -hierarchical -filter {REF_PIN_NAME == CLR || REF_PIN_NAME == PRE}]
    puts "PRE_OR_CLR_COUNT [llength $clr]"
    stage fingerprint
    fingerprint
    stage done
    puts "FA_IMPLEMENTATION_COMPLETE"
}
if {[catch {implement {*}$argv} msg]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
