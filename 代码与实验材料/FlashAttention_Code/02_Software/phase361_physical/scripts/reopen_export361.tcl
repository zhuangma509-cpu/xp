# Phase-3.6.1 read-only reopen/export for a routed checkpoint in a fresh Vivado process.
# Usage: vivado -mode batch -nojournal -log vivado.log -source reopen_export361.tcl -tclargs <dcp> <outdir>
proc opt_report {script} {
    if {[catch {uplevel 1 $script} err]} { puts "P361_EXPORT_WARN $err" }
}
proc export_paths_csv {kind delay_type slack_limit csv meta} {
    set fh [open $csv w]
    puts $fh "endpoint_pin,startpoint_pin,slack_ns,slack_display_ns,requirement_ns,logic_levels,data_path_delay_ns,path_group"
    set n 0
    set errmsg ""
    set paths [list]
    if {[catch {
        set paths [get_timing_paths -delay_type $delay_type -slack_lesser_than $slack_limit -nworst 1 -max_paths 100000]
    } err]} {
        set errmsg $err
    }
    foreach tp $paths {
        set ep ""; catch {set ep [get_property ENDPOINT_PIN $tp]}
        set sp ""; catch {set sp [get_property STARTPOINT_PIN $tp]}
        set sl 0.0; catch {set sl [get_property SLACK $tp]}
        set req ""; catch {set req [get_property REQUIREMENT $tp]}
        set ll ""; catch {set ll [get_property LOGIC_LEVELS $tp]}
        set dly ""; catch {set dly [get_property DATAPATH_DELAY $tp]}
        set pg ""; catch {set pg [get_property PATH_GROUP $tp]}
        puts $fh [join [list $ep $sp [format "%.6f" $sl] [format "%.3f" $sl] $req $ll $dly $pg] ","]
        incr n
    }
    close $fh
    set mf [open $meta w]
    puts $mf "kind=$kind"
    puts $mf "delay_type=$delay_type"
    puts $mf "slack_lesser_than=$slack_limit"
    puts $mf "rows=$n"
    puts $mf "export_command=get_timing_paths -delay_type $delay_type -slack_lesser_than $slack_limit -nworst 1 -max_paths 100000"
    puts $mf "export_error=$errmsg"
    catch {puts $mf "hd_clk_src=[get_property HD.CLK_SRC [get_ports clk]]"}
    close $mf
    puts "P361_EXPORT_PATHS kind=$kind rows=$n error=$errmsg"
}
proc net_fanout {net} {
    set n 0
    if {[catch {set n [llength [get_pins -quiet -of_objects $net -filter {DIRECTION == IN}]]} err]} {
        catch {set n [expr {max(0, [llength [get_pins -quiet -of_objects $net]] - 1)}]}
    }
    return $n
}
proc start_struct {tp} {
    set sp ""; catch {set sp [get_property STARTPOINT_PIN $tp]}
    set sc ""; set sref ""; set sloc ""; set sq ""; set snet ""; set sfo ""
    if {[catch {
        set pp [get_pins -quiet $sp]
        set sc [get_cells -quiet -of_objects $pp]
        if {$sc ne ""} {
            set sref [get_property REF_NAME $sc]
            catch {set sloc [get_property LOC $sc]}
            set outs [get_pins -quiet -of_objects $sc -filter {DIRECTION == OUT}]
            if {[llength $outs] > 0} {
                set sq [get_property NAME [lindex $outs 0]]
                set nets [get_nets -quiet -of_objects [lindex $outs 0]]
                if {[llength $nets] > 0} {
                    set snet [get_property NAME [lindex $nets 0]]
                    set sfo [net_fanout [lindex $nets 0]]
                }
            }
        }
    } err]} {}
    return [list $sp $sc $sref $sloc $sq $snet $sfo]
}
proc export_key_struct {file} {
    set fh [open $file w]
    puts $fh "rank,slack_ns,startpoint_pin,start_cell,start_ref,start_loc,start_out_pin,start_net,start_net_fanout,endpoint_pin,end_cell,end_ref,end_loc"
    set rank 0
    foreach tp [get_timing_paths -delay_type max -max_paths 20 -nworst 1] {
        incr rank
        set sl ""; catch {set sl [get_property SLACK $tp]}
        set ep ""; catch {set ep [get_property ENDPOINT_PIN $tp]}
        lassign [start_struct $tp] sp sc sref sloc sq snet sfo
        set ec ""; set eref ""; set eloc ""
        catch {
            set epp [get_pins -quiet $ep]
            set ec [get_cells -quiet -of_objects $epp]
            if {$ec ne ""} {
                set eref [get_property REF_NAME $ec]
                catch {set eloc [get_property LOC $ec]}
                set ec [get_property NAME $ec]
            }
        }
        puts $fh [join [list $rank [format "%.3f" $sl] $sp $sc $sref $sloc $sq $snet $sfo $ep $ec $eref $eloc] ","]
    }
    close $fh
}
proc export_pending_row_nets {file} {
    set fh [open $file w]
    puts $fh "net_name,driver_pin,fanout,loads"
    foreach n [lsort [get_nets -quiet -hier -filter {NAME =~ *pending_row*}]] {
        set nm [get_property NAME $n]
        set dp ""; catch {set dp [get_property NAME [get_pins -quiet -of_objects $n -filter {DIRECTION == OUT}]]}
        set fo [net_fanout $n]
        set loads {}
        catch {foreach lp [get_pins -quiet -of_objects $n -filter {DIRECTION == IN}] { lappend loads [get_property NAME $lp] }}
        puts $fh "$nm\t$dp\t$fo\t[join [lsort $loads] {;}]"
    }
    close $fh
}
proc export_directed {} {
    set h_d [get_pins -quiet -hier -filter {NAME =~ *u_backend/head_reg*/D || NAME =~ *u_backend/fifo_count_reg*/D || NAME =~ *u_backend/fifo_rd_reg*/D || NAME =~ *u_backend/fifo_wr_reg*/D}]
    set h_q [get_pins -quiet -hier -filter {NAME =~ *u_backend/head_reg*/Q}]
    set r_d [get_pins -quiet -hier -filter {NAME =~ *u_loader*g_lane*addr_r_reg*/D || NAME =~ *u_loader*q_base_r_reg*/D || NAME =~ *u_loader*k_base_r_reg*/D || NAME =~ *u_loader*v_base_r_reg*/D}]
    set r_q [get_pins -quiet -hier -filter {NAME =~ *u_loader*g_lane*addr_r_reg*/Q}]
    puts "P361_DIRECTED_COUNTS h_d=[llength $h_d] h_q=[llength $h_q] r_d=[llength $r_d] r_q=[llength $r_q]"
    if {[llength $h_d] > 0} {
        opt_report {report_timing -delay_type max -to $h_d -max_paths 30 -sort_by slack -input_pins -file route_directed_h_fifo.rpt}
    } else { set f [open route_directed_h_fifo.rpt w]; puts $f "NO_MATCHING_H_HEAD_FIFO_ENDPOINTS"; close $f }
    if {[llength $h_q] > 0} {
        opt_report {report_timing -delay_type max -from $h_q -to [all_outputs] -max_paths 30 -sort_by slack -input_pins -file route_directed_h_head_out.rpt}
    } else { set f [open route_directed_h_head_out.rpt w]; puts $f "NO_MATCHING_H_HEAD_SOURCES"; close $f }
    if {[llength $r_d] > 0} {
        opt_report {report_timing -delay_type max -to $r_d -max_paths 30 -sort_by slack -input_pins -file route_directed_loader_addr.rpt}
    } else { set f [open route_directed_loader_addr.rpt w]; puts $f "NO_MATCHING_R_LOADER_ADDR_ENDPOINTS"; close $f }
    if {[llength $r_q] > 0} {
        opt_report {report_timing -delay_type max -from $r_q -to [all_outputs] -max_paths 30 -sort_by slack -input_pins -file route_directed_loader_out.rpt}
    } else { set f [open route_directed_loader_out.rpt w]; puts $f "NO_MATCHING_R_LOADER_SOURCES"; close $f }
    opt_report {report_timing -delay_type max -to [all_outputs] -max_paths 30 -sort_by slack -input_pins -file route_directed_sram_outputs.rpt}
    foreach grp {sram_en sram_addr sram_wdata sram_wr_mode} {
        set ports [get_ports -quiet "${grp}*"]
        puts "P361_DIRECTED_GROUP $grp ports=[llength $ports]"
        if {[llength $ports] > 0} {
            opt_report {report_timing -delay_type max -to $ports -max_paths 10 -sort_by slack -input_pins -file route_directed_${grp}.rpt}
        } else {
            set f [open route_directed_${grp}.rpt w]; puts $f "NO_MATCHING_${grp}_PORTS"; close $f
        }
    }
    set nonclk [get_ports -filter {DIRECTION == IN && NAME != clk}]
    opt_report {report_timing -delay_type max -from $nonclk -max_paths 30 -sort_by slack -input_pins -file route_directed_top_inputs.rpt}
}
proc do_export {dcp out} {
    if {[catch {
        set_param general.maxThreads 4
        open_checkpoint $dcp
        set part [get_property PART [current_design]]
        set clk [get_clocks clk]
        if {$part ne "xc7a35tcpg236-1" || [llength $clk]!=1 || [llength [get_clocks]]!=1} {error "part or clock mismatch"}
        if {abs([get_property PERIOD $clk]-10.0)>0.00001} {error "wrong period"}
        set hd_now ""
        catch {set hd_now [get_property HD.CLK_SRC [get_ports clk]]}
        if {$hd_now eq ""} {
            puts "P361_HD_CLK_SRC_RESTORE expected=BUFGCTRL_X0Y16 source=checkpoint_late_xdc"
            set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
            set hd_now [get_property HD.CLK_SRC [get_ports clk]]
        }
        if {$hd_now ne "BUFGCTRL_X0Y16"} {error "wrong clock source: $hd_now"}
        if {[llength [get_ports *]] != 402 || [llength [all_outputs]] != 227 || [llength [all_inputs]] != 175} {error "interface width mismatch"}
        file mkdir $out
        puts "P361_REOPEN_CONSTRAINTS dcp=$dcp part=$part top=[get_property NAME [current_design]] period=[get_property PERIOD $clk] clocks=[llength [get_clocks]] hd_clk_src=$hd_now ports=[llength [get_ports *]] outputs=[llength [all_outputs]] inputs=[llength [all_inputs]]"
        report_timing_summary -delay_type min_max -max_paths 10 -report_unconstrained -file $out/route_timing.rpt
        report_timing -delay_type max -max_paths 50 -nworst 1 -input_pins -file $out/route_paths_max.rpt
        report_timing -delay_type min -max_paths 20 -nworst 1 -input_pins -file $out/route_paths_min.rpt
        if {[catch {report_timing -delay_type max -slack_lesser_than 0.10 -max_paths 1000 -nworst 1 -input_pins -sort_by slack -file $out/route_paths_near_max.rpt} err]} {
            puts "P361_EXPORT_WARN near report_timing fallback: $err"
            report_timing -delay_type max -max_paths 1000 -nworst 1 -input_pins -sort_by slack -file $out/route_paths_near_max.rpt
        }
        opt_report {report_timing -delay_type min -slack_lesser_than 0.0 -max_paths 500 -nworst 1 -input_pins -sort_by slack -file $out/route_paths_fail_min.rpt}
        check_timing -verbose -file $out/route_check.rpt
        report_clocks -file $out/route_clocks.rpt
        if {[llength [info commands report_exceptions]] > 0} {
            opt_report {report_exceptions -file $out/route_exceptions.rpt}
        } else {
            set f [open $out/route_exceptions.rpt w]; puts $f "report_exceptions UNAVAILABLE in Vivado 2018.1"; close $f
        }
        report_utilization -file $out/route_util.rpt
        report_utilization -hierarchical -file $out/route_util_hier.rpt
        opt_report {report_ram_utilization -file $out/route_ram.rpt}
        opt_report {report_clock_utilization -file $out/route_clock_util.rpt}
        report_route_status -file $out/route_status.rpt
        report_drc -file $out/route_drc.rpt
        opt_report {report_high_fanout_nets -timing -load_types -max_nets 25 -file $out/route_high_fanout.rpt}
        export_paths_csv setup_fail max 0.0 $out/route_fail_endpoints.csv $out/route_fail_endpoint_meta.txt
        export_paths_csv setup_near max 0.10 $out/route_near_endpoints_max.csv $out/route_near_endpoint_meta.txt
        export_paths_csv hold_fail min 0.0 $out/route_fail_endpoints_min.csv $out/route_fail_endpoint_min_meta.txt
        export_directed
        export_key_struct $out/key_paths_struct.csv
        export_pending_row_nets $out/pending_row_nets.tsv
        close_design
        puts "P361_REOPEN_COMPLETE"
    } err]} {
        puts stderr "P361_REOPEN_ERROR $err"
        puts stderr $::errorInfo
        exit 1
    }
}
if {[catch {
    if {$argc != 2} { error "usage: reopen_export361.tcl <dcp> <outdir>" }
    do_export [file normalize [lindex $argv 0]] [file normalize [lindex $argv 1]]
} msg]} {
    puts stderr "P361_REOPEN_ARG_ERROR $msg"
    exit 1
}
exit 0
