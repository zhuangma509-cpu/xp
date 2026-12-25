# Phase-3.5 formal flash_attention_top out-of-context timing constraints.
# 11.000 is replaced with the experiment clock period in nanoseconds.
# Single clock, same-reference boundary delays; 2.000 ns max and 2.000 ns min
# are applied to every non-clock input (including asynchronous reset rst_n)
# and every output. No false_path, multicycle_path or clock-group exception is used.
# rst_n treatment: timed as an ordinary boundary input for both min and max delay,
# so its recovery/removal checks remain visible in check_timing and timing reports.
create_clock -name clk -period 11.000 [get_ports clk]
set_input_delay -clock clk -max 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_input_delay -clock clk -min 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_output_delay -clock clk -max 2.000 [all_outputs]
set_output_delay -clock clk -min 2.000 [all_outputs]
