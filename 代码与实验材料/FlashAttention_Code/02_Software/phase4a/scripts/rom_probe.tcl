# Independent ROM implementation/INIT probe (Vivado 2018.1).
# Usage: vivado -mode batch -source rom_probe.tcl -tclargs <ascii.dcp> <out.tsv> <out_summary.txt>
if {$argc != 3} { error "args: dcp out_tsv out_summary" }
lassign $argv dcp out_tsv out_summary
open_checkpoint $dcp
set mods [get_cells -quiet -hier -filter {REF_NAME =~ exp_rom_*}]
set leafs [get_cells -quiet -hier -filter {(REF_NAME =~ LUT* || REF_NAME =~ MUXF*) && (NAME =~ *u_rom/* || NAME =~ *.rom/*)}]
set luts [get_cells -quiet -hier -filter {REF_NAME =~ LUT* && (NAME =~ *u_rom/* || NAME =~ *.rom/*)}]
set muxfs [get_cells -quiet -hier -filter {REF_NAME =~ MUXF* && (NAME =~ *u_rom/* || NAME =~ *.rom/*)}]
set fh [open $out_tsv w]
puts $fh "name\tref\tinit"
foreach x $leafs {
    set nm [get_property NAME $x]
    set rr [get_property REF_NAME $x]
    if {[catch {set initv [get_property INIT $x]} err]} { set initv "UNAVAILABLE:$err" }
    puts $fh "$nm\t$rr\t$initv"
}
close $fh
set sf [open $out_summary w]
puts $sf "dcp=$dcp"
puts $sf "rom_hier_cells=[llength $mods]"
puts $sf "rom_leaf_cells=[llength $leafs]"
puts $sf "rom_lut_cells=[llength $luts]"
puts $sf "rom_muxf_cells=[llength $muxfs]"
foreach x $mods { puts $sf "rom_hier=[get_property NAME $x] ref=[get_property REF_NAME $x]" }
close $sf
puts "ROM_PROBE_BEGIN"
set fh [open $out_summary r]; puts [read $fh]; close $fh
puts "ROM_PROBE_END"
exit
