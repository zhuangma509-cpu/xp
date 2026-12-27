"""Eliminate the nuisance warning from an unused intermediate wrapper and run negative controls with matching controls."""
import experiment as E
from runner import *
with (B/'scripts.sha256').open('a') as f:print(sha(A/'experiment.py'),' experiment.py',file=f)
for name in ('badwire_probe','open_badwire_probe','badpin_probe','badcell_probe','badsrc_probe','badsrcpin_probe','othersrc_probe','cut_probe',
             'anchor','open_anchor','anchor_shift','open_anchor_shift','anchor_badwire','anchor_badcell','anchor_badsrc','anchor_badpin',
             'alias','debug','outerprobe','innerprobe'):
    d=B/name; d.mkdir()
    src,sdf=E.prepare('slow_max',name)
    if 'badsrc' in name or 'othersrc' in name:
        old=r'valid_reg\[9\]/Q'
        replacement=(r'valid_reg\[9\]/no_such_pin' if 'badsrcpin' in name else 'active_reg/Q' if 'othersrc' in name else 'no_such_source/Q')
        assert sdf.count(old)==1
        sdf=sdf.replace(old,replacement)
    if 'anchor' in name:
        src=src.replace('module arc_core(input clk, d, output m);','module arc_core(input clk, d, output m, output diagnostic);\n  assign diagnostic=clk ^ d;')
        src=src.replace('arc_core core(.clk(clk),.d(d),.m(m));','arc_core core(.clk(clk),.d(d),.m(m),.diagnostic(diagnostic));')
        src=src.replace('wire af, v9;','wire af, v9;').replace('input clk, cf, d, s, output m, f, l);','input clk, cf, d, s, output m, f, l, diagnostic);')
        src=src.replace('wire f, m, l;','wire f, m, l, diagnostic;').replace('.f(f),.m(m),.l(l));','.f(f),.m(m),.l(l),.diagnostic(diagnostic));')
        src=src.replace('// optional passive probes','always @(diagnostic) if ($time>110000) $display("ANCHOR %0t %b",$time,diagnostic);')
    if name in ('outerprobe','innerprobe'):
        whole=(B/'probes.vh').read_text()
        lines=[q for q in whole.splitlines() if ('dut.core.' in q)==(name=='innerprobe')]
        src=src.replace(whole,'\n'.join(lines))
    if name=='alias':
        src=src.replace('  pv_merge \\math[3].history (.clk(clk),.d(d),.m(m));','  wire xx;\n  assign xx=d;\n  pv_merge \\math[3].history (.clk(clk),.d(xx),.m(m));')
    (d/'sample.sdf').write_text(sdf)
    (d/'bench.v').write_text(src)
    opts=['-debug','all'] if name=='debug' else []
    xrun(d,extra=opts)
