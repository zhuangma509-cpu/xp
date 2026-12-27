from inside import *
for t in tags:
    d=A/t;info=read(d/'map.json')
    c=info['cells'];gv=info['drivers']; ix={p:i for i,p in enumerate(gv)};heads=info['heads']
    F=[k for k in gv if k.endswith('_reg/Q') or k.endswith(']/Q')]
    def fld(name):return [f'{name}[{b}]/Q' for b in range(16) if f'{name}[{b}]/Q' in ix]
    gr={'ctl':[heads[k] for k in ('busy','done','host_ready','en','wr')],**{k:fld(k)[::-1] for k in ['dut/core/reads_reg','dut/core/returned_reg','dut/head_reg','pkt_reg','cursor_reg']},'valid':[f'dut/valid_reg[{i}]/Q' for i in reversed(range(64))],'ov':[v for k,v in heads.items() if k in ('pending0','fault0')]}
    print('---',t,len(gv),gr['ctl'])
    for sub in ('uni','slow_max','fast_min'):
        if not (d/sub/'summary.json').exists(): continue
        a=(d/sub/'state.txt').read_text().splitlines()
        def val(ti,group):return ''.join(a[2*ti+1][ix[k]] for k in group)
        print(sub,len(a),len(a[0]))
        for i in (1541,1542,1667,3218,3219,3220,3282,3346,3411,3430,3460,3510,len(a)//2-2,len(a)//2-1):
            print(i,*[val(i,gr[k]) for k in gr])
        d0=next(((i//2,[g for g in F if a[i][ix[g]]=='x'][:10]) for i in range(3218*2,len(a),2) if any(a[i][ix[g]]=='x' for g in F)),None)
        print('Xreg',d0)
