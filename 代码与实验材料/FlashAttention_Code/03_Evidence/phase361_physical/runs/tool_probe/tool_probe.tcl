set_param general.maxThreads 4
puts "P361_TOOL_BEGIN"
puts "VIVADO_VERSION=[version -short]"
puts "PART_QUERY=[get_parts xc7a35tcpg236-1]"
puts "MAX_THREADS=[get_param general.maxThreads]"
puts "HELP_BEGIN phys_opt_design"
help phys_opt_design
puts "HELP_END phys_opt_design"
puts "HELP_BEGIN route_design"
help route_design
puts "HELP_END route_design"
puts "HELP_BEGIN place_design"
help place_design
puts "HELP_END place_design"
puts "P361_TOOL_END"
exit 0
