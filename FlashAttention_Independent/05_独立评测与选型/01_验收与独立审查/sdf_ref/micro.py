"""Bounded independent XSim replays and counterexamples, plain Verilog only."""
import hashlib, json, os, re, shlex, shutil, subprocess, sys, time
from pathlib import Path
A=Path(__file__).resolve().parent
E=A.parents[1]/'02_工程可靠性'
B=A/sys.argv[1]
def sha(x):return hashlib.sha256(x.encode()).hexdigest()
def read(p):return p.read_text()
def dump(p,d):p.write_text(json.dumps(d,indent=2,ensure_ascii=False)+'\n')
def sub(x,y,z):
    assert x.count(y)==1,y
    return x.replace(y,z)
g=E/'guard6_fast/grid1'
g0=read(g/'plain_paired_ref.v')
gs=read(g/'plain_paired_ref.sdf')
a0=read(E/'address/focus_bits.v')
three=['-transport_int_delays','-pulse_int_r','0','-pulse_r','0']
four=[*three,'-pulse_e','0']
two=three[:-2]
def ns(x):
    """Independent physical units. Preserve the original ps values including transitions."""
    x=sub(x,'1ps/1ps','1ns/1ps')
    x=re.sub(r'#(\d+)',lambda m:'#('+format(int(m[1])/1000,'.3f')+')',x)
    x=re.sub(r'=\((\d+),(\d+)\);',lambda m:'=(%.3f,%.3f);'%(int(m[1])/1000,int(m[2])/1000),x)
    x=x.replace('#(a);','#(a*0.001);').replace('#(b);','#(b*0.001);').replace('#(t-1200);','#((t-1200)*0.001);')
    return x.replace('PATHPULSE$=50;', 'PATHPULSE$=0.050;')
def gt():
    # Exact copies, plus a no-SDF control retaining the original non-uniform bit paths.
    yield 'g_old4',g0,gs,four
    yield 'g_same3',g0,gs,three
    yield 'g_s2',g0,gs,two
    yield 'g_rawspec3',g0,None,three
    yield "g_rawspec4",g0,None,four
    yield 'g_nosdf4',read(g/'plain_paired_noSDF.v'),None,four
    yield 'g_ns3',ns(g0).replace(chr(36)+"time",chr(36)+"realtime"),gs,three
    psdrv=g0[g0.index("module micro"):]
    pslogic=g0[:g0.index("module micro")]
    bothns=ns(g0).replace(chr(36)+"time",chr(36)+"realtime")
    bothns=bothns.replace("s[0]=1;","s[0]=1; if(tr) $display(\"S0 %0t\",$realtime);").replace("s[1]=1;","s[1]=1; if(tr) $display(\"S1 %0t\",$realtime);").replace("ci=1; #(1.000); tr=0;","ci=1; if(tr) $display(\"CI %0t\",$realtime); #(1.000); tr=0;")
    yield "g_nsdriver",pslogic+"`timescale 1ns/1ps\n"+bothns[bothns.index("module micro"):],gs,three
    yield "g_nslogic",bothns[:bothns.index("module micro")]+"`timescale 1ps/1ps\n"+psdrv,gs,three
    yield 'g_all3',read(g/'plain_paired_full.v'),gs,three
    yield 'g_all4',read(g/'plain_paired_full.v'),gs,four
    yield 'g_all3_P20',read(g/'plain_paired_full.v'),gs.replace('PATHPULSE (50.0)','PATHPULSE (20.0)'),three
    yield 'g_all3_P00',read(g/'plain_paired_full.v'),gs.replace('PATHPULSE (50.0)','PATHPULSE (0.0)'),three
    yield 'g_all3_late',sub(read(g/'plain_paired_full.v'),'ci=1; #1000; tr=0;','ci=1; #14001; tr=0;'),gs,three
    # Keep the same caller variables and repack downstream of the port.
    separate=sub(sub(g0,'assign o={unused,low};','wire [3:0] separate; assign {unused,low}=separate; assign o={unused,low};'),'.O({unused,low})','.O(separate)')
    yield 'g_forward3',separate,gs,three
    # Shift ending sample beyond a full 14 ns and reverse traversal, keep initial-state validation.
    gb=sub(sub(sub(g0,'a=1;a<=128;a=a+1','a=128;a>=1;a=a-1'),'b=1;b<=128;b=b+1','b=128;b>=1;b=b-1'),'ci=1; #1000; tr=0;','ci=1; #14001; tr=0;')
    yield 'g_back3',gb,gs,three
    # Change ordering, preserving path values.
    seq=[w for w in gs.splitlines() if 'IOPATH' in w]
    yield 'g_reverse3',g0,sub(gs,'\n'.join(seq),'\n'.join(reversed(seq))),three
    yield 'g_o03',g0,gs,[*three,'--O0']
    yield 'g_dbg3',g0,gs,[*three,'--debug','all']
def at():
    yield 'a_old3',a0,None,three
    yield 'a_ns3',ns(a0).replace(chr(36)+"time",chr(36)+"realtime"),None,three
    yield 'a_dbg3',a0,None,[*three,'--debug','all']
    yield 'a_o03',a0,None,[*three,'--O0']
    ac=sub(a0,'  slot joined(d,s,v,{other,group});\n  slot whole(d,s,v,flat);','  slot whole(d,s,v,flat);\n  slot joined(d,s,v,{other,group});')
    yield 'a_order3',ac,None,three
    ab=sub(sub(a0,'(i+1399)','(3801-i)'),'#2500;','#14001;')
    yield 'a_back3',ab,None,three
    an=re.sub(r'  always @.*\n','',a0)
    yield 'a_unseen3',an,None,three
    # Remove the whole control from elaboration. The now-unconnected aliases are outputs only.
    single=sub(sub(sub(an,'  slot whole(d,s,v,flat);',''),' || flat[3:0]!==7',''),'wire [4:0] flat;', 'wire [4:0] flat=5\'bzzzzz;')
    yield 'a_lonely3',single,None,three
    # Remove the sibling's transition. Keep grouped port and signal declarations.
    yield 'a_static3',sub(a0,'#(t-1200);v=1;','#(t-1200);v=0;'),None,three
    # Probe whether the vulnerable interval for v also depends on the delay of the auxiliary path.
    for delay in (20,211,410,900):
        yield f'a_aux{delay}',sub(a0,'(124,124)',f'({delay},{delay})'),None,three
def mt():
    # A new ordinary mux. No vendor module, glbl, known data and no event probes.
    for corner in ('slow_max','fast_min'):
        s=read(E/f'annotation/mux/x_{corner}_50/sample.sdf')
        s=s[:s.index('(CELL \n')]+s[s.rindex('(CELL \n'):]
        for rev in [0,1]:
            v="""`timescale 1ps/1ps
`celldefine
module plainmux(input I0,I1,I2,output O);
  assign O = I1 ? I0 : I2;
  specify
    (I0=>O)=(0,0);
    (I1=>O)=(0,0);
    (I2=>O)=(0,0);
    specparam PATHPULSE$=0;
  endspecify
endmodule
`endcelldefine
module flash_attention_top(input a,b,c,output q);
  wire keep; plainmux pcell(a,b,c,keep); assign q=keep;
endmodule
module check;
  reg a,b,c;
  wire q;
  flash_attention_top dut(a,b,c,q);
  integer v,x,i,r,d;
  initial begin
    for (x=0;x<8;x=x+1) begin
      {c,b,a}=x; #2000;
      $display("TRUTH %0d %b",x,q);
    end
    for (v=0;v<2;v=v+1)
    for (r=0;r<2;r=r+1)
    for (i=0;i<2;i=i+1)
    for (d=175;d>=0;d=d-1) begin
      b=v; #1000;
      a=r; c=r; #1000;
      if (b) begin c=(OPP ? r : !r); #1000; a=!r; end
      else begin a=(OPP ? r : !r); #1000; c=!r; end
      #1500;
      if (q!==!r) $display("BAD_PRE %0d %0d %0d %0d %b",v,r,i,d,q);
      if (i) begin if (v) c=!c; else a=!a; end
      #(d);
      if (v) a=r; else c=r;
      #14001;
      $display("M %0d %0d %0d %0d %b",v,r,i,d,q);
    end
    $display("MUX_END"); $finish;
  end
endmodule
""".replace('OPP',str(rev))
            yield f'm_{corner}_{rev}',v,s,three
def one(name,v,s,flags):
    d=B/name;d.mkdir()
    (d/'bench.v').write_text(v)
    top='micro' if name[0]=='g' else 'check'
    mode='max' if 'slow_max' in name else 'min'
    ann=[]
    if s:
        (d/'test.sdf').write_text(s)
        ann=['-sdf'+mode,f'/{top}/dut={d}/test.sdf']
    assert not re.search(r'\b(LUT[0-9]|CARRY4|glbl|[a-z]+prims_ver)\b',v)
    for stage,cmd in [('compile',['xvlog','bench.v']),('elab',['xelab','work.'+top,*ann,*flags,'-s','standalone','-mt','2']),('sim',['xsim','standalone','-runall'])]:
        with open(d/'commands.txt','a') as c,open(d/(stage+'.log'),'w') as f:
            print(shlex.join(cmd),file=c,flush=True)
            p=subprocess.run(['/usr/bin/time','-v','-o',stage+'.usage',*cmd],cwd=d,stdout=f,stderr=subprocess.STDOUT,timeout=60)
            print('exit',p.returncode,file=c)
            assert p.returncode==0,(d,stage)
    el=read(d/'elab.log')
    sim=read(d/'sim.log')
    assert el.count('43-3452')==int(bool(s))
    assert 'Time resolution is 1 ps' in sim and 'SW Build 6299465' in sim
    assert not re.search(r'^(Fatal|ERROR|INIT_BAD|BAD_|WARNING(?!: \[XSIM 43-3431\]))',read(d/'compile.log')+'\n'+el+'\n'+sim,re.M)
    lines=sim.splitlines()
    stat=dict(name=name,sha256=sha(v),sdf=sha(s) if s else None)
    if name[0]=='g':
        a={(int(i),int(j)):(y,c) for _,i,j,y,c in [x.split() for x in lines if x.startswith('DATA ')]}
        assert len(a)==128**2 and 'MICRO_END' in lines and all(c=='0011' for y,c in a.values())
        stat['values']={y:sum(z==y for z,c in a.values()) for y in sorted({z for z,c in a.values()})}
        wrong={ij for ij,(y,c) in a.items() if y!='0100'}
        dt=7 if name=='g_reverse3' else 5
        expected=set() if name in ('g_s2','g_forward3') or name.startswith('g_all') else {(i,j) for i,j in a if i+j<dt}
        stat.update(count=len(a),wrong=len(wrong),mismatch=len(wrong^expected),first=sorted(wrong)[:16],
                    trace=[x for x in lines if x.startswith(('CAL ','TRANS ','TEST '))])
    elif name[0]=='a':
        w=[x.split() for x in lines if x.startswith('POINT ')]
        assert len(w)==2402 and w[0][1]=='2614' and any(x.startswith('END_STATE ') for x in lines)
        a={int(t):y for _,t,y,f in w[1:]}
        assert set(a)==set(range(1400,3801))
        assert all(f==('zzzz' if name=='a_lonely3' else '1000') for _,_,_,f in w)
        wrong={t for t,y in a.items() if y!='1000'}
        expected=set(range(2540,2628)) if name!='a_static3' else set()
        stat.update(count=len(a),wrong=len(wrong),mismatch=len(wrong^expected),first=sorted(wrong)[:4],last=sorted(wrong)[-4:],
                    values={y:list(a.values()).count(y) for y in sorted(set(a.values()))},trace=[x for x in lines if x.startswith('TRACE ')])
    else:
        a={(int(s),int(r),int(i),int(t)):y for _,s,r,i,t,y in [x.split() for x in lines if x.startswith('M ')]}
        assert len(a)==2**3*176 and 'MUX_END' in lines
        assert [x for x in lines if x.startswith('TRUTH ')]==['TRUTH %d %d'%(i,(0xb8>>i)&1) for i in range(8)]
        wrong={k for k,y in a.items() if y!=str(k[1])}
        expected=set()
        t0,t2=(117,149) if mode=='max' else (49,44)
        for sel,r,i,t in a:
            ts,tu=(t0,t2) if sel else (t2,t0)
            if i and max(0,tu-ts)<t<min(tu,tu-ts+50):expected.add((sel,r,i,t))
        stat.update(count=len(a),wrong=len(wrong),unknown=sum(y=='x' for y in a.values()),mismatch=len(wrong^expected),
                    first=sorted(wrong^expected)[:8])
    dump(d/'analysis.json',stat)
    # Unique run directory created above. Remove only newly generated compiler caches.
    if (d/'xsim.dir').is_dir():shutil.rmtree(d/'xsim.dir')
    return stat
if __name__=="__main__":
    cases=[*gt(),*at(),*mt()]
    dump(B/'plan.json',[dict(name=k,sha256=sha(v),sdf=sha(s) if s else None,flags=f) for k,v,s,f in cases])
    out=[]
    for args in cases:
        while int(re.search(r'MemAvailable:\s+(\d+)',read(Path('/proc/meminfo')))[1])<8*1024*1024:time.sleep(15)
        s=one(*args)
        print(s['name'],s['count'],s['wrong'],s['mismatch'])
        out.append(s)
        dump(B/'summary.json',out)
