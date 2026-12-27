"""Analytic ownership for the fused fixed-rate architecture, using actual schedules.
Each interval ends at the last consuming edge. Port contention is checked separately by RTL.
"""
import json,sys,csv
from audit import T,P,save
def live(row):
    return max(sum(a<=c<=b for a,b,*_ in row) for c in range(1,351))
def analyze(key):
    meta=json.loads((T/key/'full/pass.json').read_text())
    first=meta['first'];arrivals={z:first+2*i for i,z in enumerate(meta['order'])}
    commits=[]
    for z in range(64):
        commits.append(max(arrivals[z],194 if not z else commits[-1]+1))
    assert commits==meta['writes'] and commits[-1]==meta['last']
    out=[]
    for z in range(64):
        start=arrivals[z];end=commits[z]
        if end!=start:out.append((start,end,'out',z%32,z))
    for c in range(1,351):
        used=[index for start,end,kind,index,z in out if start<=c<=end]
        assert len(set(used))==len(used)
    peak=max(sum(a<=c<b for a,b,*_ in out) for c in range(1,351))
    assert peak==max(s['peak'] for s in meta['shards'])
    # Four QK jobs, each reading all 32 transposed Q and K slots. A response can
    # feed the issue directly on its first write, but never an unrelated slot.
    cells={}
    occ=[]
    for c in range(2,195):
        if c>=3:
            j=c-3
            kind=['q0','k0','k1','q1','v0','v1'][j//32]
            line=j%32 if kind!='v1' else 4*(j%8)+(j%32)//8
            bank='A' if kind[0]=='q' else 'B'
            idx=line+32*int(bank=='B' and kind[1]=='1')
            cells[bank,idx]=(kind,line,c)
            if kind[0]!='v':occ.append((c,{'q0':67,'q1':131,'k0':99,'k1':131}[kind]+line,kind,idx,line))
        if 35<=c<=162:
            job,slot=divmod(c-35,32)
            for t,tag,idx in [('A',f'q{job//2}',slot),('B',f'k{job%2}',slot+32*(job%2))]:
                assert cells[t,idx][:2]==(tag,slot)
                assert (cells[t,idx][2]==c)==(t=='B' and job in (0,1) or t=='A' and job==2)
    assert min(row[0] for row in out)>162
    assert all(cells['B',i][:2]==('v'+str(i//32),i%32) for i in range(64))
    for a,b,kind,i,line in occ:
        assert b>=a
        if kind=='q0':assert b<99+line
        if kind=='k0':assert b<131+line
        if kind=='k1':assert b<163+8*(line%4)+line//4
    assert sorted(meta['order'])==list(range(64))
    penalty=max(2*h-z for h,z in enumerate(meta['order']))
    return dict(name=key,first=first,z35=arrivals[35],max_2h_minus_z=penalty,
           first_stored=min(x[0] for x in out),last_Q_use=162,by_pass=64-len(out),rob_stores=len(out),
           stored_peak=peak,distinct_slots_inc_retire=live(out),fold_collisions=0,done=commits[-1],tail=commits[-1]-max(arrivals.values()))
if __name__=='__main__':
    rows=[]
    for f in sorted(T.glob('*/full/pass.json')):
        k=f.parent.parent.name
        cfg=T/k/'config.json'
        if cfg.exists():
            r=json.loads(cfg.read_text())['recipe']
            if 'shared' in r['mem'] and 'qps' in r['arch']:
                z=analyze(k);rows.append(z);print('PASS',k,z['stored_peak'],z['tail'])
    save('ownership.csv',rows)
