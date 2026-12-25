# Read-only probe of F input/output DCPs: transformed/replicated cells and ref counts.
proc probe {tag dcp out} {
  open_checkpoint $dcp
  set f [open $out w]
  set part ""; catch {set part [get_property PART [current_design]]}
  puts $f "tag=$tag dcp=$dcp part=$part"
  set comps [lsort [get_cells -hierarchical -quiet -filter {NAME =~ *_comp || NAME =~ *_comp_*}]]
  puts $f "COMP_CELLS_COUNT=[llength $comps]"
  foreach c $comps {
    set nm [get_property NAME $c]
    set ref [get_property REF_NAME $c]
    set loc [get_property LOC $c]
    puts $f "COMP_CELL=$nm REF=$ref LOC=$loc"
    foreach p [get_pins -quiet -of_objects $c] {
      set pn [get_property NAME $p]
      set dir [get_property DIRECTION $p]
      if {$dir eq "OUT"} {
        set net [get_nets -quiet -of_objects $p]
        if {[llength $net] > 0} {
          set nn [get_property NAME $net]
          set loads [get_pins -quiet -of_objects $net]
          puts $f "COMP_OUT=$pn NET=$nn PINS=[llength $loads]"
          foreach lp $loads {
            set ln [get_property NAME $lp]
            set ld [get_property DIRECTION $lp]
            set lc [get_cells -quiet -of_objects $lp]
            set lcn ""
            if {[llength $lc] > 0} {set lcn [get_property NAME $lc]}
            puts $f "  PIN=$ln DIR=$ld CELL=$lcn"
          }
        }
      } else {
        set net [get_nets -quiet -of_objects $p]
        set nn ""
        if {[llength $net] > 0} {set nn [get_property NAME $net]}
        puts $f "COMP_IN=$pn NET=$nn"
      }
    }
  }
  set repnets [lsort [get_nets -hierarchical -quiet -filter {NAME =~ *_repN*}]]
  puts $f "REPNETS_COUNT=[llength $repnets]"
  foreach n $repnets {
    puts $f "REPNET=[get_property NAME $n]"
    foreach p [get_pins -quiet -of_objects $n] {
      set lc [get_cells -quiet -of_objects $p]
      set lcn ""
      if {[llength $lc] > 0} {set lcn [get_property NAME $lc]}
      puts $f "  PIN=[get_property NAME $p] DIR=[get_property DIRECTION $p] CELL=$lcn"
    }
  }
  foreach r {LUT1 LUT2 LUT3 LUT4 LUT5 LUT6 FDCE FDRE SRL16E SRLC32E RAM32M DSP48E1 RAMB36E1 MUXF7 MUXF8 CARRY4} {
    set rcs [get_cells -hierarchical -quiet -filter "REF_NAME == $r"]
    puts $f "REFCOUNT $r [llength $rcs]"
  }
  set allc [get_cells -hierarchical -quiet -filter {IS_PRIMITIVE == 1}]
  puts $f "PRIMITIVES=[llength $allc]"
  close $f
}
probe F_in "C:/fa361/input/V4-RH_base2_10ns/route.dcp" "C:/fa361/work/f_diff_probe2/F_in.txt"
close_design
probe F_out "C:/fa361/work/F_V4-RH_base2_10ns_route_physopt_default/result.dcp" "C:/fa361/work/f_diff_probe2/F_out.txt"
