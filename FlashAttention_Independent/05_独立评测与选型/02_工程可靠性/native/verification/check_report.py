"""Read a completed report and prove each table row still points at the raw evidence."""
from pathlib import Path
from collections import Counter
import csv,json,re,sys,shlex
from collect import HERE,N,R,F,P,PRIMARY,CROSS,read,cmds,rows,digest

def csv_rows(p):
    with p.open(newline='',encoding='utf8') as f:return list(csv.DictReader(f))
def main(path):
    assert path.parent==HERE and path.exists()
    docs=[path/'index.md']
    if (HERE/'README.md').exists():docs.append(HERE/'README.md')
    n=0
    for doc in docs:
        for ref in re.findall(r'\[[^\]]+\]\(([^)]+)\)',doc.read_text()):
            assert (doc.parent/ref).is_file(),(doc,ref)
            n+=1
    p,a,s,c=(csv_rows(path/(k+'.csv')) for k in ('points','attempts','annotations','commands'))
    f=read(path/'first_errors.json');z=read(path/'summary.json')
    assert [x['point'] for x in p]==P and sorted(f)==sorted(P)
    assert len(a)==z['attempt_rows'] and len(s)==2*len(p)==z['sdf_files']
    assert len(set(x['designated_DCP'] for x in p))==len(p)==z['DCPs']
    for line in (path/'tables.sha256').read_text().splitlines():
        h,name=line.split('  ',1)
        assert h==digest(path/name),name
    core={(x['point'],x['mode']):x for x in a if x['status']!='ENVIRONMENT_OOM'}
    assert len(core)==len(p)*6==len(a)-z['environment_failures']
    commands={(x['point'],x['mode']):x for x in c}
    want=set()
    for x in c:
        q=N/x['path']
        assert q.is_file() and q.name=='commands.txt'
        assert x['commands']=='\n'.join(shlex.join(k) for k in cmds(q.parent)) and x['commands']
    for x in p:
        tag=x['point'];meta=read(N/x['source'])
        assert meta['dcp_sha256']==x['designated_DCP'] and meta['job']['point']==tag
        want.add((tag,'export'))
        for m in ['rtl','func',*PRIMARY,*CROSS]:
            r=core[tag,m];d=N/r['location']
            assert x[m]==r['status']
            if r['status']=='SKIPPED_AFTER_FAILURE':
                assert m in CROSS and tag!=P[0] and 'FAIL' in [x[k] for k in PRIMARY]
                assert not d.exists()
                continue
            v=read(d/'result.json')
            assert v['status']==r['status'] and r['status'] in ('PASS','FAIL','SAMPLES_PASS_ONLY')
            assert r['designated_DCP']==x['designated_DCP']
            assert commands[tag,m]['path']==r['location']+'/commands.txt'
            want.add((tag,m))
            if m in PRIMARY+CROSS:
                detail=f[tag][m]
                assert detail['location']==r['location'] and v['sdf_sha256']==detail['sdf_sha256']==x[m.split('_')[0]+'_sdf']
                if detail['first'] is not None:
                    t=detail['first']//2*2
                    q=rows(d/'samples.txt')[t:t+2];g=rows(F/tag/'rtl/samples.txt')[t:t+2]
                    assert q==detail['actual']==[r['B'].split(),r['E'].split()]
                    assert g==detail['expected']==[r['expected_B'].split(),r['expected_E'].split()]
        models=[r for r in s if r['point']==tag]
        assert len(models)==2 and {r['side'] for r in models}=={'slow','fast'}
        for r in models:
            assert r['DCP']==x['designated_DCP'] and r['netlist']==x['time_net'] and x[r['side']+'_sdf']==r['sdf_sha256']
            assert r['source'].startswith('runs/'+tag+'/models/') and r['sdf_sha256']==digest(N/r['source'])
    for r in a:
        if r['status']=='ENVIRONMENT_OOM':
            k=(r['point'],r['mode']+'_OOM')
            assert commands[k]['path']==r['location']+'/commands.txt' and not (N/r['location']/'simulate.log').exists()
            want.add(k)
    assert set(commands)==want and len(want)==len(c)
    print(json.dumps({'verified_points':len(p),'attempt_rows':len(a),'statuses':dict(Counter(r['status'] for r in a)),
        'command_sets':len(c),'sdf_files':len(s),'valid_links':n,'indexes':[d.name for d in docs]},ensure_ascii=False))
if __name__=='__main__':main((HERE/sys.argv[1]).resolve())
