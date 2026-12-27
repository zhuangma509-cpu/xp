"""Counterparts retaining the wrapper hierarchy, in a separate batch."""
from runner import *
check()
for mode in ('alias','tap','debug'):
    for variant in ('macros_baseline','macros_limits'):
        inp=A/'negative'/variant
        d=B/(mode+'_'+variant)
        d.mkdir()
        src=(inp/'bench.v').read_text()
        if mode=='alias':
            src=src.replace('  online core(.clk(clk),.i(i),','  wire holdi; assign holdi=i;\n  online core(.clk(clk),.i(holdi),')
        elif mode=='tap':
            src=src.replace('  initial begin','  always @(dut.core.i) if($time>110000) $display("EVENT %0t %b",$time,dut.core.i);\n  initial begin')
        (d/'bench.v').write_text(src)
        shutil.copyfile(inp/'sample.sdf',d/'sample.sdf')
        xrun(d,extra=['-debug','all'] if mode=='debug' else [])
