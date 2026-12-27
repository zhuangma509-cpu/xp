# Same five commands as common/baseline/fa350/design.xdc. Synchronous rst_n.
create_clock -name clk -period 14.000 [get_ports clk]
set_input_delay -clock clk -max 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_input_delay -clock clk -min 2.000 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_output_delay -clock clk -max 2.000 [all_outputs]
set_output_delay -clock clk -min 2.000 [all_outputs]
