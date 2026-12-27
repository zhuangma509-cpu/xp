"""Calibrate actual runtime messages under known deliberately bad clocks/data."""
from runner import *
import experiment as E
for p in ['macros.v']:shutil.copyfile(A/p,B/p)
with (B/'scripts.sha256').open('a') as f:print(sha(A/'experiment.py'),' experiment.py',file=f)
net=(M/'post_time.v').read_text()
start=net.index('  DSP48E1 #(')
dsp=net[start:net.index(');',start)+2]
assert 'dprod_reg' in dsp
dsp=re.sub(r'\.(\w+)\(NLW_dprod_reg_[^\)]*\)',r'.\1()',dsp)
dsp=re.sub(r'\.P\([^\)]*\)',r'.P(p)',dsp)
dsp=re.sub(r'\.A\([^\)]*\)',r".A({28'b0,i,1'b0})",dsp)
dsp=re.sub(r'\.B\([^\)]*\)',r".B(18'd3)",dsp)
src=(A/'macros.v').read_text().replace('  /*DSP*/',dsp)
sel={'core/alpha_reg_0_15_0_5/RAMA':1250,'core/alpha_reg_0_15_0_5/RAMD':1250,
     'core/array/gather[0].align[6].hold_reg[0]_srl6':980,'core/dprod_reg':2154}
for announce in (False,True):
    sdf=E.slow[0]
    for b in (M/'post_time.sdf').read_text().split('(CELL \n')[1:]:
        name=re.search(r'\(INSTANCE (\S*)\)',b).group(1).replace(chr(92),'')
        if name not in sel:continue
        if announce:
            t=sel[name]
            ext=''.join(f'      ({kind} ({edge} CLK) ({t}:{t}:{t}))\n' for edge,kind in
                        ([('posedge','PERIOD')] if name.endswith('dprod_reg') else [('posedge','WIDTH'),('negedge','WIDTH')]))
            assert b.endswith('    )\n)\n') and 'TIMINGCHECK' in b
            b=b[:-8]+ext+'    )\n)\n'
        sdf+='(CELL \n'+b
    sdf+=')\n'
    assert sdf.count('(CELL \n')==4
    d=B/('macros_limits' if announce else 'macros_baseline');d.mkdir()
    (d/'bench.v').write_text(src)
    (d/'sample.sdf').write_text(sdf)
    xrun(d)
pulses=[200,434,435,436,499,500,501]
data=[30,31,32,33,34,35,44,45,46,47,92,93,94,95,224,225,226,240,241,242,260]
reset=[24,25,26,59,60,61,88,89,90,109,110,111,344,345,346,427,428,429,450]
def stimulus(kind):
    v=['  initial begin','    #120000;']
    if kind=='pulse':
        for a in pulses:
            v+= [f'    $display("TEST pulse {a} %0t",$time); clk=1; #{a} clk=0; #{a} clk=1; #2000 clk=0; #4000;']
    elif kind=='data':
        for a in data:
            v+= [f'    $display("TEST data {a} %0t",$time); clk=1; #{a} d=1; #2000 clk=0; #2000 d=0; #4000;']
    else:
        v+=['    d=1; #1000;']
        for a in reset:
            v+= [f'    $display("TEST reset {a} %0t",$time); r=1; #{a} clk=1; #2000 clk=0; #2000 r=0; #4000;']
    return '\n'.join(v+['    $display("GRID_END"); $finish;','  end','endmodule\n'])
for mode in ('slow_max','fast_min'):
    for kind in ('pulse','data','reset'):
        v,sdf=E.prepare(mode,'checks')
        d=B/(mode+'-'+kind);d.mkdir()
        (d/'bench.v').write_text(v.split('  initial begin')[0]+stimulus(kind))
        (d/'sample.sdf').write_text(sdf)
        xrun(d,mode.split('_')[1])
