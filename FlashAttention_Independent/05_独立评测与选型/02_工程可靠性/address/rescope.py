"""Reproduce the pulse-removed, 12 ns slow/MAX address residual in closed reduced SDF. All variants are diagnostic."""
from origins import *
k='core/addr[11]_INST_0'
up={k+f'_i_{i}' for i in range(1,9)}
outpins={f'sram_addr[{i}]_INST_0' for i in range(11,15)}
co='core/addr[15]_INST_0'
cutoff=606000
def short(n):return '\\'+n.split('/')[-1]+' '
def ref(n):return ('dut.core.' if n.startswith('core/') else 'dut.')+short(n)+'.'
def records(s):
    chunks=s.split('\n(CELL ')
    return chunks[0],{c.split('(INSTANCE ')[1].split(')')[0].replace('\\',''):c for c in chunks[1:]}
def build(tr,h,**kw):
    have=kw.get('upstream',True)
    load=kw.get('load','all');links=kw.get('links','both')
    internal=kw.get('internal',True)
    arm=kw.get('arm',0)
    keep={k}|(up if have else set())|(outpins if load in ['all','addr'] else set())|({co} if load in ['all','carry'] else set())
    pr=read(tr/'pins.json'); v=(tr/'cone.v').read_text()
    header,cells=records((tr/'diag.sdf').read_text())
    subset=[header]+[b for name,b in cells.items() if name in keep]
    wires=[]
    for l in cells[''].splitlines(keepends=True):
        if 'INTERCONNECT' in l:
            src,dst=l.replace('\\','').split()[1:3]
            a,b=[q.rsplit('/',1)[0] for q in [src,dst]]
            if a not in keep or b not in keep:continue
            assert (a==k or b==k)
            if b==k and links not in ['both','in']:continue
            if a==k and links not in ['both','out']:continue
            # Selected path perturbation, applied to each polarity and field.
            if kw.get('shift_link')==dst:
                l=re.sub(r'(\d+\.\d+)',lambda m:'%.1f'%(float(m[1])+kw['shift']),l)
        wires.append(l)
    if 'INTERCONNECT' in ''.join(wires):subset.append(''.join(wires))
    else:subset[-1]+='\n)\n'
    sdf='\n(CELL '.join(subset)
    if 'shift_path' in kw:
        a,b=kw['shift_path'];changes=0
        def edit(m):
            nonlocal changes
            changes+=1
            return re.sub(r'(\d+\.\d+)',lambda q:'%.1f'%(float(q[1])+kw['shift']),m[0])
        body=re.sub(r'\(IOPATH '+re.escape(a)+' '+re.escape(b)+r' .*',edit,cells[k])
        sdf=sdf.replace(cells[k],body)
        assert changes==1
    assert sdf.count('(')==sdf.count(')') and 'PATHPULSE' not in sdf
    assert sdf.count('(INSTANCE ')==len(keep)+int('INTERCONNECT' in sdf)
    top=['module flash_attention_top; wire [87:0] p; wire [87:0] sram_addr; unit core (.addr(p));']
    core=['module unit(output [87:0] addr);']
    bench=['`timescale 1ps/1ps','module check_course; flash_attention_top dut();',
           'integer events; initial begin events=$fopen("events.txt","w"); #604000; $display("RESULT %0t %b %b %b %b %b",$time,'+
           ','.join(ref(k)+n for n in ('DI','S','CO','O'))+',dut.sram_addr[14:11]); #2000; $display("CONE_END"); $finish; end']
    ext={}
    def excite(buf,label):
        n='src'+str(len(ext));ext[label]=n
        ev=h[label]; assert ev,label
        seq=[(arm,state(ev,arm))]+[(t,q) for t,q in ev if t>arm and t<=cutoff]
        now=0; buf.append('reg '+n+'; initial begin')
        for t,q in seq:
            if t==now and q=='x':continue
            buf.append(f" #{t-now}; {n}=1'b{q};"); now=t
        buf.append('end')
        return n
    def lut(name,buf,out):
        # Keep the exact INIT and input index. Exterior signals are replayed at each tapped input pin.
        m=re.search(r'(LUT\d\s+#\(\s*\.INIT\([\w\']+\)\)\s+\\'+re.escape(name.split('/')[-1])+r'\s+)\(',v)
        assert m and m[0].startswith(pr[name]['kind']),name
        ports=[]
        for pin,source in pr[name]['inputs'].items():
            if source.startswith(k+'/'):
                sig='p['+str(11+int(source[-2]))+']'
            else:sig=excite(buf,name+'/'+pin)
            ports.append(f'.{pin}({sig})')
        buf.append(m[1]+'('+','.join(ports+[f'.O({out})'])+');')
    for i in range(1,9):
        if have:
            core.append(f'wire w{i};')
            lut(k+f'_i_{i}',core,f'w{i}')
        else:
            source=excite(core,k+('/DI[' if i<5 else '/S[')+str((8-i)%4)+']')
            core.append(f'wire w{i}={source};')
    for i in range(11,15):
        name=f'sram_addr[{i}]_INST_0'
        if name in keep:lut(name,top,f'sram_addr[{i}]')
    core.append('wire c;wire [2:0] low;')
    out_expr='addr[14:11]'
    if kw.get('o')=='packed':
        core.append('wire [3:0] os;assign addr[14:11]=os;');out_expr='os'
    co_expr='{c,low}'
    if kw.get('co')=='packed':
        core.append('wire [3:0] cs; assign c=cs[3];');co_expr='cs'
    core.append('CARRY4 '+short(k)+f"(.CI(1'b0),.CO({co_expr}),.CYINIT(1'b0),.DI({{w1,w2,w3,w4}}),.O({out_expr}),.S({{w5,w6,w7,w8}}));")
    if co in keep:
        vv=['{'+','.join(excite(core,co+'/'+pin+f'[{i}]') for i in range(3,-1,-1))+'}' for pin in ['DI','S']]
        core.append("wire c2;wire [2:0] low2;CARRY4 "+short(co)+f"(.CI(c),.CO({{c2,low2}}),.CYINIT(1'b0),.DI({vv[0]}),.O(addr[18:15]),.S({vv[1]}));")
    for name in sorted(keep):
        pins=list(pr[name]['inputs'])+([f'{q}[{i}]' for q in ['O','CO'] for i in range(4)] if name in [k,co] else ['O'])
        for pin in pins:
            p=ref(name)+pin
            bench.append(f'always @({p}) $fdisplay(events,"V %0t {name}/{pin} %b",$time,{p});')
    if internal:
        w=[ref(k)+pin for pin in ['DI','S','DI_in','S_in','CO_fb','CO','O']]
        bench.append(f'always @({",".join(w)}) $display("INSIDE %0t %b %b %b %b %b %b %b",$time,{",".join(w)});')
    v='\n'.join(bench+['endmodule']+top+['endmodule']+core+['endmodule',''])
    return v,sdf,keep,ext
def compare(out,h,kept,sim):
    z=history(out/'events.txt',604000)
    res=next(l.split()[2:] for l in sim.splitlines() if l.startswith('RESULT '))
    assert len(res)==5
    a=lambda hh,n:[e for e in hh[n] if 594000<e[0]<=604000]
    sel=[n for n in h if n.rsplit('/',1)[0] in kept]
    errs={n:[a(h,n),a(z,n)] for n in sel if a(h,n)!=a(z,n)}
    sel_f=[n for n in sel if n.startswith(k+'/') and n.split('/')[-1].startswith(('S[','DI['))]
    assert len(sel_f)==8
    inp=[n for n in sel_f if n in errs or state(z[n],594000)!=state(h[n],594000)]
    observed=sorted(set(t for n in z if n.startswith(k+'/O[') for t,q in a(z,n)))
    seq=[[t,vector(z,k+'/O',t,4,']')] for t in observed]
    return dict(DI=res[0],S=res[1],CO=res[2],O=res[3],sram=res[4],O_seq=seq,compared_pins=len(sel),
                entering_diffs=inp,different_toggles=errs)
def one(folder,tr,h,name,props,source):
    out=folder/name;out.mkdir()
    v,sdf,keep,ext=build(tr,h,**props)
    net=out/'fixture.v';f=out/'fixture.sdf'
    net.write_text(v);f.write_text(sdf)
    log(name,props,len(keep),sdf.count('INTERCONNECT'))
    write(out/'design.json',dict(config=props,instances=sorted(keep),boundary=ext))
    stamp(out,[Path(__file__),A/'lib_address.py',A/'origins.py',source,tr/'cone.v',tr/'diag.sdf',tr/'pins.json',net,f,SRC/'glbl.v'])
    elaborate(out,net,None,f,'max');sim=simulate(out)
    endcase(out)
    data=compare(out,h,keep,sim)
    data.update(name=name,ncell=len(keep),links=sdf.count('INTERCONNECT'))
    write(out/'result.json',data)
    log('residual',name,data['O'],data['sram'],data['O_seq'],'pins_differ',len(data['different_toggles']),'DI/S',len(data['entering_diffs']))
    return data
def common():
    return [('replay14',{}),('window14',dict(arm=594000)),('carry_load',dict(load='carry')),('address_load',dict(load='addr')),
            ('no_load',dict(load='none')),('no_feed_links',dict(links='out')),('no_load_links',dict(links='in')),
            ('no_links',dict(links='none')),('no_feed_lut',dict(upstream=False)),
            ('direct_history',dict(upstream=False,load='none')),('direct_window',dict(arm=594000,upstream=False,load='none')),
            ('window_no_load',dict(arm=594000,load='none')),('O_group',dict(o='packed')),('CO_group',dict(co='packed')),
            ('passive_ports_only',dict(internal=False))]
def changes():
    return [(f'link_{kind}{i}',dict(shift_link=k+'/'+kind+f'[{i}]',shift=37)) for kind in ['S','DI'] for i in range(4)]+[
            ('last_S',dict(shift_path=['S[0]','O[3]'],shift=17)),('last_DI',dict(shift_path=['DI[0]','O[3]'],shift=17)),
            ('first_S',dict(shift_path=['S[0]','O[0]'],shift=17)),('first_DI',dict(shift_path=['DI[0]','O[1]'],shift=17))]
def runlist(top,folder,runs):
    tr=top/'12000/trace';source=top/'12000/diag_max/FRAME/events.txt';h=history(source,cutoff)
    folder.mkdir()
    collected=[]
    for name,props in runs:
        result=one(folder,tr,h,name,props,source)
        collected.append({p:v for p,v in result.items() if p!='different_toggles'})
        write(folder/'summary.json',collected)
if __name__=='__main__':runlist(A/sys.argv[1],A/sys.argv[2],(common() if sys.argv[3]=='sets' else changes()))
