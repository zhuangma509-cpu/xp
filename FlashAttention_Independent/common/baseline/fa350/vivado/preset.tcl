# Inspect the same reopened checkpoint, with unchanged clock and I/O constraints.
file mkdir p14
config_timing_analysis -enable_preset_clear_arcs false
report_timing_summary -delay_type min_max -file p14/original.rpt
config_timing_analysis -enable_preset_clear_arcs true
report_timing_summary -delay_type min_max -report_unconstrained -file p14/extended.rpt
write_xdc p14/active.xdc
check_timing -verbose -file p14/checks.rpt
set async_pins [get_pins -quiet -hierarchical -filter {REF_PIN_NAME == CLR || REF_PIN_NAME == PRE}]
puts "PRE_OR_CLR_PINS=[llength $async_pins]"
if {[llength $async_pins]} {
    report_timing -through $async_pins -delay_type max -max_paths 12 -file p14/async.rpt
    error "Unexpected asynchronous clear or preset pins. Inspect p14/async.rpt."
}
