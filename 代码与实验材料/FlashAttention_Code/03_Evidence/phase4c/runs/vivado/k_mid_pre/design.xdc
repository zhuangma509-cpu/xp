# Phase 4B out-of-context timing constraints for all targets.
# Single clock; non-clock inputs and all outputs have 2.000 ns max and min
# boundary delay. No false_path, multicycle_path, clock_group or other timing
# exception. HD.CLK_SRC is set to BUFGCTRL_X0Y16 in the common Tcl script.
create_clock -name clk -period 10.000 [get_ports clk]
set_input_delay -clock clk -max 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_input_delay -clock clk -min 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_output_delay -clock clk -max 2.000 [all_outputs]
set_output_delay -clock clk -min 2.000 [all_outputs]
