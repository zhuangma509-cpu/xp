"""Portability checks using ordinary Verilog. A scalar port experiment is not a vector reproduction."""
from runner import *
check()
hist=A.parents[2]/'04_联合优化/recheck/sdf_review/run1'
src=(hist/'plain_ug900/tb.v').read_text()
specs=[]
for i in (1,2,3):
    block=src.split(f'module simple{i}(',1)[1].split('endmodule',1)[0]
    spec=block[block.index(' specify'):]
    spec=spec.replace('O[0]','O0').replace('O[1]','O1').replace('S[0]','S0').replace('S[1]','S1').replace('DI[0]','D0')
    specs.append(f'''`celldefine
module simple{i}(input CI,S0,S1,D0,output O0,O1);
 wire c0;
 assign c0 = S0 ? CI : D0;
 assign O0 = CI ^ S0;
 assign O1 = c0 ^ S1;
{spec}endmodule
`endcelldefine
''')
stim=src[src.index('module line1('):]
for i in (1,2,3):
    stim=re.sub(rf'^ simple{i} .*?;$',f' simple{i} u(.CI(ci),.S0(s[0]),.S1(s[1]),.D0(di[0]),.O0(low[20]),.O1(low[21]));',stim,flags=re.M)
stim=stim.replace(' wire [3:2] upper; wire [21:20] low; wire [3:0] co;',' wire [21:20] low;')
fixture='''`timescale 1ps/1ps
module check;
 wire [2:0] done;
 line1 l1(done[0]); line2 l2(done[1]); line3 l3(done[2]);
 initial begin wait (done==3'b111); #1500; $display("REVIEW_END"); $finish; end
endmodule
'''+''.join(specs)+stim
cal='''`timescale 1ps/1ps
module check;
 reg ci=0,s0=1,s1=0,d0=0; wire o0,o1;
 simple1 u(.CI(ci),.S0(s0),.S1(s1),.D0(d0),.O0(o0),.O1(o1));
 always @(o0) if ($time>2000) $display("O0 %0t %b",$time,o0);
 always @(o1) if ($time>2000) $display("O1 %0t %b",$time,o1);
 initial begin
  #5000 ci=1;
  #5000 s0=0;
  #5000 s1=1;
  #5000 d0=1;
  #5000 $display("CAL_END"); $finish;
 end
endmodule
'''+specs[0]
def iv(d,annotate):
    ret={}
    ret['compile']=call(d,'compile','iverilog','-g2012','-gspecify','-Tmax',*(['-DBACK'] if annotate else []),'-s','check','-o','runner','bench.v')
    if not ret['compile']:
        ret['sim']=call(d,'sim','vvp','-N','runner','-sdf-verbose')
        (d/'runner').unlink()
    dump(d/'return.json',ret);print(d.name,ret)
for engine in ('iv','x'):
    for mode,text in [('scalar_cal',cal),('scalar_series',fixture),('ordinary_pulse',(A/'ordinary.v').read_text().replace('(I=>O)=(47,47);','(I=>O)=(47,47);\n    specparam PATHPULSE$=0;'))]:
        d=B/(engine+'_'+mode);d.mkdir()
        (d/'bench.v').write_text(text)
        if mode=='scalar_series':
            for p in ('three.txt','five.txt'):shutil.copyfile(hist/p,d/p)
        if mode=='ordinary_pulse':shutil.copyfile(A/'ordinary/iv_pulse/sample.sdf',d/'sample.sdf')
        if engine=='iv':iv(d,mode=='ordinary_pulse')
        else:xrun(d,lib=False,annotate=(mode=='ordinary_pulse'))
# The original generated Makefile escaped the UTF-8 project path in VERILATOR_ROOT.
# Build a fresh copy. Override the Make variable with the actual path through make's argv.
d=B/'vl_override';d.mkdir()
shutil.copyfile(A/'ordinary.v',d/'bench.v')
r={}
r['compile']=call(d,'compile','verilator','--cc','--main','--timing','--exe','--top-module','check','bench.v')
if not r['compile']:
    r['make']=call(d,'make','make','-C','obj_dir','-f','Vcheck.mk','-j1','VERILATOR_ROOT='+os.environ['VERILATOR_ROOT'])
    if not r['make']:
        r['sim']=call(d,'sim','obj_dir/Vcheck')
        shutil.rmtree(d/'obj_dir')
dump(d/'return.json',r)
print(d.name,r)
