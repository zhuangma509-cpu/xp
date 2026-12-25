# From this folder: vivado -mode batch -source route.tcl -tclargs tile4
set tag [lindex $argv 0]
switch -- $tag {
  enc8 {set top enc8; set argspec {}}
  dot0 - dot1 - dot2 {set top dot8; set argspec [list -generic MODE=[string index $tag end]]}
  tile4 - tile8 {set top tile; set argspec [list -generic N=[string index $tag end]]}
  default {error "use enc8, dot0, dot1, dot2, tile4 or tile8"}
}
set d "routed/$tag"
file mkdir $d
read_verilog {fp8.v tile.v}
read_xdc audit.xdc
synth_design -top $top -part xc7a35tcpg236-1 -mode out_of_context -flatten_hierarchy none {*}$argspec
set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]
report_utilization -file $d/synth_util.rpt
opt_design
place_design
route_design
report_route_status -file $d/status.rpt
report_utilization -hierarchical -file $d/hier.rpt
report_utilization -file $d/util.rpt
report_timing_summary -delay_type min_max -max_paths 15 -report_unconstrained -file $d/timing.rpt
report_timing -from [all_registers -clock_pins] -to [all_registers -data_pins] -max_paths 15 -file $d/reg_paths.rpt
check_timing -verbose -file $d/check.rpt
report_drc -file $d/drc.rpt
