# Run on the reopened post-phys-opt checkpoint. No bitstream or hardware access.
proc simulation_exports {} {
    if {[get_property NAME [current_design]] eq ""} {error "No active design"}
    puts "EXPORT [version -short] [get_property PART [current_design]]"
    write_verilog -mode funcsim post_func.v
    write_verilog -mode timesim -sdf_anno false post_time.v
    write_sdf -mode timesim -process_corner slow post_time.sdf
    write_sdf -mode timesim -process_corner fast post_time_fast.sdf
    write_sdf -mode timesim -multithread 4 -process_corner slow threaded.sdf
    write_sdf -mode timesim -multithread 4 -process_corner fast threaded_fast.sdf
    foreach path {post_func.v post_time.v post_time.sdf post_time_fast.sdf} {
        if {![file isfile $path] || ![file size $path]} {error "missing export $path"}
    }
    write_xdc reopen/active.xdc
    foreach report {
        {report_design_analysis -congestion -file reopen/congestion.rpt}
        {report_methodology -file reopen/methodology.rpt}
        {report_clock_utilization -file reopen/clock_util.rpt}
        {report_high_fanout_nets -max_nets 30 -file reopen/fanout.rpt}
    } {
        if {[catch $report msg]} {puts "OPTIONAL REPORT FAILED $report -> $msg"}
    }
    puts "SIM_EXPORT_COMPLETE"
}
