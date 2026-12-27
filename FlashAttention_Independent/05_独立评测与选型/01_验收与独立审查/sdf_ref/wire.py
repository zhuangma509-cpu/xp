"""Single-site interconnect challenge. Preserve sink CELL, replace source loads with plain buffers."""
from pathlib import Path
import json,os,re,hashlib,shutil,subprocess,sys,time,shlex
R=Path(__file__).resolve().parent
B=R/sys.argv[1]
G=R.parents[1]/'02_工程可靠性/guard6_fast'
D=R.parents[2]/'04_联合优化/results/guard6/probe/post_time_fast.sdf'
def read(q):return q.read_text()
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def dump(p,o):p.write_text(json.dumps(o,indent=2)+'\n')
V=read(G/'grid1/plain_paired_ref.v')
S=read(G/'grid1/plain_paired_ref.sdf')
site=re.search(r'\(INSTANCE (.+)\)',S)[1]
target=chr(92)+site.split('/')[-1].replace(chr(92),'')+' '
layer=site.rsplit('/',1)[0]
refs={x.split()[2].split('/')[-1]:x.strip() for x in read(D).splitlines() if '(INTERCONNECT ' in x and x.split()[2].startswith(site+'/')}
assert set(refs)=={'CI','DI[0]','S[1]','S[0]'}
labels=['DI[0]','S[0]','S[1]','CI']
changes=[1300,500,800,1100]
pins={'DI[0]':'D0','S[0]':'S0','S[1]':'S1','CI':'CI'}
def case(design,probe,shift):
    scalar=design=='scalar';vendor=design.startswith('vendor')
    if vendor:src=read(G/'native1/111_paired.v');s=read(G/'native1/111_paired.sdf')
    else:src=V;s=S
    wrapper=src[src.index('module micro'):src.index('module branch;')]
    logic=src[:src.index('module micro')]
    if scalar:
        logic=logic.replace('input [3:0] DI,S','input D0,S0,S1')
        logic=logic.replace("DI[1]","1'b0")
        for x,y in pins.items():logic=logic.replace(x,y);s=s.replace(x,y)
    source=chr(96)+'celldefine\n'+"""module driver1(input I,output O);
  assign O=I;
  specify (I=>O)=(27,27);endspecify
endmodule
"""+chr(96)+'endcelldefine\n'
    bench=logic+source+wrapper+"""module branch;
reg r0,r1,rd,rc;
wire ci; wire [3:0] di,s;
wire [3:2] unused;wire [21:20] low;wire [3:0] o={unused,low};wire [3:0] co;
assign di[3:1]=0;assign s[3:2]=0;
driver1 b0(r0,s[0]);
driver1 b1(r1,s[1]);
driver1 bd(rd,di[0]);
driver1 bc(rc,ci);
"""
    link=".DI({3'b0,di[0]}),.S({2'b0,s[1],s[0]})"
    if scalar:link='.D0(di[0]),.S0(s[0]),.S1(s[1])'
    if design in ['full','vendor_full']:link='.DI(di),.S(s)'
    bench+=('CARRY4 ' if vendor else 'x2 ')+target+"(.CI(ci),.CYINIT(1'b0),"+link+",.O({unused,low}),.CO(co));\n"
    bench+='always @(o) if($time>=120000) $display("O %0t %b",$time,o);\n'
    if probe:
        for position,key in enumerate(labels):
            sig=target+'.'+(pins[key] if scalar else key)
            raw=['di[0]','s[0]','s[1]','ci'][position]
            bench+=f'always @({raw}) if($time>=120000) $display("SRC {position} %0t %b",$time,{raw});\n'
            bench+=f'always @({sig}) if($time>=120000) $display("DST {position} %0t %b",$time,{sig});\n'
    bench+="""initial begin
  #110000; rd=0; rc=0; r0=0; r1=0;
  #10000; rd=1;
  #5000; r0=1;
  #5000; r1=1;
  #5000; rc=1;
  #5000; rc=0;
  #5000; r1=0;
  #5000; r0=0;
  #5000; if(o!==4'b0010)$display("INIT_BAD");
  r0=1; #1;r1=1;#2;rc=1;
  #14001; $display("END %0t %b %b",$time,o,co); $finish;
end
endmodule
"""
    assert s.endswith(')\n)\n')
    s=s[:-2]+'(CELL\n  (CELLTYPE "flash_attention_top")\n  (INSTANCE )\n  (DELAY (ABSOLUTE\n'
    delays=[]
    for kk,key in enumerate(labels):
        w=refs[key]
        # Preserve target exactly, permit ordinary scalar source for every arc.
        w=w.replace(w.split()[1],layer+'/'+['bd','b0','b1','bc'][kk]+'/O')
        if scalar:w=w.replace(site+'/'+key+' ',site+'/'+pins[key]+' ')
        delta=changes[kk] if shift else 0
        w=re.sub(r'(\d+\.\d+)',lambda m:f'{float(m[1])+delta:.1f}',w)
        delays.append(int(float(re.findall(r'\( *([\d.]+):',w)[0])))
        s+='      '+w+'\n'
    s+='  ))\n)\n)\n'
    assert s.count('(')==s.count(')')
    return bench,s,delays
def run(name,v,sdf,expected,design,probe,opts):
    d=B/name;d.mkdir()
    (d/'bench.v').write_text(v);(d/'wire.sdf').write_text(sdf)
    extra=[];lib=[]
    if design.startswith('vendor'):
        extra=[str(Path(os.environ['VIVADO_BIN']).parent/'data/verilog/src/glbl.v')]
        lib=['work.glbl','-L','simprims_ver','-L','unimacro_ver','-L','secureip']
    commands=[['xvlog','bench.v',*extra],['xelab','work.micro',*lib,'-sdfmin',f'/micro/dut={d}/wire.sdf',
        '-transport_int_delays','-pulse_int_r','0','-pulse_r','0',*opts,'-s','wire','-mt','2'],['xsim','wire','-runall']]
    for cmd in commands:
        with (d/'commands.txt').open('a') as log,(d/(cmd[0]+'.stdout')).open('w') as dest:
            print(shlex.join(cmd),file=log,flush=True)
            p=subprocess.run(cmd,stdout=dest,stderr=subprocess.STDOUT,cwd=d,timeout=75)
            print('exit',p.returncode,file=log)
            assert p.returncode==0
    el=read(d/'xelab.stdout');sim=read(d/'xsim.stdout')
    assert el.count('43-3452')==1 and 'SW Build 6299465' in sim and 'Time resolution is 1 ps' in sim
    assert 'INIT_BAD' not in sim and 'Fatal:' not in sim
    warnings=re.findall(r'^WARNING: (?!\[XSIM 43-3431\]).*',el+'\n'+sim,re.M)
    obs=[(int(t),v) for t,v in re.findall(r'^O (\d+) (\w+)$',sim,re.M)]
    final=re.findall(r'^END (\d+) (\w+) (\w+)$',sim,re.M)
    assert len(final)==1
    src=[];dst=[];exposed=[];out=[]
    for k in range(4):
        t=120000+5000*k
        if probe:
            for dest,tag in [(src,'SRC'),(dst,'DST')]:
                ts=[int(x) for x in re.findall(f'^{tag} {k} '+r'(\d+) 1$',sim,re.M) if t<=int(x)<t+5000]
                assert len(ts)==1,(name,tag,ts)
                dest.append(ts[0]-t)
            exposed.append(dst[k]-src[k])
        out.append([(et-t,b) for et,b in obs if t<=et<t+5000])
    assert all(out)
    shutil.rmtree(d/'xsim.dir')
    return dict(case=name,expected_wire=expected,src=src,dst=dst,exposed=exposed,observed=out,
                last=[row[-1][0] for row in out],end=final[0],warning=warnings)
if __name__=="__main__":
    cases=[]
    for style,name,probe,opts in [('vector','vector',True,[]),('scalar','scalar',True,[]),('vendor','vendor3',True,[]),
        ('vendor','vendor4',True,['-pulse_e','0']),('vendor','no_internal',False,[]),
        ('vendor','debug',True,['--debug','all']),('vendor_full','joined_inputs',True,[])]:
        for shift in (False,True):
            v,s,delay=case(style,probe,shift)
            cases.append((name+('_shift' if shift else '_base'),v,s,delay,style,probe,opts))
    dump(B/'forecast.json',dict(source=refs,units='ps',hypothesis='If every interconnect contributes the commanded delay, last output of isolated transitions should shift exactly by [1300,500,800,1100] ps, even when input pins coincide.',plan=[(name,sha(v),sha(s),delay,opts) for name,v,s,delay,style,probe,opts in cases]))
    report=[]
    print('plan sha256',sha(read(B/'forecast.json')))
    for vals in cases:
        while int(re.search(r'MemAvailable:\s+(\d+)',read(Path('/proc/meminfo')))[1]) < 8*1024*1024:time.sleep(10)
        x=run(*vals)
        if x['case'].endswith('_shift'):
            x['observed_shift']=[b-a for a,b in zip(report[-1]['last'],x['last'])]
        report.append(x);dump(B/'summary.json',report)
        print(x['case'],x['exposed'],x['last'],x['end'],x.get('observed_shift'),len(x['warning']))
