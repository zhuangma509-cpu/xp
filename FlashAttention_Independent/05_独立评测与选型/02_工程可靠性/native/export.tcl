# Adapted from 04 physical/reopen.tcl. Never rewrite a DCP or any model.
if {[catch {
    lassign $argv dcp expected_top period
    if {[version -short] ne "2025.2" || [file exists models]} {error "version or path"}
    set_param general.maxThreads 4
    file mkdir models
    cd models
    open_checkpoint $dcp
    set bare [expr {$expected_top eq "flash_attention_top"}]
    if {[get_property PART [current_design]] ne "xc7a35tcpg236-1" ||
        [llength [get_clocks]] != 1 || abs([get_property PERIOD [get_clocks clk]]-$period)>1e-5 ||
        [llength [all_inputs]] != ($bare ? 175 : 32) ||
        [llength [all_outputs]] != ($bare ? 227 : 19) ||
        [get_property HD.CLK_SRC [get_ports clk]] ne "BUFGCTRL_X0Y16"} {
        error "DCP interface mismatch"
    }
    puts "BOUNDARY $expected_top [current_design] [get_property PERIOD [get_clocks clk]] [llength [all_inputs]] [llength [all_outputs]]"
    set f [open input.sha256 w]
    puts $f [exec sha256sum -- $dcp]
    close $f
    write_verilog -mode funcsim post_func.v
    write_verilog -mode timesim -sdf_anno false post_time.v
    write_sdf -mode timesim -process_corner slow post_time.sdf
    write_sdf -mode timesim -process_corner fast post_time_fast.sdf
    set f [open ff.tsv w]
    foreach c [get_cells -hier -filter {IS_PRIMITIVE && REF_NAME =~ FD*}] {
        puts $f "[get_property NAME $c]\t[get_property REF_NAME $c]\t[get_property LOC $c]\t[get_property BEL $c]"
    }
    close $f
    close_design
    puts "DONE export $dcp"
} why]} {
    puts stderr $::errorInfo
    exit 1
}
exit 0
