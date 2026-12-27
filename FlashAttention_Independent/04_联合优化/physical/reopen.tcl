# vivado -mode batch -source reopen.tcl -tclargs probe|export|both DCP NEW_DIR ?DCP NEW_DIR ...?
# Input DCP stays read only. Use physical outputs from the same final stage.
proc probe_to {label objects} {
    puts "PROBE $label objects=[llength $objects]"
    if {![llength $objects]} {return}
    report_timing -to $objects -delay_type max -max_paths 10 -nworst 1 -input_pins -file ${label}_max.rpt
    report_timing -to $objects -delay_type min -max_paths 3 -nworst 1 -input_pins -file ${label}_min.rpt
}
proc measure_groups {} {
    set addresses [get_ports -quiet {sram_addr[*]}]
    if {[llength $addresses] != 88} {error "wrong number of address pins"}
    probe_to address $addresses
    probe_to control [get_ports -quiet {sram_en[*] sram_wr_mode done busy}]
    probe_to wrdata [get_ports -quiet {sram_wdata[*]}]
    # Denominator can map to LUTRAM, FDRE, or a DSP's output register.
    probe_to denom [get_cells -quiet -hier -filter {NAME =~ *denom_reg* && (REF_NAME =~ RAM* || REF_NAME =~ FD*) && IS_PRIMITIVE == 1}]
    probe_to product [get_cells -quiet -hier -filter {(NAME =~ *dprod* || NAME =~ */ds) && (REF_NAME =~ DSP* || REF_NAME =~ FD*) && IS_PRIMITIVE == 1}]
    probe_to counts [get_cells -quiet -hier -filter {NAME =~ *reads_reg* && REF_NAME =~ FD*}]
    report_high_fanout_nets -max_nets 30 -file fanout.rpt
    report_timing -delay_type max -max_paths 50 -nworst 1 -input_pins -file route_paths_max.rpt
    report_timing -delay_type min -max_paths 20 -nworst 1 -input_pins -file route_paths_min.rpt
}
proc export_models {} {
    write_verilog -mode funcsim post_func.v
    write_verilog -mode timesim -sdf_anno false post_time.v
    write_sdf -mode timesim -process_corner slow post_time.sdf
    write_sdf -mode timesim -process_corner fast post_time_fast.sdf
    foreach f {post_func.v post_time.v post_time.sdf post_time_fast.sdf} {
        if {![file isfile $f] || [file size $f] == 0} {error "empty $f"}
    }
}
if {[catch {
    if {$argc < 3 || !($argc % 2) || [lindex $argv 0] ni {probe export both}} {
        error "usage: probe|export|both DCP NEW_DIR ?DCP NEW_DIR ...?"
    }
    set mode [lindex $argv 0]
    set root [pwd]
    set_param general.maxThreads 4
    foreach {dcp out} [lrange $argv 1 end] {
        set dcp [file normalize $dcp]
        if {![file isfile $dcp] || [file exists $out]} {error "missing checkpoint $dcp or existing $out"}
        file mkdir $out
        cd $out
        open_checkpoint $dcp
        if {[get_property PART [current_design]] ne "xc7a35tcpg236-1" ||
            [llength [get_clocks]] != 1 || abs([get_property PERIOD [get_clocks clk]] - 14.0)>1e-5 ||
            [llength [all_inputs]] != 175 || [llength [all_outputs]] != 227 ||
            [get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {
            error "not the agreed OOC boundary"
        }
        set digest [open input.sha256 w]
        puts $digest [exec sha256sum -- $dcp]
        close $digest
        if {$mode in {probe both}} {measure_groups}
        if {$mode in {export both}} {export_models}
        close_design
        puts "DONE $mode $dcp [pwd]"
        cd $root
    }
} why]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
