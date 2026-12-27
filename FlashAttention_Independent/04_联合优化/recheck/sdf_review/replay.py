"""Independent, isolated XSim micro review. Always pass a nonexistent local subdirectory."""
from pathlib import Path
import os,re,hashlib,collections,random,shlex,json,sys,subprocess,shutil,datetime
D=Path(__file__).resolve().parent; T=D.parent/'timing'
RAW=D.parents[1]/'results/guard6/probe/post_time.sdf'
GLBL=Path(os.environ['VIVADO_BIN']).parent/'data/verilog/src/glbl.v'
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def vectors():
    ref=T/'five_check/paired_323_403/params.txt'
    orig=[tuple(map(int,l.split())) for l in ref.read_text().splitlines()]
    assert len(set(orig))==len(orig)==21997
    r=random.Random(20261226)
    # Extra independent trials, densely crossing all three boundaries.
    near=set(); existing=set(orig)
    for m in (78,79,80,81,82):
        for w in (321,322,323,324,325):
            for last in (78,79,80,81,82):
                for first in (1,8,21,33,57,76):
                    near.add((first,m-first,w-last,last))
    while len(near-existing)<4096:
        near.add(tuple(r.randint(1,u) for u in (85,85,336,90)))
    extra=sorted(near-existing)[:4096]
    three=[(a,b) for a in range(1,101) for b in range(1,121)]
    r.shuffle(three); r.shuffle(orig);r.shuffle(extra)
    return three,orig+extra,set(extra)
def cut():
    raw=RAW.read_text()
    assert sha(RAW)=='048864fb1ca9223e59b73b4ebd34348f177451562df774ff79cb526c36097635'
    blocks=raw.split('(CELL \n')
    selected=[]
    for n in (1,2,3):
        key=rf'(INSTANCE core/math\[{n}\]\.unit/step\[13\]\.sampled\.bb_reg\[4\]_srl2_i_2)'
        cells=['(CELL \n'+cell for cell in blocks if key in cell]
        assert len(cells)==1 and cells[0].count('IOPATH')==6
        assert cells[0] in (T/'actual/cells.sdf').read_text()
        selected.append(cells[0])
    return blocks[0]+''.join(selected)+')\n'
def design(native):
    # Independent testbench for the two- and four-gap sweeps. Raw CARRY4
    # instance names match the original. In the plain arm no vendor lib is used.
    ver="""`timescale 1ps/1ps
module tb;
 flash_attention_top dut();
 initial begin wait(dut.core.done==3'b111); #1500; $display("REVIEW_END"); $finish; end
endmodule
module flash_attention_top; coretype core(); endmodule
module coretype;
 wire [2:0] done;
"""
    sdf=cut()
    for n in (1,2,3):ver+=rf' line{n} \math[{n}].unit (done[{n-1}]);'+'\n'
    ver+='endmodule\n'
    if not native:
        # Keep the same modpaths in both arms. A plain MUX/XOR network,
        # without an AMD library. The SDF cell type alone is changed.
        for n in (1,2,3):
            group=sdf.split('(CELL \n')[n]
            arcs=re.findall(r'\(IOPATH (\S+) (\S+) \([\d.]+:([\d.]+):',group)
            assert len(arcs)==6
            ver+='''`celldefine
module simple%d(input CI, input [3:0] DI,S, output [3:0] O);
 wire c0, c1;
 assign c0 = S[0] ? CI : DI[0];
 assign c1 = S[1] ? c0 : DI[1];
 assign O = {1'b0,c1,c0^S[1],CI^S[0]};
 specify
'''%n
            for a,b,v in arcs:
                ver+=f' ({a} => {b})=({int(float(v))},{int(float(v))});\n'
            ver+=' specparam PATHPULSE$=50;\n endspecify\nendmodule\n`endcelldefine\n'
            sdf=sdf.replace('"CARRY4"',f'"simple{n}"',1)
    for n in (1,2,3):
        module='CARRY4' if native else 'simple'+str(n)
        extra=".CYINIT(1'b0), .CO(co)," if native else ""
        harness=rf"""
module line{n}(output reg done);
 reg ci; reg [3:0] s,di;
 wire [3:2] upper; wire [21:20] low; wire [3:0] co;
 {module} \step[13].sampled.bb_reg[4]_srl2_i_2 ({extra} .CI(ci), .S({{2'b0,s[1],s[0]}}), .DI({{3'b0,di[0]}}), .O({{upper,low}}));
 integer f,a,b,c,d,i;
 initial begin
 done=0; #155000; i=0;
"""
        if n==2:harness+="""
 f=$fopen("five.txt","r");
 while($fscanf(f,"%d %d %d %d",a,b,c,d)==4) begin
  ci=0; di=0; s=2; #2300;
  if(low!==2'b10) $display("FAIL_INIT %d",i);
  s[1]=0; #a; s[1]=1; #b; ci=1; #c; s[0]=1; #d; ci=0; #2400;
  $display("DATA 2 %0d %b",i,low); i=i+1;
 end
"""
        else:harness+=f"""
 f=$fopen("three.txt","r");
 while($fscanf(f,"%d %d",a,b)==2) begin
  ci=0; di=1; s=3; #2300;
  if(low!==2'b11) $display("FAIL_INIT %d",i);
  s[1]=0; #a; s[1]=1; #b; ci=1; #2400;
  $display("DATA {n} %0d %b",i,low); i=i+1;
 end
"""
        ver+=harness+' $fclose(f); done=1;\n end\nendmodule\n'
    return ver,sdf
def one(out,native,mode,A,B,Z):
    trial=out/(('vendor' if native else 'plain')+'_'+mode); trial.mkdir()
    env=dict(os.environ,HOME=str(trial/'home'),TMPDIR=str(trial/'tmp'),LC_ALL='C.UTF-8',LANG='C.UTF-8')
    for d in ('home','tmp'):(trial/d).mkdir()
    def run(args):
        log=trial/(args[0]+'.log')
        with (trial/'commands.txt').open('a') as c,log.open('x') as l:
            print(datetime.datetime.now().astimezone(),shlex.join(args),file=c)
            r=subprocess.run(args,cwd=trial,env=env,stdout=l,stderr=subprocess.STDOUT,timeout=100)
            print('status',r.returncode,datetime.datetime.now().astimezone(),file=c)
        data=log.read_text()
        assert not r.returncode and not re.search('(?im)^(?:error:|fatal:|fail_init|critical warning:)',data),str(log)
        return data
    src,sdf=design(native); (trial/'tb.v').write_text(src)
    for name in ('three','five'):os.symlink('../'+name+'.txt',trial/(name+'.txt'))
    run(['xvlog','tb.v']+([str(GLBL)] if native else []))
    opts=['-transport_int_delays','-pulse_int_r','0']
    if mode!='history':opts+=['-pulse_r','0']
    if mode=='paired':opts+=['-pulse_e','0']
    (trial/'cell.sdf').write_text(sdf)
    opts+=['-sdfmax','/tb/dut=cell.sdf']
    extra=['work.glbl','-L','simprims_ver','-L','unimacro_ver','-L','secureip'] if native else []
    elab=run(['xelab','work.tb',*extra,*opts,'-s','review','-mt','2'])
    assert elab.count('SDF backannotation was successful')==1
    warnings=[l for l in elab.splitlines() if l.startswith('WARNING:')]
    assert all('43-3431' in l for l in warnings),warnings
    sim=run(['xsim','review','-runall'])
    assert 'Time resolution is 1 ps' in sim and sim.count('REVIEW_END')==1 and '6299465' in sim
    signals={1:[],2:[],3:[]}
    for line in sim.splitlines():
        if line.startswith('DATA '):
            _,lane,i,val=line.split()
            assert int(i)==len(signals[int(lane)])
            signals[int(lane)].append(val)
    result={}
    for n,ys in signals.items():
        xy=B if n==2 else A
        assert len(xy)==len(ys)
        actual=dict(zip(xy,ys,strict=True))
        for name,pts in ([('old',B[:-len(Z)]),('new',B[-len(Z):])] if n==2 else [('old',A)]):
            bad={p for p in pts if actual[p]!=('11' if n==2 else '00')}
            if n==2:pred={(a,b,c,d) for a,b,c,d in pts if a+b<80 and c+d<323 and d<=80}
            else:pred={(a,b) for a,b in pts if a+b<66}
            rec={'count':len(pts),'errors':len(bad),'values':dict(collections.Counter(actual[p] for p in pts)),
                 'formula_disagreement':len(bad^pred),'first_counterexample':next(iter(sorted(bad^pred)),None),
                 'sha256':hashlib.sha256(''.join(actual[p] for p in sorted(pts)).encode()).hexdigest()}
            if n!=2:rec['errors_65_66_67']=[sum(sum(p)==v for p in bad) for v in (65,66,67)]
            if name=='old':rec['actual_suffix']=actual[{1:(63,1),2:(8,37,149,35),3:(8,56)}[n]]
            result[f'{n}_{name}']=rec
    for name in ('xsim.dir','.Xil','home','tmp'):
        if (trial/name).is_dir():shutil.rmtree(trial/name)
    for pattern in ('*.wdb','*.jou','*.pb'):
        for f in trial.glob(pattern):f.unlink()
    (trial/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print(trial.name,[(k,v['errors'],v['formula_disagreement']) for k,v in result.items()],flush=True)
    return result
if __name__=='__main__':
    assert __debug__ and len(sys.argv)==2 and re.fullmatch('[a-zA-Z0-9_]+',sys.argv[1])
    out=D/sys.argv[1]; out.mkdir()
    A,B,Z=vectors()
    for name,rows in [('three',A),('five',B)]:
        (out/(name+'.txt')).write_text(''.join(' '.join(map(str,r))+'\n' for r in rows))
    files=[Path(__file__).resolve(),GLBL,RAW,T/'five_check/paired_323_403/params.txt',T/'actual/cells.sdf',out/'three.txt',out/'five.txt']
    (out/'inputs.sha256').write_text(''.join(sha(p)+'  '+os.path.relpath(p,out)+'\n' for p in files))
    result={}
    for mode in ['paired','ug900','history']:
        for native in [False,True]:
            k=('vendor' if native else 'plain')+'_'+mode
            result[k]=one(out,native,mode,A,B,Z)
            (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
