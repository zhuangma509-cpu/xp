"""Run post hoc via python -B direct.py. Reads only existing timing results."""
from common_native import *
from queue_native import P,primary,cross
def probe(tag,mode):
    d=N/'runs'/tag;b=N/'fixtures'/tag/mode
    side,field=mode.split('_')
    r=read(b/'result.json')
    m=read(d/'export.json')
    a=read(d/'audit/annotations.json')[side]
    assert r['dcp_sha256']==m['dcp_sha256']==digest(R1/tag/'final.dcp')
    assert r['sdf_sha256']==a['sha256'] and r['annotations']==1
    log=(b/'simulate.log').read_text()
    period=part(tag)[2]
    out=dict(tag=tag,mode=mode,DCP=r['dcp_sha256'],boundary_status=r['status'])
    for port in ('busy','done'):
        meta=a['direct_outputs'][port]; t=meta['c_to_q_in_0p1ps']
        measured=[]
        for seq,when,delta in re.findall(f'^{port.upper()}_RISE (\\d+) (\\d+) (\\d+)$',log,re.M):
            delta=int(delta)
            measured.append(dict(index=int(seq),time_ps=int(when),relative_ps=delta,
                aligned=(int(when)-delta-168000-period//2)%period==0))
        match=None
        if meta['clock']=='clk' and t and measured:
            ref=t[0 if field=='min' else 2]
            match=all(q['aligned'] and q['relative_ps']*10==ref for q in measured)
        out[port]=dict(source=meta,observed=measured,match=match)
    return out
def report():
    result=[]
    for tag in P:
        for mode in primary+cross:
            if not (N/'fixtures'/tag/mode/'result.json').exists():continue
            try:result.append(probe(tag,mode))
            except Exception as e:result.append(dict(tag=tag,mode=mode,unverified=repr(e)))
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':report()
