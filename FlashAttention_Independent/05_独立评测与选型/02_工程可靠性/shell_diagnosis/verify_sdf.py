from inside import *
import hashlib
def parse(s):
    body=s.split(b'\n(CELL ')
    blocks={}
    for b in body[1:]:
        inst=b.split(b'(INSTANCE ',1)[1].split(b')',1)[0].decode().replace('\\','')
        assert inst not in blocks
        blocks[inst]=b
    return body[0],blocks
for tag in tags+['guard6_orig_12','guard307_overlap_12']:
    home=A/tag
    m=read(home/'map.json')
    cells=m['cells']
    model=N/'runs'/tag/'models'
    info=read(model.parent/'export.json')
    assert info['dcp_sha256']==digest(A.parent/'physical/runs/r1'/tag/'final.dcp')
    assert info['models']['post_time.v']==digest(model/'post_time.v')
    for name in ['post_time.sdf','post_time_fast.sdf']:
        assert digest(model/name)==info['models'][name]
        header,old=parse((model/name).read_bytes())
        check,sub=parse((home/name).read_bytes())
        assert header==check and set(sub)==set(cells)|{''}
        assert all(old[k]==sub[k] for k in cells)
        def sep(block):
            other=[];wires={}
            for v in block.splitlines(keepends=True):
                if b'(INTERCONNECT' not in v:
                    other.append(v);continue
                a,b=[w.decode().replace('\\','') for w in v.split()[1:3]]
                if b.rsplit('/',1)[0] in cells:
                    assert a.rsplit('/',1)[0] in cells
                    assert b not in wires
                    wires[b]=(a,v)
            return other,wires
        one,edges=sep(old['']);two,reduced=sep(sub[''])
        assert one==two and edges==reduced and len(edges)==m['wires']
        assert {k+'/'+p:v for k,cell in cells.items() for p,v in cell['inputs'].items() if '/' in v}=={q:src for q,(src,line) in edges.items()}
        print(tag,name,'intact cells',len(cells),'links',len(edges),'top nonwire lines',len(one),'sha256',digest(home/name))
