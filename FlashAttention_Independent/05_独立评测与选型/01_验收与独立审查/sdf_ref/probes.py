"""Falsify generalizations using ordinary small cells, fixed hypotheses and new schedules."""
from pathlib import Path
import hashlib,json,subprocess,sys,shlex,re,shutil,time
from collections import Counter
R=Path(__file__).resolve().parent
E=R.parents[1]/'02_工程可靠性'
G=E/'guard6_fast/grid1'
W=E/'address'
B=R/sys.argv[1]
def r(q):return q.read_text()
def j(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2)+'\n')
def sh(x):return hashlib.sha256(x.encode()).hexdigest()
def tab(path,key):return [x.split()[1:] for x in r(path).splitlines() if x.startswith(key+' ')]
def unit(top,v,s=None,mode='max',flags=[]):
    return (top,v,s,mode,flags)
def run(case,setting):
    top,v,s,mode,flags=setting
    d=B/case;d.mkdir()
    assert 'CARRY4' not in v and 'LUT3' not in v
    (d/'bench.v').write_text(v)
    opts=[]
    if s:
        (d/'sample.sdf').write_text(s)
        opts=['-sdf'+mode,f'/{top}/dut={d}/sample.sdf']
    tasks=[('xvlog',['xvlog','bench.v']),
           ('xelab',['xelab','work.'+top,*opts,'-transport_int_delays','-pulse_int_r','0','-pulse_r','0',*flags,'-s','probe','-mt','2']),
           ('xsim',['xsim','probe','-runall'])]
    for stage,cmd in tasks:
        with open(d/'commands.txt','a') as log,open(d/(stage+'.stdout'),'w') as out:
            print(shlex.join(cmd),flush=True,file=log)
            rc=subprocess.run(cmd,cwd=d,timeout=60,stdout=out,stderr=subprocess.STDOUT)
            print('exit',rc.returncode,file=log)
            assert rc.returncode==0
    el=r(d/'xelab.stdout')
    assert el.count('43-3452')==int(bool(s)) and el.count('WARNING:')==el.count('43-3431')
    p=d/'xsim.stdout'
    assert 'SW Build 6299465' in r(p) and 'Time resolution is 1 ps' in r(p)
    assert not re.search(r'^(WARNING|Fatal|ERROR|INIT_BAD)',r(p),re.M)
    shutil.rmtree(d/'xsim.dir')
    return p
def oracle(a,b,D,P):
    if a<P and D<a+b<D+P:return '0xxx'
    if a>=P and D<b<D+P:return '01x0'
    if a>=P and D<a+b<D+P:return '0x0x'
    return '0100'
def cold():
    # Preserve the exact first-read 87 stimulus and active SDF. Substitute only a 4-bit Boolean implementation.
    s=r(W/'order87/sample.sdf').replace('CARRY4','logic4')
    inputs=re.findall(r'\(IOPATH (\S+) (\S+) ',s.split('(INSTANCE core/absent)')[0])
    assert len(inputs)==12
    block=chr(96)+'celldefine\n'+"""module logic4(input CI,CYINIT,input [3:0] DI,S, output [3:0] CO,O);
wire c0 = CI | CYINIT;
wire c1 = S[0]? c0 : DI[0];
wire c2 = S[1]? c1 : DI[1];
wire c3 = S[2]? c2 : DI[2];
wire c4 = S[3]? c3 : DI[3];
assign CO={c4,c3,c2,c1};
assign O=S ^ {c3,c2,c1,c0};
specify
"""+''.join('(%s => %s)=(0,0);\n'%(i,o) for i,o in inputs)+"""specparam PATHPULSE$=0;
endspecify
endmodule
"""+chr(96)+'endcelldefine\n'
    v=r(W/'order87/sample.v').replace('CARRY4','logic4').replace('module check_course;',block+'module check_course;')
    # Delayed read distinguishes long-lived unknowns from a sampling coincidence.
    v=v.replace('#1500;','#495750;')
    yield 'first_87',unit('check_course',v,s)
    # Keep positive separations. At zero, apply CI before S[0] instead of after.
    v=v.replace('s0=0;#(d);ci=0;', 'if(d==0) begin ci=0;#0;s0=0;end else begin s0=0;#(d);ci=0;end')
    yield 'first_87_ci_first',unit('check_course',v,s)
    # A pure Verilog LUT equivalent. Extract only the r0 LUT records and drive the 515/961/975 ps sequence.
    for p in (50,20):
        file=r(W/'isolated/fast_max/fixture.sdf').split('(CELL \n')
        s=file[0]+'(CELL \n'+file[1].replace('LUT3','mux3').replace('INSTANCE core/r0','INSTANCE r0').replace('50.0',str(p)+'.0')+')\n'
        v=chr(96)+'timescale 1ps/1ps\n'+chr(96)+'celldefine\n'+"""module mux3(input I0,I1,I2,output O);
assign O = I1 ? I0 : I2;
specify
  (I0=>O)=(0,0);
  (I1=>O)=(0,0);
  (I2=>O)=(0,0);
  specparam PATHPULSE$=0;
endspecify
endmodule
"""+chr(96)+'endcelldefine\n'+"""module flash_attention_top(input a,b,c,output y); wire keep; mux3 r0(a,b,c,keep); assign y=keep; endmodule
module check;
reg a,b,c;
wire y;
integer d;
flash_attention_top dut(a,b,c,y);
initial begin
  #515; a=0; #446; b=0; #14; c=0; #494775;
  $display("FIRST %0t %b",$time,y);
  for(d=0;d<=100;d=d+1) begin
    a=1'bx;b=1'bx;c=1'bx;#5000;
    if(y!==1'bx) $display("INIT_BAD %0d %b",d,y);
    a=0; #446; b=0; #(d); c=0; #495750;
    $display("POINT %0d %b",d,y);
  end
  $display("DONE"); $finish;
end
endmodule
"""
        yield 'first_mux_'+str(p),unit('check',v,s)
def scale():
    # Separate the module timescale and the SDF TIMESCALE. Stimulus is always in ps.
    ps=r(G/'plain_paired_ref.v')
    ns=r(R/'repeat/g_nslogic/bench.v')
    sf=r(G/'plain_paired_ref.sdf')
    sf_ns=re.sub(r'(?<![\w.])(\d+\.0)\b',lambda m:'%.3f'%(float(m[1])/1000),sf[sf.index('(CELL '):])
    sf_ns=sf[:sf.index('(CELL ')].replace('TIMESCALE 1ps','TIMESCALE 1ns')+sf_ns
    assert '0.053:0.079:0.079' in sf_ns and '0.050' in sf_ns
    for name,v,s in [('ns_absent',ns,None),('ns_ns',ns,sf_ns),('ps_ns',ps,sf_ns)]:
        yield name,unit('micro',v,s,'min')
def tests():
    v=r(G/'plain_paired_full.v')
    s=r(G/'plain_paired_full.sdf')
    for D,P in [(11,33),(20,20),(5,64),(5,99)]:
        ns=s.replace('PATHPULSE (50.0)','PATHPULSE (%d.0)'%P).replace('90.0:112.0:112.0','%d.0:112.0:112.0'%(95-D))
        yield 'pulse_%d_%d'%(D,P),unit('micro',v,ns,'min')
def fit(case,path):
    if case.startswith('first_87'):
        ref=W/'order87/sim.log'
        a=tab(path,'POINT');b=tab(ref,'POINT')
        assert len(a)==len(b)==321 and tab(path,'RESET')==tab(ref,'RESET')
        diffs=[(x,y) for x,y in zip(a,b) if x!=y]
        return dict(first=tab(path,'FIRST'),zero=a[0],matches=321-len(diffs),first_diffs=diffs[:4],
                    obs=tab(path,'OBS')[:23],wrong_per_variant=[sum(x[k]!='0000' for x in a) for k in range(1,7)])
    if case.startswith('first_mux'):
        p=int(case.split('_')[-1])
        data=tab(path,'POINT')
        assert len(data)==101
        return dict(first=tab(path,'FIRST'),wrong=[int(a) for a,q in data if q!='0'],
                    exceptions=[(a,q) for a,q in data if q!=('x' if 0<int(a)<p else '0')])
    data=tab(path,'DATA')
    assert len(data)==128**2 and all(c=='0011' for a,b,q,c in data)
    stat=dict(values=Counter(x[2] for x in data),trace=tab(path,'TRANS'))
    if case.startswith('pulse'):
        D,P=map(int,case.split('_')[1:])
        diffs=[(a,b,oracle(int(a),int(b),D,P),y) for a,b,y,c in data if y!=oracle(int(a),int(b),D,P)]
        stat.update(mismatch=len(diffs),examples=diffs[:6])
    return stat
sets=dict([*tests(),*scale(),*cold()])
j(B/'predictions.json',{name:dict(src=sh(v),sdf=sh(s) if s else None,forecast=(
    Counter(oracle(a,b,*map(int,name.split('_')[1:])) for a in range(1,129) for b in range(1,129))
    if name.startswith('pulse_') else None)) for name,(_,v,s,_,_) in sets.items()})
print('predictions',sh(r(B/'predictions.json')))
summary={}
for name,x in sets.items():
    while int(re.search(r'MemAvailable:\s+(\d+)',r(Path('/proc/meminfo')))[1])<8*1024*1024:time.sleep(15)
    p=run(name,x)
    ans=fit(name,p)
    print(name,{k:v for k,v in ans.items() if k not in ('obs','wrong','trace')})
    summary[name]=ans
    j(B/'summary.json',summary)
