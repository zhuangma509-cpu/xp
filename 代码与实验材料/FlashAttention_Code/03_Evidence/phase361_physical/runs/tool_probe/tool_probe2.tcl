set_param general.maxThreads 4
puts "HELPCMDS=[info commands *help*]"
foreach {tag cmd} {phys_opt_design phys_opt_design route_design route_design place_design place_design} {
  if {[catch {redirect -file C:/fa361/help/${tag}_help.txt "help -verbose $cmd"} err]} {
    puts "HELP_REDIRECT_ERR $tag $err"
  } else {
    puts "HELP_REDIRECT_OK $tag"
  }
  if {[catch {set h [help $cmd]} err]} {
    puts "HELP_RET_ERR $tag $err"
  } else {
    puts "HELP_RET_LEN $tag [string length $h]"
    if {[string length $h] > 0} { set fh [open C:/fa361/help/${tag}_ret.txt w]; puts $fh $h; close $fh }
  }
}
exit 0
