"""Restore CARRY4s driving other slices of the same 11.5 ns address intermediate. Replay visible pins."""
from rescope import *
def trial(parent,base,mode):
    d=parent/'11500'; side,field=mode.split('_');tr=d/'trace'
    v=(tr/'cone.v').read_text();f=tr/src_sdf(side)
    head,cell=records(f.read_text())
    p=read(tr/'pins.json')
    h=history(d/mode/'BASE/events.txt',495750)
    origins=read(parent/'analysis'/f'11500_{mode}_BASE.json')['roots']
    drivers={}
    for n,info in p.items():
        if not n.startswith('core/') or info['kind']!='CARRY4':continue
        stmt=re.search('CARRY4 '+re.escape(short(n))+r'\s*\((.*?)\);',v,re.S)[1]
        o=stmt.split('.O(')[1].split(')')[0]
        if not re.search(r'\b(?:addr1|addr16_out|addr110_out|addr112_out|addr114_out)\[',o):continue
        drivers[n]=dict(graph=info['inputs'],o=o,co=stmt.split('.CO(')[1].split(')')[0])
    assert len(drivers)==15
    drivers=dict(sorted(drivers.items(),key=lambda x: 0 if '[3:1]' in x[1]['o'] else 1 if '[7:4]' in x[1]['o'] else 2))
    variants=['shared','cut_ci','private','whole','omit_roots','omit_all','explicit_zero']
    code=['`timescale 1ps/1ps','module check_course; flash_attention_top dut();initial begin #110001; $display("CONE_END");$finish;end endmodule',
          'module flash_attention_top;']
    code.extend(f't_{q} {q}();' for q in variants);code.append('endmodule')
    blocks=[head];links=[]
    for variant in variants:
        code.append(f'module t_{variant};')
        for expr in ['addr1','addr16_out','addr110_out','addr112_out','addr114_out']:
            code.append(re.search(r'wire \[\d+:\d+\]'+expr+';',v)[0])
        for i,(n,z) in enumerate(drivers.items()):
            b=cell[n]
            if variant=='omit_all' or (variant in {'omit_roots','explicit_zero'} and n in origins):
                b=b.replace('(PATHPULSE (50.0))','(PATHPULSE (0.0))' if variant=='explicit_zero' else '')
            b=b.replace('(INSTANCE core/',f'(INSTANCE {variant}/')
            blocks.append(b)
            name=f'net{i}';si=short(n)
            code.append(f'wire [3:0] {name}_oc,{name}_carry; reg {name}_ci;reg [3:0] {name}_d,{name}_s;')
            source=z['graph']['CI']
            direct=(source!="1'b0" and variant!='cut_ci')
            if direct:
                nb=source.split('/CO')[0];j=list(drivers).index(nb)
                ci=f'net{j}_carry[3]'
                link=next(l for l in cell[''].splitlines() if 'INTERCONNECT' in l and l.split()[2].replace('\\','')==n+'/CI')
                links.append(link.replace(' core/',f' {variant}/'))
            else:ci="1'b0" if source=="1'b0" else name+'_ci'
            def pin(w):
                src=z['graph'][w]
                if src.startswith("1'b"):return src
                return name+'_'+w.replace('DI','d').replace('S','s').replace('CI','ci')
            def vec(q):return '{'+','.join(pin(q+'['+str(j)+']') for j in range(3,-1,-1))+'}'
            o=z['o']
            if 'UNCONNECTED' in o:o=re.sub(r'\\\S+ ',name+'_oc',o)
            if variant=='private':
                code.append('wire [10:0] '+name+'_private;')
                o=re.sub(r'\baddr\w*\[',name+'_private[',o)
            if variant=='whole':o=name+'_oc'
            co_port=name+'_carry'
            if '{' in z['co']:
                code.append(f'wire {name}_last;wire [2:0] {name}_low;assign {name}_carry={{{name}_last,{name}_low}};')
                co_port='{'+name+'_last,'+name+'_low}'
            code.append(f"CARRY4 {si}(.CI({ci}),.CYINIT(1'b0),.S({vec('S')}),.DI({vec('DI')}),.CO({co_port}),.O({o}));")
            code.append('initial begin')
            edges=sorted((t,w,x) for w in z['graph'] if not (w=='CI' and direct) for t,x in h[n+'/'+w] if t and not z['graph'][w].startswith("1'b"))
            last=0
            for t,w,x in edges:
                code.append(f"#{t-last};{pin(w)}=1'b{x};");last=t
            code.append('end')
            code.append(f'always @({si}.O,{si}.CI,{si}.DI,{si}.S) $display("CHAIN {variant} {n} %0t %b %b %b %b",$time,{si}.CI,{si}.DI,{si}.S,{si}.O);')
            code.append(f'initial begin #110000; $display("SUM {variant} {n} %b %b %b %b",{si}.CI,{si}.DI,{si}.S,{si}.O);end')
        code.append('endmodule')
    # co has a separate direct wire for the upper bit. Use that name at each downstream CI, keeping the original zero link.
    text='\n'.join(code)+'\n'
    for i,z in enumerate(drivers.values()):
        if '{' in z['co']:text=text.replace(f'.CI(net{i}_carry[3])',f'.CI(net{i}_last)')
    blocks.append('\n    (CELLTYPE "flash_attention_top")\n    (INSTANCE )\n    (DELAY\n      (ABSOLUTE\n'+'\n'.join(links)+'\n)\n)\n)\n')
    small='\n(CELL '.join(blocks)+'\n)\n'
    assert small.count('(')==small.count(')') and len(links)==60
    out=base/mode;out.mkdir()
    net=out/'fixture.v';sdf=out/'fixture.sdf'
    net.write_text(text);sdf.write_text(small)
    stamp(out,[Path(__file__),A/'lib_address.py',A/'origins.py',A/'rescope.py',net,sdf,d/mode/'BASE/events.txt',tr/'pins.json',tr/'cone.v',f,SRC/'glbl.v'])
    log('chains',mode,len(drivers),len(links))
    elaborate(out,net,None,sdf,field);sim=simulate(out);endcase(out)
    result={}
    for variant in variants:
        rows={l.split()[2]:l.split()[3:] for l in sim.splitlines() if l.startswith('SUM '+variant+' ')}
        assert len(rows)==len(drivers)
        sites={}
        for name,(ci,di,s,o) in rows.items():
            ci0=state(h[name+'/CI'],495750)
            di0,s0,o0=[vector(h,name+'/'+q,495750,4,']') for q in ['DI','S','O']]
            val=int(ci);ideal=''
            for j in range(4):
                sel=int(s[-1-j]);ideal=str(sel^val)+ideal
                if not sel:val=int(di[-1-j])
            sites[name]=dict(captured=[ci0,di0,s0,o0],replayed=[ci,di,s,o],equal_inputs=[ci,di,s]==[ci0,di0,s0],equal_out=o==o0,
                             ideal=ideal,correct=ideal==o,source=name in origins)
        result[variant]=sites
        log(variant,'equal_inputs',sum(t['equal_inputs'] for t in sites.values()),'equal_source',sum(t['source'] and t['equal_out'] for t in sites.values()),'equal_out',sum(t['equal_out'] for t in sites.values()),'incorrect',[(n,t['replayed'][-1]) for n,t in sites.items() if not t['correct']])
    write(out/'results.json',result)
if __name__=='__main__':
    parent=A/sys.argv[1];base=A/sys.argv[2];base.mkdir()
    for mode in sys.argv[3:]:trial(parent,base,mode)
