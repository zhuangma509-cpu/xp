"""Check the effect of unrelated address-bit drivers sharing the same vector. Closed diagnostic microcases only."""
from rescope import *
def sibling(tr,h,active=(58,),split=False,cut=False,offset=0,group_top=False,**options):
    v,sdf,keep,ext=build(tr,h,**options)
    pr=read(tr/'pins.json');ver=(tr/'cone.v').read_text()
    head,cell=records((tr/'diag.sdf').read_text())
    decl=[];taps=[];bodies=[]
    if group_top:
        old='unit core (.addr(p));'
        v=v.replace(old,'unit core (.addr({p[87:77],p[76:66],p[65:55],p[54:45],p[44],p[43:34],p[33],p[32:23],p[22],p[21:11],p[10:0]}));')
    for j in active:
        name=f'core/addr[{j}]_INST_0'
        if name in keep or name not in pr or not pr[name]['kind'].startswith('LUT'):raise AssertionError(name)
        keep.add(name)
        m=re.search(r'(LUT\d\s+#\(\s*\.INIT\([\w\']+\)\)\s+\\'+re.escape(name.split('/')[-1])+r'\s+)\(',ver)
        assert m and m[0].startswith(pr[name]['kind']),name
        inputs=[]
        for pin in pr[name]['inputs']:
            n='adj'+str(j)+'_'+pin;site=name+'/'+pin
            decl.append(f'reg {n};initial begin')
            t0=options.get('arm',0);ev=h[site]
            seq=[(t0,state(ev,t0))]+[e for e in ev if t0<e[0]<=cutoff]
            tprev=0
            for t,q in seq:
                if t==0 and q=='x':continue
                if j==58 and pin=='I5' and t==596614:t+=offset
                decl.append(f" #{t-tprev}; {n}=1'b{q};"); tprev=t
            decl.append('end')
            inputs.append(f'.{pin}({n})')
        out=f'addr[{j}]'
        if split and j==58:out='other';decl.append('wire other;')
        if cut and j==58:out='dedicated';decl.append('wire dedicated; assign addr[58]=dedicated;')
        decl.append(m[1]+'('+','.join(inputs+[f'.O({out})'])+');')
        bodies.append(cell[name])
        for sig in ['O',*pr[name]['inputs']]:
            p=ref(name)+sig
            taps.append(f'always @({p}) $fdisplay(events,"V %0t {name}/{sig} %b",$time,{p});')
    v=v.replace('endmodule','\n'.join(taps)+'\nendmodule',1)
    v=v.rsplit('endmodule',1)[0]+'\n'.join(decl)+'\nendmodule\n'
    sdf=sdf.replace('\n(CELL ','\n(CELL '+'\n(CELL '.join(bodies)+'\n(CELL ',1)
    assert sdf.count('(')==sdf.count(')')
    return v,sdf,keep
def batch(folder,tr,h,source,cases):
    out=folder;out.mkdir()
    net=out/'fixture.v';sdfpath=out/'fixture.sdf'
    f=['`timescale 1ps/1ps','module check_course; flash_attention_top dut(); initial begin #606001; $display("CONE_END"); $finish;end endmodule',
       'module flash_attention_top;']
    modules=[];blocks=[];wires=[]
    info={}
    for choice,props in cases:
        v,sdf,kept=sibling(tr,h,**props)
        head,rec=records(sdf.rsplit(')',1)[0])
        for inst,b in rec.items():
            if not inst:
                wires+=['      (INTERCONNECT '+choice+'/'+l.split('INTERCONNECT ')[1].replace(' core/',' '+choice+'/core/').replace(' sram_addr',' '+choice+'/sram_addr') for l in b.splitlines() if 'INTERCONNECT ' in l]
            else:blocks.append(b.replace('(INSTANCE ','(INSTANCE '+choice+'/'))
        instname='rep_'+choice
        f.append(f'{instname} {choice}();')
        pre=v.split('module check_course; flash_attention_top dut();',1)[1].split('endmodule',1)[0]
        # The monitors now live in the variant wrapper. The shared enclosing DUT has no cross-variant connection.
        pre=pre.replace('dut.','').replace('events.txt',choice+'.txt').replace('RESULT ','RESULT '+choice+' ').replace('INSIDE ','INSIDE '+choice+' ')
        pre=pre.replace('#2000; $display("CONE_END"); $finish;','')
        top=v.split('module flash_attention_top;')[1].split('endmodule')[0]
        unit=v.split('module unit(')[1].split('endmodule')[0]
        mod='module '+instname+';\n'+top.replace('unit core','unit_'+choice+' core')+'\n'+pre+'\nendmodule\nmodule unit_'+choice+'('+unit+'\nendmodule\n'
        modules.append(mod)
        info[choice]=(kept,props)
    text='\n'.join(f+['endmodule']+modules)
    net.write_text(text)
    if wires:
        blocks.append(' \n    (CELLTYPE "flash_attention_top")\n    (INSTANCE )\n    (DELAY\n      (ABSOLUTE\n'+'\n'.join(wires)+'\n)\n)\n)\n')
    small='\n(CELL '.join([head,*blocks])+'\n)\n'
    assert small.count('(')==small.count(')')
    sdfpath.write_text(small)
    write(out/'design.json',dict(cases))
    log('shared bus variants',list(dict(cases)),len(blocks),len(wires))
    stamp(out,[Path(__file__),A/'rescope.py',A/'lib_address.py',A/'origins.py',source,tr/'cone.v',tr/'diag.sdf',tr/'pins.json',net,sdfpath,SRC/'glbl.v'])
    elaborate(out,net,None,sdfpath,'max')
    sim=simulate(out);endcase(out)
    results={}
    with (out/'summary.csv').open('x') as dest:
        w=csv.writer(dest,lineterminator='\n')
        w.writerow('name n_instances DI S CO O sram x_in_diff other_toggle_diff addr58_at_ps O_transitions'.split())
        for choice,(kept,props) in info.items():
            # Uncensored events and control data for every variant remain separate.
            r=out/choice;r.mkdir();(out/(choice+'.txt')).rename(r/'events.txt')
            line=next(l for l in sim.splitlines() if l.startswith('RESULT '+choice+' ')).replace('RESULT '+choice+' ','RESULT ')
            item=compare(r,h,kept,line)
            z=history(r/'events.txt',604000)
            edge=[e[0] for e in z['core/addr[58]_INST_0/O'] if 594000<e[0]<=604000]
            results[choice]=dict(item,ncell=len(kept),t58=edge)
            log(choice,'O',item['O'],'sram',item['sram'],'t58',edge,item['O_seq'],'input_differences',len(item['entering_diffs']))
            w.writerow([choice,len(kept),*[item[p] for p in ['DI','S','CO','O','sram']],len(item['entering_diffs']),len(item['different_toggles']),edge,item['O_seq']])
    write(out/'results.json',results)
    return results
def primary():
    others=(55,66,67,58,57,34)
    direct=dict(upstream=False,load='none',arm=594000)
    return [('full58',{}),('full58slice',dict(group_top=True)),('full58separate',dict(split=True)),('full58wire',dict(cut=True)),
            ('full58shift',dict(offset=11)),('full58late',dict(offset=75)),('full58short',dict(arm=594000)),
            ('all6',dict(active=others)),('all5',dict(active=tuple(z for z in others if z!=58))),
            ('pair',direct),('pair_separate',dict(direct,split=True)),('pair_wire',dict(direct,cut=True)),
            ('pair_shift',dict(direct,offset=11)),('pair_late',dict(direct,offset=75))]
def invoke(parent,folder,tests):
    tr=parent/'12000/trace';source=parent/'12000/diag_max/FRAME/events.txt';h=history(source,cutoff)
    return batch(folder,tr,h,source,tests)
if __name__=='__main__': invoke(A/sys.argv[1],A/sys.argv[2],primary())
