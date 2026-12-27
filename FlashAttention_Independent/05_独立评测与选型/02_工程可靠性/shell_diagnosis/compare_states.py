from inside import *
def get(t,case):
    home=A/t
    info=read(home/'map.json')
    gv=info['drivers'];ix={q:i for i,q in enumerate(gv)}
    c=info['cells']; heads=info['heads']
    def field(k,n):return [f'{k}[{i}]/Q' for i in reversed(range(n)) if f'{k}[{i}]/Q' in ix]
    def cc(k):return [z for z in gv if z.rsplit('/',1)[0] in info['cones'][k]]
    grp={'read':field('dut/core/reads_reg',8),'rtn':field('dut/core/returned_reg',8),'head':field('dut/head_reg',6),'valid':field('dut/valid_reg',64),'pkt':field('pkt_reg',6),'cursor':field('cursor_reg',9),'pf':[heads[k] for k in ('pending0','fault0') if k in heads],'host':[heads[k] for k in ('busy','done','host_ready')],'bus':[heads[k] for k in ('en','wr')],'index':[signal for i in reversed(range(8)) for signal in reversed(info['bank'][f'banks[{i}]'])],'addr':list(info['addr'].values()),'comb':[v for v in cc('busy') if '/Q' not in v],'reg':[v for v in cc('busy') if '/Q' in v],'enreg':[v for v in cc('en') if '/Q' in v]}
    def st(name):return (home/name/'state.txt').read_text().splitlines()
    a=st(case);b=st('base')
    assert len(a)==len(b) and all(len(q)==len(gv) for q in a+b)
    def val(q,g):return ''.join(q[ix[p]] for p in g)
    def err(i,g):return [p for p in g if a[i][ix[p]]!=b[i][ix[p]]]
    def fmt(i,g):
        return [i//2,'BE'[i%2],val(a[i],g[:20]),val(b[i],g[:20]),err(i,g)[:5]]
    print('---',case,t)
    for start,end in [(3218,len(a)//2)]:
        for name,g in grp.items():
            if not g:continue
            q=next((i for i in range(start*2,end*2) if err(i,g)),None)
            print(name,fmt(q,g) if q else None,'final',val(a[-1],g[:10]),val(b[-1],g[:10]))
        for name,g in list(grp.items())[:2]:
            if not g:continue
            for p in g:
                i=next((i for i in range(start*2,end*2) if err(i,[p])),None)
                if not i:continue
                k=p.rsplit('/',1)[0]
                print(k,i//2,[(f,z,a[i-2][ix[z]],b[i-2][ix[z]]) for f,z in c[k]['inputs'].items() if z in ix])
        for y in ('base',case):
            q=st(y)
            print(y,'en/wr',Counter(val(z,grp['bus']) for z in q[start*2+1::2]),'pending',Counter(val(z,grp['pf']) for z in q[start*2+1::2]))
if __name__=='__main__':
    for t in tags:
        for k in sys.argv[1:]:get(t,k)
