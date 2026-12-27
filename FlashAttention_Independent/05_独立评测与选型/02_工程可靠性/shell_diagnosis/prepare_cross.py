"""Diagnostic control cones. Run from shell_diagnosis using low.sh."""
from inside import *
tags=['guard6_orig_12','guard307_overlap_12']
from shell_probe import pick
import shutil
def emit_net(M,g,keep,target):
    raw=(M/'post_time.v').read_text()
    modules={k:'module '+k+'\n'+v for k,v in re.findall(r'^module (\S+)\n(.+?)^endmodule',raw,re.M|re.S)}
    net=['`timescale 1ps/1ps'];included=set();done=set()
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
                else:continue
            statements.append(stmt+';')
        assert mod not in done,mod
        done.add(mod);net.append(''.join(statements)+'\nendmodule\n')
    visit('fa_sram_top','')
    assert included==keep
    target.write_text('\n'.join(net))
def expr(k):
    *cells,p=k.split('/')
    return 'dut.'+'.'.join(n if re.fullmatch(r'[\w$]+',n) else '\\'+n+' ' for n in cells)+'.'+p
def build(tag):
    M,g,pins,control,deps=graphinfo(tag)
    keep,bank,addr=pick(g,pins,control,deps)
    roots={g.root(node):l for l,node in g.drivers.items()}
    heads={q:g.pins[q] for q in ('busy','done','host_ready')}
    for k,b in [('wr',None),('en',7)]:
        heads[k]=roots[g.root(('',k,b))]
    for k in ('pkt','cursor','fault','pending'):
        if 'overlap' not in tag:break
        for i in {'pkt':range(6),'cursor':range(9),'pending':[None],'fault':[None]}[k]:
            heads[k+str(i or 0)]=k+'_reg'+('' if i is None else '['+str(i)+']')+'/Q'
    keep.update(deps({v.rsplit('/',1)[0] for v in heads.values()}))
    by_pin={k:v for k,v in g.wires.items() if k.rsplit('/',1)[0] in keep}
    subset.instances=keep;subset.links={(s,d) for d,s in by_pin.items()}
    assert all(src.rsplit('/',1)[0] in keep for src in by_pin.values())
    bounds={v for k in keep for v in pins[k].values() if '/' not in v}
    assert not any('host_wdata' in v or 'floating' in v for v in bounds)
    print('including',len(keep),'bounds',sorted(bounds),'heads',heads)
    out=A/tag;out.mkdir()
    emit_net(M,g,keep,out/'cone.v')
    for name in ('post_time.sdf','post_time_fast.sdf'):subset.subset(M/name,out/name)
    outputs=sorted(k for k in g.drivers if '/' in k and k.rsplit('/',1)[0] in keep)
    assert all(z in outputs for z in heads.values())
    fields=sorted(k for k in outputs if not k.startswith('banks['))
    groups=[outputs[i:i+48] for i in range(0,len(outputs),48)]
    sv=['wire ['+str(len(outputs)-1)+':0] taps;']
    for j,l in enumerate(groups):
        start=len(outputs)-1-48*j
        sv.append('assign taps[%d:%d] = {%s};'%(start,start-len(l)+1,', '.join(map(expr,l))))
    ctrl_roots={k:sorted(deps([v.rsplit('/',1)[0]])) for k,v in heads.items() if k in ('busy','done','host_ready','wr','en')}
    audit={k:dict(kind=g.cells[k],inputs=pins[k]) for k in sorted(keep)}
    save(out/'map.json',dict(tag=tag,drivers=outputs,cells=audit,control=sorted(control),cones=ctrl_roots,bank={k:next(iter(v)) for k,v in bank.items()},addr=addr,heads=heads,inputs=sorted(bounds),wires=len(by_pin)))
    f=N/'fixtures'/tag
    for name in ('host.svh','host.mem','bench.sv'):
        assert digest(f/name)==digest(f/'slow_max'/name)==digest(f/'fast_min'/name)
        shutil.copyfile(f/name,out/name)
    endtick=read(f/'host.json')['launch_ticks'][1]+(323 if 'orig' in tag else 306)
    assert endtick in (3541,3524)
    bench=(out/'bench.sv').read_text()
    top=bench[:bench.index('    initial begin\n        sf=')]
    body=bench[bench.index('    initial begin\n        sf='):bench.index('            early=signals;')]
    body=body.replace('for(j=0;j<N;j=j+1)',f'for(j=0;j<={endtick};j=j+1)').replace('of=$fopen("output.mem","w");','of=$fopen("state.txt","w");')
    obs=r'''
            $fdisplay(ef,"B %0t %b %b %b %b %03h %04h %b %b %b",$time,rst_n,start,host_en,host_we,host_addr,host_wdata,busy,done,host_ready);
            $fdisplay(of,"%b",taps);
            early=signals;
            @(posedge clk);
            cap=signals;
            $fdisplay(ef,"E %0t %b %b %b %b %03h %04h %b %b %b",$time,rst_n,start,host_en,host_we,host_addr,host_wdata,busy,done,host_ready);
            $fdisplay(of,"%b",taps);
            if (early[18:16]!==want[18:16] || cap[18:16]!==want[18:16])
                $display("CONTROL_MISMATCH tick=%0d B=%03b E=%03b want=%03b",j,early[18:16],cap[18:16],want[18:16]);
            #2000;
        end
        $display("TRACE_END count=%0d",j); $finish;
    end
endmodule
'''
    (out/'trace.sv').write_text(top+'\n'.join(sv)+'\n'+body+obs)
    (out/'inputs.sha256').write_text(''.join(digest(p)+'  '+os.path.relpath(p,out)+'\n' for p in [N/'libraries.sha256',M.parent/'export.json',M/'post_time.v',M/'post_time.sdf',M/'post_time_fast.sdf',f/'host.json',f/'bench.sv',f/'host.svh',f/'host.mem',f/'rtl/samples.txt',f/'func/samples.txt',f/'slow_max/samples.txt',f/'fast_min/samples.txt',Path(subset.__file__),Path(graph.__file__),N/'audit.py',N/'common_native.py',G,A/'inside.py',A/'shell_probe.py',A/'prepare_cross.py']))
if __name__=='__main__':
    for t in tags:build(t)
