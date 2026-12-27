set dsp [get_cells -hierarchical -filter {REF_NAME == DSP48E1}]
puts "DESIGN [version -short] [get_property PART [current_design]] DSP=[llength $dsp] PERIOD=[get_property PERIOD [get_clocks clk]]"
# Trigger timing update before looking up any IS_DISABLED attributes.
foreach side {min max} {
 set paths [get_timing_paths -delay_type $side -max_paths 1]
 puts "ACTIVE_SUMMARY $side [get_property SLACK [lindex $paths 0]]"
}
set out [open cascade.tsv w]
puts $out "source\tdestination\tsrc_loc\tdst_loc\tsrc_input\tdst_input\tsrc_areg\tsrc_acascreg\tdst_areg\tdst_acascreg\tlinked\tarcs\tdisabled\tuser_disabled\tslow_max_ns\tfast_min_ns\tchecks\tchecks_disabled\tmin_paths\tmin_wns\tmax_paths\tmax_wns"
set links 0
foreach dst $dsp {
 if {[get_property A_INPUT $dst] ne "CASCADE"} {continue}
 set ain [get_pins -of_objects $dst -filter {REF_PIN_NAME =~ ACIN*}]
 set aout [get_pins -of_objects [get_nets -of_objects $ain] -filter {DIRECTION == OUT && REF_PIN_NAME =~ ACOUT*}]
 set src [get_cells -of_objects $aout]
 if {[llength $src]!=1 || [llength $aout]!=30 || [llength $ain]!=30} {error "Unexpected cascade $dst $src"}
 set clk [get_pins -of_objects $src -filter {REF_PIN_NAME == CLK}]
 set clk2 [get_pins -of_objects $dst -filter {REF_PIN_NAME == CLK}]
 set arcs [get_timing_arcs -from $clk -to $aout]
 set checks [get_timing_arcs -from $clk2 -to $ain]
 set data [list $src $dst [get_property LOC $src] [get_property LOC $dst] [get_property A_INPUT $src] [get_property A_INPUT $dst] [get_property AREG $src] [get_property ACASCREG $src] [get_property AREG $dst] [get_property ACASCREG $dst] [llength $aout] [llength $arcs]]
 foreach prop {IS_DISABLED IS_USER_DISABLED} {lappend data [llength [lsearch -all -exact [get_property $prop $arcs] 1]]}
 foreach prop {DELAY_SLOW_MAX_RISE DELAY_FAST_MIN_RISE} {lappend data [lsort -unique [get_property $prop $arcs]]}
 lappend data [llength $checks] [llength [lsearch -all -exact [get_property IS_DISABLED $checks] 1]]
 foreach side {min max} {
    set paths [get_timing_paths -quiet -from $clk -to $ain -delay_type $side -max_paths 30 -nworst 1]
    lappend data [llength $paths]
    if {[llength $paths]} {lappend data [get_property SLACK [lindex $paths 0]]} else {lappend data NA}
 }
 puts "PROBE $src -> $dst [get_property IS_DISABLED [lindex $arcs 0]] [get_property IS_USER_DISABLED [lindex $arcs 0]]"
 puts $out [join $data "\t"]
 incr links
}
close $out
puts "LINKED=$links"
puts "CHECK_COMPLETE"
