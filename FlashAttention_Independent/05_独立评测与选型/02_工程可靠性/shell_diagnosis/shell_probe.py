from inside import *
def pick(g,pins,keep,deps):
    roots={g.root(node):l for l,node in g.drivers.items()}
    addr={}
    for i in range(88):
        root=g.root(('dut/core/','addr',i))
        if root in roots:addr[i]=roots[root]
    print('addr',len(addr),list(addr.items())[:9])
    bank={}
    for k in g.cells:
        if not k.startswith('banks[') or g.cells[k]!='RAMD64E':continue
        p=pins[k];n=k[:8]
        if p['WADR0']=='floating':continue
        bank.setdefault(n,set()).add(tuple(p['WADR'+str(i)] for i in range(7)))
    print('bank count',[(k,len(v)) for k,v in bank.items()])
    print('bank0',next(iter(bank.values())))
    extra={v for sets in bank.values() for group in sets for v in group}|set(addr.values())
    for k,l in g.drivers.items():
        if l[0]=='' and l[1] in ('wr','en'):extra.add(k);print('top',k,l)
    new=deps({k.rsplit('/',1)[0] for k in extra if '/' in k})
    print('all',len(new|keep),Counter(g.cells[k] for k in new|keep))
    return new|keep,bank,addr
if __name__=='__main__':
    for t in tags:
        M,g,pins,keep,deps=graphinfo(t)
        print('drivers',[(k,v) for k,v in g.drivers.items() if k.startswith('dut/core/reads_reg')][:2])
        pick(g,pins,keep,deps)
