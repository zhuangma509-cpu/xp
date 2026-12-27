"""Restore matching internal addr bus loads and port grouping, and test which extra drivers matter."""
import sibling as original
from sibling import *
basic=original.sibling
all_lut=tuple(i for i in range(88) if i not in [0,22,33,44] and not 11<=i<=21)
def augmented(tr,h,active=(58,),port='exact',third=False,consume=True,watch=True,**opts):
    v,sdf,keep=basic(tr,h,active,**opts)
    pr=read(tr/'pins.json');ver=(tr/'cone.v').read_text().split('module flash_attention_top')[-1]
    head,cell=records((tr/'diag.sdf').read_text())
    header,cells=records(sdf.rsplit(')',1)[0]);assert '' in cells
    current=[h for h in cells[''].splitlines() if 'INTERCONNECT ' in h]
    old='unit core (.addr(p));'
    if port=='exact':
        expr=re.search(r'online core\s+\(\.addr\((\{[^\)]*\})\)',ver)[1]
        names=set(x.split('[')[0] for x in expr[1:-1].split(','))
        declarations=[]
        for x in sorted(names):
            declarations.append(re.search(r'wire (?:\[\d+:\d+\])?'+x+';',ver)[0])
        declarations+=['unit core (.addr('+expr+'));','assign p='+expr+';']
        v=v.replace(old,'\n'.join(declarations)).replace('p[11]','p_1_in[0]').replace('p[12]','p_1_in[1]').replace('p[13]','p_1_in[2]').replace('p[14]','p_1_in[3]')
    if watch:v=v.replace('endmodule','always @(core.addr) if ($time>=594000) $display("BUS %0t %b",$time,core.addr);\nendmodule',1)
    stm=[];extra=[]
    def drive(body,site):
        n='e'+str(len(stm))+'_'+str(len(extra))
        ev=h[site];assert ev
        arm=opts.get('arm',0);tprev=0;body.append(f'reg {n}; initial begin')
        for t,q in [(arm,state(ev,arm))]+[(t,q) for t,q in ev if t>arm and t<=cutoff]:
            if t==0 and q=='x':continue
            body.append(f"#{t-tprev};{n}=1'b{q};");tprev=t
        body.append('end')
        return n
    if consume:
        name='sram_addr[58]_INST_0'
        assert name not in keep and 58 in active
        m=re.search(r'(LUT\d\s+#\(\s*\.INIT\([\w\']+\)\)\s+\\'+re.escape(name)+r'\s+)\(',ver)
        args=[]
        for pin in pr[name]['inputs']:
            expr=('p_8_in[3]' if port=='exact' else 'p[58]') if pin=='I0' else drive(stm,name+'/'+pin)
            args.append(f'.{pin}({expr})')
        stm.append(m[1]+'('+','.join(args)+',.O(sram_addr[58]));')
        v=v.replace('module flash_attention_top;','module flash_attention_top;\n')
        v=v.replace('integer events;','\n'.join(stm)+'\ninteger events;',1)
        cells[name]=cell[name]
        current.extend(l for l in cell[''].splitlines() if 'INTERCONNECT ' in l and l.split()[2].replace('\\','')==name+'/I0')
    if third:
        name='core/addr[19]_INST_0'
        ports=pr[name]['inputs']
        def sig(pin):return "1'b0" if ports[pin]=="1'b0" else drive(extra,name+'/'+pin)
        di='{'+','.join(sig(f'DI[{j}]') for j in range(3,-1,-1))+'}'
        s='{'+','.join(sig(f'S[{j}]') for j in range(3,-1,-1))+'}'
        extra.append(f"wire [3:0] un;wire un_o; CARRY4 {short(name)}(.CI(c2),.CO(un),.CYINIT(1'b0),.DI({di}),.S({s}),.O({{un_o,addr[21:19]}}));")
        cells[name]=cell[name]
        current.extend(l for l in cell[''].splitlines() if 'INTERCONNECT ' in l and l.split()[2].replace('\\','')==name+'/CI')
        v=v.rsplit('endmodule',1)[0]+'\n'.join(extra)+'\nendmodule\n'
    cells.pop('')
    cells['']='\n    (CELLTYPE "flash_attention_top")\n    (INSTANCE )\n    (DELAY\n      (ABSOLUTE\n'+'\n'.join(current)+'\n)\n)\n)\n'
    sdf='\n(CELL '.join([header,*cells.values()])+'\n)\n'
    assert sdf.count('(')==sdf.count(')')
    return v,sdf,keep
original.sibling=augmented
def newcases():
    six=(55,66,67,58,57,34)
    return [('exact58',{}),('exact58third',dict(third=True)),('exact58noload',dict(consume=False)),('flat58',dict(port='flat')),
            ('six',dict(active=six,third=True)),('sixflat',dict(active=six,third=True,port='flat')),
            ('all_luts',dict(active=all_lut,third=True)),('all_nothird',dict(active=all_lut)),
            ('all_flat',dict(active=all_lut,third=True,port='flat')),('all_private',dict(active=all_lut,third=True,o='packed'))]
if __name__=='__main__':invoke(A/sys.argv[1],A/sys.argv[2],newcases())
