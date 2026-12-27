# One source list, one top and one required override for both Vivado entries.
set root [file dirname [file dirname [file normalize [info script]]]]
set part xc7a35tcpg236-1
set top flash_attention_top
set generics {EXP_MODE=1}
set fd [open [file join $root synth.f] r]
set files [split [string trim [read $fd]] "\n"]
close $fd
set sources {}
foreach rel $files {
    set src [file join $root $rel]
    if {![file isfile $src]} {error "Missing source $rel"}
    lappend sources $src
}
if {[llength [lsort -unique $sources]] != 9} {error "Expected nine RTL sources"}
set xdc [file join $root design.xdc]
if {![file isfile $xdc]} {error "Missing design.xdc"}
puts "FA350 top=$top part=$part generics=$generics sources=[llength $sources]"
