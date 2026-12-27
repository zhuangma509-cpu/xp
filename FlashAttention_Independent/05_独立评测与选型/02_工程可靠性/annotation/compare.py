"""Determine the exact differences across the native and three repeat writes."""
from runner import *
from collections import Counter
import gzip
check()
def parse(p):
    b=p.read_bytes()
    if b[:2]==b'\x1f\x8b':b=gzip.decompress(b)
    blocks=b.decode('ascii').split('(CELL \n')
    head=re.sub(r'\(DATE .*?\)\n','',blocks[0])
    cells={}
    for c in blocks[1:-1]:
        name=re.search(r'\(INSTANCE ([^)]*)\)',c).group(1)
        assert name not in cells
        cells[name]=c
    w=[]
    for l in blocks[-1].splitlines():
        if '(INTERCONNECT ' in l:
            w.append(tuple(l.strip().split(maxsplit=3)[1:]))
    return head,cells,w
def cmp(a,b):
    changed=[];different=[]
    for n in a:
        if a[n]!=b[n]:
            changed.append(n)
            aa,bb=(v.splitlines(keepends=True) for v in (a[n],b[n]))
            # All non-SETUPHOLD lines and all line positions retain their order.
            if len(aa)!=len(bb) or sorted(aa)!=sorted(bb) or any('(SETUPHOLD ' not in x or '(SETUPHOLD ' not in y for x,y in zip(aa,bb) if x!=y):different.append(n)
    return dict(cells=len(a),changed=changed,changes_other_than_setuphold_reordering=different)
m,c,w=parse(M/'post_time.sdf')
ex=A/'export1'
out={}
for name in ('full','packed'):
    h,k,v=parse(ex/(name+'.sdf'))
    assert h==m and list(c)==list(k) and w==v
    out[name]=dict(**cmp(c,k),header_except_DATE=True,all_ordered_INTERCONNECT_equal=len(w))
h,k,v=parse(ex/'core.sdf')
cc={n[5:]:b.replace('(INSTANCE core/','(INSTANCE ',1) for n,b in c.items() if n.startswith('core/')}
assert list(cc)==list(k)
inner=[(a[5:],b[5:],d) for a,b,d in w if a.startswith('core/') and b.startswith('core/')]
outgoing=[(a[5:],'/'+b.rsplit('/',1)[1],d) for a,b,d in w if a.startswith('core/') and not b.startswith('core/')]
incoming=[(a,b[5:],d) for a,b,d in w if not a.startswith('core/') and b.startswith('core/')]
sub_inner=[(a,b,d) for a,b,d in v if not b.startswith('/')]
sub_outgoing=[(a,b,d) for a,b,d in v if b.startswith('/')]
assert Counter(inner)==Counter(sub_inner) and Counter(outgoing)==Counter(sub_outgoing)
assert Counter([q[0] for q in v if q[0].startswith('/')])==Counter()
out['core']=dict(**cmp(cc,k),matching_inner_wires=len(inner),same_inner_order=inner==sub_inner,
                 outgoing_as_slash_pin=len(sub_outgoing),outgoing_distinct_tuples=len(set(sub_outgoing)),outgoing_hist=Counter(q[1] for q in sub_outgoing),
                 matches_outgoing_with_external_instance_stripped=True,original_inbound_external=len(incoming),incoming_examples=incoming[:2],outgoing_examples=sub_outgoing[:2])
dump(B/'compare.json',out)
print(json.dumps(out,indent=2))
