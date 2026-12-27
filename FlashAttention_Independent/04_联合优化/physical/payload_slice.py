"""Post-route, closed output queue or single-divider tests with ideal upstream streams."""
from collections import defaultdict,Counter
from pathlib import Path
import sys,re,shutil,json,argparse
from annotations import graph,PARSER
import subset
from xrun import stamp,run,trim,HERE,SRC,BASE,LIBS,TRANSPORT,EXTRA
from payload_trace import G6,GATE
MODEL=G6/'probe'
REF=HERE/'payload/reference'
def paths(kind,out):
    g=graph.Graph(str(MODEL))
    pins=defaultdict(dict)
    for pin,driver in g.pins.items():
        if '/' in pin:
            cell,label=pin.rsplit('/',1)
            pins[cell][label]=driver
    cut={}
    keep=set()
    def rewrites(k):
        if kind=='qa':
            f=re.fullmatch(r'core/packdata_reg\[(\d+)\]',k)
            if f: return {'D':f'check_course.norm_in[{int(f[1])%64}]'}
        else:
            f=re.fullmatch(r'core/d2_reg\[(\d+)\]',k)
            if f: return {'D':f'check_course.div_in[{f[1]}]', 'CE':"1'b1"}
            f=re.fullmatch(r'core/math\[(\d)\]\.history/c_reg\[(\d+)\]',k)
            if f: return {'D':f'check_course.val_in[{f[2]}]'}
        return {}
    def walk(k):
        if k in keep:return
        keep.add(k)
        displaced=rewrites(k)
        for p,src in pins[k].items():
            if p in displaced: cut[k+'/'+p]=displaced[p]
            elif '/' in src: walk(src.rsplit('/',1)[0])
    if kind=='qa':
        for port in g.ports_out: walk(g.pins[port].rsplit('/',1)[0])
    else:
        prefix=f'core/math[{kind[-1]}].unit/'
        for k in list(g.cells):
            if k.startswith(prefix): walk(k)
    print(kind,len(keep),'cut',len(cut),'sets',Counter(g.cells[k] for k in keep),flush=True)
    print('cuts',list(cut.items())[:4],flush=True)
    assert len(keep)<2200,(len(keep),len(cut))
    assert cut
    subset.instances=keep
    subset.links={(src,dst) for dst,src in g.wires.items() if dst.rsplit('/',1)[0] in keep and dst not in cut}
    assert all(s.rsplit('/',1)[0] in keep for s,d in subset.links)
    subset.subset(MODEL/'post_time.sdf',out/'post_time.sdf')
    raw=(MODEL/'post_time.v').read_text()
    modules={k:'module '+k+'\n'+v for k,v in re.findall(r'^module (\S+)\n(.+?)^endmodule',raw,re.M|re.S)}
    included=set();replaced=set()
    net=['`timescale 1ps/1ps']
    def visit(mod,prefix):
        statements=[]
        for stmt in modules[mod].split(';')[:-1]:
            part=re.sub(r'\(\*.*?\*\)','',stmt,flags=re.S).strip()
            if not part.startswith(('module ','input ','output ','wire ','assign ')):
                hit=re.match(r'(\S+)\s+(?:#\(.*?\)\)\s+)?(\S+)\s+\(',part,re.S)
                assert hit,(part[:90],mod)
                ref,name=hit.groups()
                inst=prefix+name.lstrip('\\')
                if ref in modules:
                    if not any(k.startswith(inst+'/') for k in keep):continue
                    visit(ref,inst+'/')
                elif inst in keep:
                    assert g.cells[inst]==ref and inst not in included
                    included.add(inst)
                    for pin,repl in rewrites(inst).items():
                        stmt,n=re.subn(r'\.'+pin+r'\([^()]*\)','.'+pin+'('+repl+')',stmt)
                        assert n==1
                        replaced.add(inst+'/'+pin)
                else: continue
            statements.append(stmt+';')
        net.append(''.join(statements)+'\nendmodule\n')
    visit('flash_attention_top','')
    assert keep==included and replaced==set(cut)
    (out/'slice.v').write_text('\n'.join(net))
    (out/'cuts.json').write_text(json.dumps(cut,indent=2)+'\n')
    (out/'pins.json').write_text(json.dumps({k:{'kind':g.cells[k],'inputs':pins[k]} for k in sorted(keep)},indent=1))
def prepare(kind,out):
    out.mkdir(parents=True)
    paths(kind,out)
    lines=[l.split() for l in (REF/'inside.txt').read_text().splitlines()]
    src=(GATE/'bench.sv').read_text().replace('seqno<n','seqno<1')
    files=[Path(__file__),PARSER/'graph.py',PARSER/'subset.py',MODEL/'post_time.v',MODEL/'post_time.sdf',
           GATE/'bench.sv',REF/'inside.txt',out/'slice.v',out/'post_time.sdf',out/'cuts.json']
    if kind=='qa':
        for name in ['sample.svh','plan.txt','input.mem']:
            shutil.copyfile(GATE/name,out/name)
            files.append(out/name)
        body=r'''
    reg [63:0] norm_in=0;
    integer fw;
    initial fw=$fopen("qa.txt","w");
    always @(posedge clk) if ($time>=553000 && $time<=5061000)
       $fdisplay(fw,"%0t %b %02h %032h %b %02h %032h %b %032h",$time,
        dut.core.wr,dut.core.commit_idx,dut.wd,dut.core.save,dut.core.load_idx,dut.saved,wr,wd);
    initial begin
'''
        t=0
        for row in lines:
            if row[1]=='1':
                at=int(row[0])-12000
                body+=f"#{at-t}; norm_in=64'h{row[2]};\n"
                t=at
        body+='end\n'
        src=src.replace('endmodule',body+'endmodule')
    else:
        j=int(kind[-1])
        unit=f'dut.core.\\math[{j}].unit '
        src=r'''`timescale 1ps/1ps
module check_course;
   reg clk=0;
   initial begin #168000;forever #7000 clk=~clk;end
   reg [20:0] div_in=1;
   reg [24:0] val_in=0;
   flash_attention_top dut(.clk(clk),.rst_n(1'b1),.start(1'b0),.sram_rdata(128'b0),
        .q_base_addr(11'd0),.k_base_addr(11'd512),.v_base_addr(11'd1024),.out_base_addr(11'd1536));
   integer f,g;
   initial begin f=$fopen("unit.txt","w");g=$fopen("edges.txt","w");end
   initial begin #5080000;$display("END_UNIT");$finish;end
'''
        ends=[1,4,7,10,13,15]
        p=[unit+'.u[34:10]',unit+'.d',unit+'.y']+[unit+f'.\\step[{i}].sampled.rr ' for i in ends]
        src+='always @(posedge clk) if($time>=553000) $fdisplay(f,"%0t'+' %h'*len(p)+'",$time,'+','.join(p)+');\n'
        for pin in p[2:]:
            src+='always @('+pin+') if($time>=3500000 && $time<4200000) $fdisplay(g,"%0t '+pin.split('.')[-1].strip()+' %h",$time,'+pin+');\n'
        src+='initial begin\n'
        t=0
        for row in lines:
            if row[3]=='1':
                at=int(row[0])-26000
                value=(int(row[5],16)>>(j*25))&((1<<25)-1)
                src+=f"#{at-t}; val_in=25'h{value:07x};div_in=21'h{row[4]};\n"
                t=at
        src+='end\nendmodule\n'
    (out/'test.sv').write_text(src)
    stamp(out,[*files,out/'test.sv',SRC/'glbl.v',BASE/'tb/simple_sram_8port.v'])
def sim(kind,out):
    run(out,'net_compile',['xvlog',out/'slice.v',SRC/'glbl.v'])
    run(out,'compile',['xvlog','--sv',BASE/'tb/simple_sram_8port.v',out/'test.sv'])
    elab=run(out,'elaborate',['/usr/bin/time','-v','-o','elab.usage','xelab','work.check_course','work.glbl',
            *LIBS,'-sdfmax','/check_course/dut='+str(out/'post_time.sdf'),*TRANSPORT,*EXTRA,'-pulse_e','0','-s','test','-mt','2'])
    assert elab.count('SDF backannotation was successful')==1
    sim=run(out,'simulate',['/usr/bin/time','-v','-o','run.usage','xsim','test','-runall'])
    assert ('FINISHED completed=1' if kind=='qa' else 'END_UNIT') in sim and 'Fatal:' not in sim
    print('timing warnings',sim.count('Timing violation'),flush=True)
    trim(out)
    check(kind,out)
def check(kind,out):
    rows=[l.split() for l in (REF/'inside.txt').read_text().splitlines()]
    if kind=='qa':
        got=[l.lower() for l in (out/'bus.txt').read_text().splitlines()]
        expected=[l.lower() for l in (REF/'bus.txt').read_text().splitlines()]
        assert len(got)==len(expected)==256
        diff=[(i,a,b) for i,(a,b) in enumerate(zip(got,expected)) if a!=b]
        print('QA bus',len(got),'different',len(diff),diff[:3])
        tested=[]
        for i,(l,ref) in enumerate(zip((out/'qa.txt').read_text().lower().splitlines(),rows)):
            a=l.split()
            if ref[6]=='1':tested.append(a[1:4]==ref[6:9])
        print('QA producer',len(tested),'different',tested.count(False))
    else:
        j=int(kind[-1])
        got=[l.lower().split() for l in (out/'unit.txt').read_text().splitlines()]
        assert len(got)>=323
        ins=[];outs=[]
        for i,(row,v) in enumerate(zip(rows,got)):
            assert row[0]==v[0]
            if row[3]=='1':
                want=(int(row[5],16)>>(25*j))&((1<<25)-1)
                ins.append((i+1,v[1:3],f'{want:07x}',row[4],int(v[1],16)==want and int(v[2],16)==int(row[4],16)))
            if row[1]=='1':
                want=(int(row[2],16)>>(16*j))&65535
                outs.append((i+1,v[3],f'{want:04x}',v[3]==f'{want:04x}'))
        assert len(ins)==len(outs)==128
        print('divider',j,'input differences',[x for x in ins if not x[-1]][:4])
        print('divider',j,'output differences',[x for x in outs if not x[-1]][:14])
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('kind',choices=['qa','unit1','unit2','unit3'])
    p.add_argument('out',type=Path)
    p.add_argument('--prepare',action='store_true')
    p.add_argument('--sim',action='store_true')
    p.add_argument('--check',action='store_true')
    a=p.parse_args();o=a.out.resolve()
    if a.prepare:prepare(a.kind,o)
    if a.sim:sim(a.kind,o)
    if a.check:check(a.kind,o)
