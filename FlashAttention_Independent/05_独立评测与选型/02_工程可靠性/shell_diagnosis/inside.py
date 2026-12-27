from pathlib import Path
from collections import defaultdict,Counter
import sys,os,re,json
A=Path(__file__).resolve().parent
N=A.parent/'native'
sys.path.insert(0,str(N))
from audit import top_classes
from common_native import digest,read,save,execute,G
import subset
from annotations import graph
tags=['guard307_orig_12','guard6_overlap_12']
assert Path.cwd()==A and __debug__
def graphinfo(tag):
    M=N/'runs'/tag/'models'
    meta=read(M.parent/'export.json')
    for name,s in meta['models'].items():assert digest(M/name)==s
    dcp=A.parent/'physical/runs/r1'/tag/'final.dcp'
    assert digest(dcp)==meta['dcp_sha256']
    g=top_classes('orig')[0](str(M))
    pins=defaultdict(dict)
    for pin,driver in g.pins.items():
        if '/' not in pin:continue
        cell,label=pin.rsplit('/',1);pins[cell][label]=driver
    def deps(roots):
        keep=set()
        stack=list(roots)
        while stack:
            k=stack.pop()
            if k in keep:continue
            keep.add(k)
            stack.extend(v.rsplit("/",1)[0] for v in pins[k].values() if "/" in v)
        return keep
    print(tag)
    keep=set()
    for name in ('busy','done','host_ready','host_rdata[0]'):
        driver=g.pins[name].rsplit('/',1)[0]
        z=deps([driver])
        if name!='host_rdata[0]':keep.update(z)
        print(name,driver,pins[driver],len(z),Counter(g.cells[k] for k in z))
    print('control',len(keep),'bounds',sorted({v for k in keep for v in pins[k].values() if '/' not in v}))
    print('counter prefixes',Counter(re.sub(r'\[\d+\]','',k) for k in keep if g.cells[k].startswith('FD')).most_common(40))
    print('bank',[(k,dict(pins[k])) for k in g.cells if g.cells[k]=='RAMD64E' and k.startswith('banks[0]')][:1])
    return M,g,pins,keep,deps
if __name__=='__main__':
    for t in tags:graphinfo(t)
