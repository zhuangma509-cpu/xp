# Phase 4A micro-module out-of-context timing constraints.
# 10.000 is replaced with the experiment clock period in nanoseconds.
# Single clock; 2.000 ns max and 2.000 ns min boundary delay is applied to every
# non-clock input (including asynchronous reset rst_n) and every output.
# No false_path, multicycle_path, clock-group or other timing exception is used.
# HD.CLK_SRC is assigned to BUFGCTRL_X0Y16 in the common run.tcl after synthesis.
create_clock -name clk -period 10.000 [get_ports clk]
set_input_delay -clock clk -max 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_input_delay -clock clk -min 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_output_delay -clock clk -max 2.000 [all_outputs]
set_output_delay -clock clk -min 2.000 [all_outputs]
