"""Locate the first non-X address error after all-PATHPULSE removal in 307 slow slice only."""
from incident import *
from micro import trial
out=P/sys.argv[1];out.mkdir()
a=P/'address307/trace'
s=P/'pulse_link/307_slow_all'
k='core/addr[11]_INST_0'
samples=lambda x:next(line.split()[8].lower() for line in (x/'samples.txt').open() if line.startswith('B 604000 '))
got=samples(s);ref=samples(P/'gate307/rtl')
assert int(got,16)^int(ref,16)==(1<<12)|(1<<14)
state={};initial={};changes=[]
for line in (s/'events.txt').open():
    kind,t,p,v=line.split();t=int(t)
    if t>604000:break
    if not p.startswith(k+'/'):continue
    pin=p.split('/')[-1]
    state[pin]=v
    if t<=594000:initial[pin]=v
    else:changes.append((t,pin,v))
def vector(row,tag):return ''.join(row[f'{tag}[{j}]'] for j in range(3,-1,-1))
data=[state['CI'],state['CYINIT'],vector(state,'DI'),vector(state,'S')]
observed=vector(state,'O');expected=carry(data)[0]
assert observed=='0010' and expected=='1000' and observed==format((int(got,16)>>11)&15,'04b')
print(datetime.datetime.now(),data,observed,expected,flush=True)
source=(s/'cone.sdf').read_text()
chunks=source.split('\n(CELL ')
actual=next(c for c in chunks if ('(INSTANCE '+k+')') in c.replace('\\',''))
sdf=out/'cell.sdf';sdf.write_text(chunks[0]+'\n(CELL '+actual+'\n)\n')
assert '(PATHPULSE ' not in actual and actual.count('(')+1==actual.count(')')
v=out/'fixture.v'
model=r"""`timescale 1ps/1ps
module test; flash_attention_top dut(); initial begin #650000;$display("MICRO_END");$finish;end endmodule
module flash_attention_top; unit core(); endmodule
module unit;
  reg [3:0] DI,S;wire [2:0] unused;wire co;wire [87:0] addr;
  CARRY4 \addr[11]_INST_0 (.CI(1'b0),.CO({co,unused}),.CYINIT(1'b0),
    .DI({DI[3],DI[2],DI[1],DI[0]}),.O(addr[14:11]),.S({S[3],S[2],S[1],S[0]}));
  always @(DI,S,addr) $display("CHANGE %0t %b %b %b",$time,DI,S,addr[14:11]);
  initial begin #594000;
"""
for window in ['raw','spaced']:
    model+=f"DI=4'b{vector(initial,'DI')};S=4'b{vector(initial,'S')};\n"
    base=594000
    for t,p,v0 in changes:
        if p.startswith(('S[','DI[')):
            model+=f"#{t-base if window=='raw' else 2000}; {p}=1'b{v0};\n";base=t
    model+=f'#{604000-base if window=="raw" else 2000}; $display("PROBE {window} %0t %b %b %b",$time,DI,S,addr[14:11]); #2000;\n'
v.write_text(model+'end\nendmodule\n')
stamp(out,[Path(__file__),a/'cone.v',s/'cone.sdf',s/'events.txt',s/'samples.txt',P/'gate307/rtl/samples.txt',sdf,v])
sim=trial(out/'ug900','ug900','test',v,sdf)
r=dict(cone_observed=got,rtl=ref,CI_DI_S=data,ideal_O=expected,observed_O=observed,events=changes,micro=[x for x in sim.splitlines() if x.startswith('PROBE ')])
(out/'result.json').write_text(json.dumps(r,indent=2));print(r)
