# Inspect both buses and all 30+18 pins per array DSP. Use the currently active
# timing model. Record one path through each non-constant bit at each corner.
set fd [open direct.tsv w]
puts $fd "name\tloc\ta_input\tb_input\tareg\tbreg\tbus\tbit\tnet\tnet_type\tmin_mode\tmin_slack\tmin_start\tmin_end\tmax_mode\tmax_slack\tmax_start\tmax_end"
set direct_count 0
set direct_bits 0
foreach d [get_cells -hierarchical -filter {REF_NAME == DSP48E1}] {
    if {![string match "core/array/*" [get_property NAME $d]]} {continue}
    incr direct_count
    set fields [list $d]
    foreach attr {LOC A_INPUT B_INPUT AREG BREG} {lappend fields [get_property $attr $d]}
    foreach pin [get_pins -of_objects $d -filter {DIRECTION == IN}] {
        if {![regexp {^([AB])\[([0-9]+)\]$} [get_property REF_PIN_NAME $pin] _ bus bit]} {continue}
        incr direct_bits
        set net [get_nets -quiet -of_objects $pin]
        set type NA
        if {[llength $net]} {set type [get_property -quiet TYPE $net]}
        set row [concat $fields [list $bus $bit $net $type]]
        foreach side {min max} {
            set paths {}
            set how const
            if {$bit < 16 || ($type ne "GROUND" && $type ne "POWER" && [llength $net] && ![regexp {(<const[01]>|GND|VCC)} $net])} {
                set how through
                set paths [get_timing_paths -quiet -through $pin -delay_type $side -max_paths 1]
                if {![llength $paths]} {
                    set how to
                    set paths [get_timing_paths -quiet -to $pin -delay_type $side -max_paths 1]
                }
            }
            lappend row $how
            if {[llength $paths]} {
                set p [lindex $paths 0]
                foreach key {SLACK STARTPOINT_PIN ENDPOINT_PIN} {lappend row [get_property $key $p]}
            } else {lappend row NA NA NA}
        }
        puts $fd [join $row "\t"]
    }
    flush $fd
    puts "DIRECT_PROBE $direct_count $d $direct_bits"
}
close $fd
if {$direct_count!=64 || $direct_bits!=3072} {error "Unexpected DSP pin count $direct_count $direct_bits"}
