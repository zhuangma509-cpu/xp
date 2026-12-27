"""Extract a closed post-route control/address cone and compare its boundary with an existing full simulation.
The external payload is not in any selected path. This is a diagnostic fixture only.
"""
import argparse,re,sys,json,csv,shutil
from pathlib import Path
from collections import defaultdict,Counter
from annotations import graph,PARSER
import subset
from xrun import HERE,LIBS,SRC,stamp,run,trim,EXTRA,TRANSPORT

def extract(model,out):
    g=graph.Graph(str(model))
    pins=defaultdict(dict)
    for pin,driver in g.pins.items():
        if '/' in pin:
            cell,label=pin.rsplit('/',1)
            pins[cell][label]=driver
    keep=set()
    def walk(k):
        if k in keep: return
        keep.add(k)
        for src in pins[k].values():
            if '/' in src: walk(src.rsplit('/',1)[0])
    for port in g.ports_out:
        if not port.startswith('sram_wdata'):
            walk(g.pins[port].rsplit('/',1)[0])
    bounds={v for k in keep for v in pins[k].values() if '/' not in v}
    assert all(v in ("1'b0","1'b1","clk","start","rst_n") or '_base_addr[' in v for v in bounds),bounds
    assert not any('sram_rdata' in v for v in bounds)
    print('cone',len(keep),'external',len(bounds),Counter(g.cells[k] for k in keep))
    subset.instances=keep
    subset.links={(src,dst) for dst,src in g.wires.items() if dst.rsplit('/',1)[0] in keep}
    assert all(src.rsplit('/',1)[0] in keep for src,dst in subset.links)
    srcs=['post_time.sdf','post_time_fast.sdf']
    for f in srcs: subset.subset(model/f,out/f)
    # Preserve declarations, cell text, hierarchy and named ports of every retained instance.
    raw=(model/'post_time.v').read_text()
    modules={k:'module '+k+'\n'+v for k,v in re.findall(r'^module (\S+)\n(.+?)^endmodule',raw,re.M|re.S)}
    included=set()
    net=['`timescale 1ps/1ps']
    def visit(mod,prefix):
        statements=[]
        for stmt in modules[mod].split(';')[:-1]:
            part=re.sub(r'\(\*.*?\*\)','',stmt,flags=re.S).strip()
            if not part.startswith(('module ','input ','output ','wire ','assign ')):
                hit=re.match(r'(\S+)\s+(?:#\(.*?\)\)\s+)?(\S+)\s+\(',part,re.S)
                assert hit,(part[:90],mod)
                kind,name=hit.groups()
                inst=prefix+name.lstrip('\\')
                if kind in modules:
                    if not any(k.startswith(inst+'/') for k in keep): continue
                    visit(kind,inst+'/')
                elif inst in keep:
                    assert g.cells[inst]==kind and inst not in included
                    included.add(inst)
                else: continue
            statements.append(stmt+';')
        net.append(''.join(statements)+'\nendmodule\n')
    visit('flash_attention_top','')
    assert keep==included
    (out/'cone.v').write_text('\n'.join(net))
    header=r'''`timescale 1ps/1ps
module check_course;
  reg clk=0,rst_n=0,start=0;
  wire busy,done,wr;
  wire [7:0] en;
  wire [87:0] addr;
  wire [127:0] wd;
  flash_attention_top dut(.clk(clk),.rst_n(rst_n),.start(start),.busy(busy),.done(done),
       .q_base_addr(11'd0),.k_base_addr(11'd512),.v_base_addr(11'd1024),.out_base_addr(11'd1536),
       .sram_wr_mode(wr),.sram_en(en),.sram_addr(addr),.sram_wdata(wd),.sram_rdata(128'd0));
  initial begin #168000; forever #7000 clk=~clk; end
  initial begin
    #471000; rst_n=1;
    #70000; start=1;
    #14000; start=0;
    #5000000; $display("CONE_END"); $finish;
  end
  integer trace,events;
  initial begin trace=$fopen("samples.txt","w");events=$fopen("events.txt","w");end
  always @(posedge clk) begin
    if ($time>=483000) $fdisplay(trace,"E %0t %b %b %b %b %b %02h %022h %088b",$time,rst_n,start,busy,done,wr,en,addr,addr);
    #12000;
    if ($time>=481000) $fdisplay(trace,"B %0t %b %b %b %b %b %02h %022h %088b",$time,rst_n,start,busy,done,wr,en,addr,addr);
  end
'''
    def ident(n):
        return n if re.fullmatch(r'[\w$]+',n) else '\\'+n+' '
    taps={}
    for cell in sorted(keep):
        kind=g.cells[cell]
        if kind.startswith('FD'):
            which=['Q','D','CE','R' if kind in ('FDRE','FDPE') else 'S']
            if kind not in ('FDRE','FDSE'): raise ValueError(kind)
        elif kind.startswith('LUT'):
            which=['O']
            if re.search(r'/((reads|returned)\[|wr_INST_|en\[7\])',cell):
                which+=sorted(pins[cell])
        else: continue
        for pin in which:
            taps[cell+'/'+pin]='dut.'+'.'.join(ident(n) for n in cell.split('/'))+'.'+pin
    code=[header]
    # Monitor each FF and each LUT output through the first frame.
    for lbl,sig in taps.items():
        code.append(f'always @({sig}) $fdisplay(events,"V %0t {lbl} %b",$time,{sig});')
    code.append('initial begin #545000;')
    for lbl,sig in taps.items():
        code.append(f'$fdisplay(events,"B %0t {lbl} %b",$time,{sig});')
    code.append('end\nendmodule')
    (out/'tb.sv').write_text('\n'.join(code)+'\n')
    (out/'pins.json').write_text(json.dumps({k:dict(kind=g.cells[k],inputs=pins[k]) for k in sorted(keep)},indent=1))
    stamp(out,[Path(__file__),PARSER/'graph.py',PARSER/'subset.py',model/'post_time.v',*(model/f for f in srcs),
               out/'tb.sv',out/'cone.v',out/'pins.json',*(out/f for f in srcs)])
    print('probes',len(taps))

def compare(trial,full):
    a=[l.lower().split()[:9] for l in (full/'samples.txt').read_text().splitlines()]
    b=[l.lower().split()[:9] for l in (trial/'samples.txt').read_text().splitlines()]
    n=0
    for actual,fixture in zip(a,b):
        if actual[1:]!=fixture[1:] or actual[0]!=fixture[0]: break
        n+=1
    return dict(full_snapshots=len(a),fixture_snapshots=len(b),matched=n,
                first_mismatch=None if n==min(len(a),len(b)) else [a[n],b[n]])
def analyze(trial):
    # Ignore unset combinational startup values when identifying new transitions to X.
    state={}
    hits={}
    for ln in (trial/'events.txt').read_text().splitlines():
        tag,t,pin,val=ln.split()
        t=int(t)
        if tag=='B': continue
        if t>=553000 and val=='x' and state.get(pin) in ('0','1'):
            group='reads' if pin.startswith('core/reads') else 'returned' if pin.startswith('core/returned') else 'other'
            hits.setdefault((group,pin.split('/')[-1]),(t,pin))
        state[pin]=val
    return {k+'/'+pin:v for (k,pin),v in sorted(hits.items())}
def simulate(out,mode,full):
    trial=out/mode
    trial.mkdir()
    f=mode.startswith('fast')
    sdf=out/('post_time_fast.sdf' if f else 'post_time.sdf')
    flags=['-sdfmin' if f else '-sdfmax','/check_course/dut='+str(sdf),*TRANSPORT]
    if mode.endswith('extra'): flags+=EXTRA
    run(trial,'net_compile',['xvlog',out/'cone.v',SRC/'glbl.v'])
    run(trial,'compile',['xvlog','--sv',out/'tb.sv'])
    elab=run(trial,'elaborate',['xelab','work.check_course','work.glbl',*LIBS,*flags,'-s','test','-mt','2'])
    assert elab.count('SDF backannotation was successful')==1
    sim=run(trial,'simulate',['xsim','test','-runall'])
    assert 'CONE_END' in sim and 'Fatal:' not in sim
    data={'first_x':analyze(trial)}
    if full: data.update(compare(trial,full))
    (trial/'crosscheck.json').write_text(json.dumps(data,indent=2)+'\n')
    print(trial,data,flush=True)
    trim(trial)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--models',type=Path)
    p.add_argument('--full',type=Path)
    p.add_argument('--run',choices=['slow','fast','slow-extra','fast-extra'])
    args=p.parse_args()
    out=args.out.resolve()
    if args.models:
        out.mkdir(parents=True)
        extract(args.models.resolve(),out)
    if args.run:
        simulate(out,args.run,args.full)
