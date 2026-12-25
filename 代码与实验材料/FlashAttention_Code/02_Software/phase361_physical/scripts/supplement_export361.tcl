# Phase-3.6.1 supplemental read-only exports: async recovery/removal paths, original
# worst path tracking, and targeted netlist/route properties for affected cells/nets.
# Usage: vivado -mode batch -nojournal -log vivado.log -source supplement_export361.tcl -tclargs <dcp> <outdir> <tag>
proc opt_report {script} {
    if {[catch {uplevel 1 $script} err]} { puts "P361_SUPP_WARN $err" }
}
proc exact_obj {kind name} {
    if {$kind eq "cell"} {
        return [get_cells -quiet -hier -filter "NAME == $name"]
    } elseif {$kind eq "pin"} {
        return [get_pins -quiet -hier -filter "NAME == $name"]
    } elseif {$kind eq "net"} {
        return [get_nets -quiet -hier -filter "NAME == $name"]
    }
    return ""
}
proc describe_cell {fh name} {
    set c [exact_obj cell $name]
    if {[llength $c] == 0} { puts $fh "CELL\t$name\tMISSING"; return }
    set ref ""; catch {set ref [get_property REF_NAME $c]}
    set loc ""; catch {set loc [get_property LOC $c]}
    set bel ""; catch {set bel [get_property BEL $c]}
    set prim ""; catch {set prim [get_property IS_PRIMITIVE $c]}
    puts $fh "CELL\t$name\tFOUND\tREF=$ref\tLOC=$loc\tBEL=$bel\tIS_PRIMITIVE=$prim"
    set pins [get_pins -quiet -of_objects $c]
    set pinlist {}
    foreach p $pins {
        set pn [get_property NAME $p]
        set dir ""; catch {set dir [get_property DIRECTION $p]}
        set n [get_nets -quiet -of_objects $p]
        set nn ""; if {[llength $n] > 0} {set nn [get_property NAME [lindex $n 0]]}
        lappend pinlist "${pn}:${dir}:${nn}"
    }
    puts $fh "CELL_PINS\t$name\t[join [lsort $pinlist] {;}]"
}
proc describe_net {fh name} {
    set n [exact_obj net $name]
    if {[llength $n] == 0} { puts $fh "NET\t$name\tMISSING"; return }
    set route ""; catch {set route [get_property ROUTE $n]}
    set fo ""; catch {set fo [get_property FANOUT $n]}
    set drv ""; catch {set drv [get_property NAME [get_pins -quiet -of_objects $n -filter {DIRECTION == OUT}]]}
    set loads {}
    catch {foreach lp [get_pins -quiet -of_objects $n -filter {DIRECTION == IN}] {lappend loads [get_property NAME $lp]}}
    puts $fh "NET\t$name\tFOUND\tDRIVER=$drv\tFANOUT_PROP=$fo\tLOAD_PINS=[llength $loads]\tROUTE=$route"
    puts $fh "NET_LOADS\t$name\t[join [lsort $loads] {;}]"
}
proc describe_path {fh label dcp out from_cell to_name} {
    set from_pin "${from_cell}/C"
    set fp [exact_obj pin $from_pin]
    set tp [exact_obj pin $to_name]
    if {[llength $tp] == 0} {
        set tp [get_ports -quiet -filter "NAME == $to_name"]
    }
    set rpt "$out/route_track_${label}.rpt"
    if {[llength $fp] == 0 || [llength $tp] == 0} {
        puts $fh "TRACK\t$label\tOBJECT_MISSING\tfrom_pin=$from_pin\tto_pin=$to_name\tfrom_found=[llength $fp]\tto_found=[llength $tp]"
        return
    }
    set rc [catch {report_timing -delay_type max -from $fp -to $tp -max_paths 1 -nworst 1 -input_pins -sort_by slack -file $rpt} err]
    puts $fh "TRACK\t$label\tREPORT_RC=$rc\tfile=$rpt\terr=$err\tfrom=$from_pin\tto=$to_name"
    set tpobj [get_timing_paths -quiet -delay_type max -from $fp -to $tp -max_paths 1 -nworst 1]
    if {[llength $tpobj] > 0} {
        set sl ""; catch {set sl [get_property SLACK [lindex $tpobj 0]]}
        set ll ""; catch {set ll [get_property LOGIC_LEVELS [lindex $tpobj 0]]}
        set dd ""; catch {set dd [get_property DATAPATH_DELAY [lindex $tpobj 0]]}
        set ep ""; catch {set ep [get_property ENDPOINT_PIN [lindex $tpobj 0]]}
        puts $fh "TRACK_VALUES\t$label\tslack=$sl\tlogic_levels=$ll\tdata_path_delay=$dd\tendpoint=$ep"
    } else {
        puts $fh "TRACK_VALUES\t$label\tNO_PATH"
    }
}
set dcp [lindex $argv 0]
set out [lindex $argv 1]
set tag [lindex $argv 2]
set_param general.maxThreads 4
if {[catch {
    open_checkpoint $dcp
    set clk [get_clocks clk]
    set hd_now ""
    catch {set hd_now [get_property HD.CLK_SRC [get_ports clk]]}
    if {$hd_now eq ""} {
        set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
        set hd_now [get_property HD.CLK_SRC [get_ports clk]]
    }
    set part ""; catch {set part [get_property PART [current_design]]}
    puts "P361_SUPP_CONSTRAINTS tag=$tag dcp=$dcp part=$part top=[get_property NAME [current_design]] period=[get_property PERIOD $clk] clocks=[llength [get_clocks]] hd_clk_src=$hd_now ports=[llength [get_ports *]] outputs=[llength [all_outputs]] inputs=[llength [all_inputs]]"
    set async_group "**async_default**"
    puts "P361_SUPP_ASYNC_GROUP tag=$tag name=$async_group"
    opt_report {report_timing -delay_type max -group {**async_default**} -max_paths 20 -nworst 1 -input_pins -sort_by slack -file $out/route_async_paths_max.rpt}
    opt_report {report_timing -delay_type min -group {**async_default**} -max_paths 20 -nworst 1 -input_pins -sort_by slack -file $out/route_async_paths_min.rpt}
    opt_report {report_timing -delay_type max -from [get_ports rst_n] -max_paths 20 -nworst 1 -input_pins -sort_by slack -file $out/route_async_rstn_max.rpt}
    opt_report {report_timing -delay_type min -from [get_ports rst_n] -max_paths 20 -nworst 1 -input_pins -sort_by slack -file $out/route_async_rstn_min.rpt}
    opt_report {report_timing -delay_type max -from [get_pins -quiet {u_core/u_backend/pending_row_reg[0]/C}] -max_paths 10 -nworst 1 -input_pins -sort_by slack -file $out/route_pending_row0_from_max.rpt}
    opt_report {report_timing -delay_type max -from [get_pins -quiet {u_core/u_backend/d_rescale_issued_reg/C}] -max_paths 10 -nworst 1 -input_pins -sort_by slack -file $out/route_d_rescale_from_max.rpt}
    opt_report {report_timing -delay_type max -from [get_pins -quiet {u_core/u_backend/fifo_f_reg[7][0]/C}] -max_paths 10 -nworst 1 -input_pins -sort_by slack -file $out/route_fifo_f7_0_from_max.rpt}
    set fh [open "$out/supplement_info.tsv" w]
    puts $fh "kind\tname\tstatus\tdetails"
    switch -- $tag {
        A_in {
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_32}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_32_comp}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_69}
            describe_net $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_69_n_0}
            describe_net $fh {u_core/u_backend/u_vpu/g_mul[7].x_lane[3]}
            describe_path $fh orig_worst_in $dcp $out {u_core/u_backend/pending_row_reg[0]} {u_core/u_backend/u_vpu/g_mul[7].u_mul/lo_reg/B[3]}
        }
        A_out {
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_32}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_32_comp}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_69}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_69_comp}
            describe_net $fh {u_core/u_backend/u_vpu/g_mul[7].u_mul_i_69_n_0}
            describe_net $fh {u_core/u_backend/u_vpu/g_mul[7].x_lane[3]}
            describe_path $fh orig_worst_out $dcp $out {u_core/u_backend/pending_row_reg[0]} {u_core/u_backend/u_vpu/g_mul[7].u_mul/lo_reg/B[3]}
        }
        E_out {
            describe_net $fh {u_core/u_backend/out_f[0]_INST_0_i_4_n_0}
            describe_net $fh {u_core/sram_addr[86]_INST_0_i_1_n_0}
            foreach nname {{u_core/u_backend/out_f[0]_INST_0_i_4_n_0} {u_core/sram_addr[86]_INST_0_i_1_n_0}} {
                set n [exact_obj net $nname]
                if {[llength $n] > 0} {
                    foreach c [get_cells -quiet -of_objects $n] { describe_cell $fh [get_property NAME $c] }
                }
            }
            describe_path $fh orig_worst_out $dcp $out {u_core/u_backend/fifo_f_reg[7][0]} {sram_addr[21]}
        }
        F_in {
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_84}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_84_comp}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_104}
            describe_net $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_104_n_0}
            describe_path $fh orig_worst_in $dcp $out {u_core/u_backend/d_rescale_issued_reg} {u_core/u_backend/u_vpu/g_mul[4].u_mul/lo_reg/A[5]}
        }
        F_out {
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_84}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_84_comp}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_104}
            describe_cell $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_104_comp}
            describe_net $fh {u_core/u_backend/u_vpu/g_mul[0].u_mul_i_104_n_0}
            describe_path $fh orig_worst_out $dcp $out {u_core/u_backend/d_rescale_issued_reg} {u_core/u_backend/u_vpu/g_mul[4].u_mul/lo_reg/A[5]}
        }
        default {puts $fh "UNKNOWN_TAG\t$tag\tNA\t"}
    }
    close $fh
    puts "P361_SUPP_COMPLETE tag=$tag"
} err]} {
    puts stderr "P361_SUPP_ERROR $err"
    exit 1
}
exit 0
