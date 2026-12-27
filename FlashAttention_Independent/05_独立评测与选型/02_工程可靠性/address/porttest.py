"""Control-cone experiments with unchanged SDF and different grouping of visible output nets."""
from rescope import *
def net_variant(v,name):
    if name=='port':
        # Two output ports. The receiver still uses the original p_1_in bus.
        a=v.index('module online\n');b=v.index('endmodule',a)
        body=v[a:b]
        assert body.count('    addr,\n')==1 and body.count('  output [87:0]addr;')==1 and body.count('.O(addr[14:11])')==1
        body=body.replace('    addr,\n','    addr,\n    only_14_11,\n').replace('  output [87:0]addr;','  output [87:0]addr;\n  output [3:0] only_14_11;').replace('.O(addr[14:11])','.O(only_14_11)')
        v=v[:a]+body+v[b:]
        v=v.replace('  online core\n','  wire [3:0] unused_addr14;\n  online core\n')
        v=v.replace(',p_1_in,core_n_222,',',p_1_in[10:4],unused_addr14,core_n_222,')
        target=v.index('       (.addr({',v.index('  online core\n'))
        v=v[:target]+'       (.only_14_11(p_1_in[3:0]),\n        '+v[target+8:]
        assert v.count('only_14_11')==4 and v.count('unused_addr14')==2
    if name=='single':
        assert v.count('.O(addr[14:11])')==1
        v=v.replace('  wire [87:0]addr;','  wire [87:0]addr;\n  wire [3:0] only_14_11;\n  assign addr[14:11]=only_14_11;').replace('.O(addr[14:11])','.O(only_14_11)')
        assert v.count('only_14_11')==3
    if name=='all':
        matches=re.findall(r'  CARRY4 [^\n]+\n[^;]*?\.O\(([^()]+)\)',v)
        assert len(matches)==30
        for i,expr in enumerate(matches):
            assert v.count('.O('+expr+')')==1,expr
            pos=v.index('.O('+expr+')')
            x=v.rindex('  CARRY4 ',0,pos)
            v=v.replace('.O('+expr+')',f'.O(cw{i})')
            # Preserve the generated attributes immediately before the original CARRY4.
            x=v.rindex(';',0,x)+1
            v=v[:x]+f'\n  wire [3:0] cw{i};\n  assign {expr}=cw{i};'+v[x:]
    return v
def do(top,p,mode,name):
    d=top/str(p);tr=d/'trace';diag=p==12000
    side,field=mode.split('_')
    sdf=tr/('diag.sdf' if diag else src_sdf(side))
    ref=d/mode/('FRAME' if diag else 'BASE')
    rtl=(T/'gate307' if diag else fixture)/'rtl/samples.txt'
    out=top/'porttest'/f'{p}_{mode}_{name}';out.mkdir(parents=True)
    net=out/'cone_copy.v';bench=tr/'scope.sv'
    net.write_text(net_variant((tr/'cone.v').read_text(),name))
    stamp(out,[Path(__file__),A/'lib_address.py',A/'origins.py',A/'rescope.py',sdf,tr/'cone.v',net,bench,ref/'samples.txt',ref/'events.txt',rtl,SRC/'glbl.v'])
    log('start',out.name)
    elaborate(out,net,bench,sdf,field)
    sim=simulate(out,args=('--testplusarg','FRAME'))
    endcase(out)
    obs=rows(out/'samples.txt');exp=rows(rtl);assert len(obs)==628
    diff=[[a[:9],b[:9]] for a,b in zip(obs,exp) if a[:8]!=b[:8] or a[7]!='00' and a[8]!=b[8]]
    B,E=next((a,b) for a,b in zip(obs,obs[1:]) if a[7]=='ff')
    r=dict(boundaries=len(obs),errors=len(diff),first=diff[:1],B=B,E=E)
    if diag:
        h=history(out/'events.txt',606000);old=history(ref/'events.txt',606000)
        times=sorted({t for n in h if n.startswith(k+'/O[') for t,v in h[n] if t>=594000})
        r.update(different_inputs=[n for n in h if n.startswith(k+'/') and n.split('/')[-1].startswith(('DI','S','CI','CYINIT')) and h[n]!=old[n]],
                 O=[[t,vector(h,k+'/O',t,4,']')] for t in times],observed_604000=next(a[:9] for a in obs if a[1]=='604000'))
    write(out/'result.json',r)
    log(out.name,'first_read_unknown',[i for i,b in enumerate(B[-1][::-1]) if b=='x'],'diff',len(diff),diff[:1],r.get('O'))
if __name__=='__main__':
    for arg in sys.argv[2:]:
        p,m,v=arg.split(':')
        do(A/sys.argv[1],int(p),m,v)
