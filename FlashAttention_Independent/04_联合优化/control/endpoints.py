"""Inspect the first 50 post-reopen setup paths without reclassifying any timing failures."""
import re,csv,collections
from audit import hist,P,T,txt,sha,save
def analyze(row):
    k=row['name']
    f=hist.get(k,T/k/'ooc')/'reopen/route_paths_max.rpt'
    body=txt(f)
    chunks=re.split(r'(?m)^Slack \(\w+\)\s*:\s*',body)[1:]
    assert len(chunks)==50,(k,len(chunks))
    m=[]
    for i,c in enumerate(chunks):
        slack=float(c.split('ns',1)[0])
        get=lambda x:re.search(r'(?m)^\s*'+x+r':\s*(\S+)',c)[1]
        src=get('Source');dst=get('Destination')
        inc=re.search(r'(?m)net \(fo=(\d+), routed\).*\bincoming\[\d+\]',c)
        wd=re.fullmatch(r'sram_wdata\[(\d+)\]',dst)
        if wd:kind='upper' if int(wd[1])>=64 else 'lower'
        elif dst.startswith('sram_addr'):kind='address'
        elif 'denom' in dst or 'dprod' in dst:kind='denominator'
        elif '.unit/' in dst:kind='divider'
        elif dst.startswith(('sram_','busy','done')):kind='control'
        else:kind='other'
        d=re.search(r'Data Path Delay:\s*([\d.]+)ns\s+\(logic ([\d.]+)ns.*?route\s+([\d.]+)ns \(([\d.]+)%',c)
        assert d and abs(float(d[1])-float(d[2])-float(d[3]))<0.003
        m.append(dict(name=k,rank=i+1,slack=slack,src=src,dst=dst,kind=kind,
                      incoming_fanout=int(inc[1]) if inc else 0,carry4=c.split('data arrival time')[0].count('CARRY4 (Prop_'),
                      delay=float(d[1]),logic=float(d[2]),route=float(d[3]),net_pct=float(d[4])))
    assert m[0]['slack']==min(r['slack'] for r in m)==float(row['WNS'])
    h=dict(name=k,cycles=row['cycles'],sta=row['sta'],WNS=row['WNS'],max_src=m[0]['src'],max_dst=m[0]['dst'],
           net_pct=m[0]['net_pct'],carry4=m[0]['carry4'],incoming=sum(bool(x['incoming_fanout']) for x in m),
           incoming_fanout_max=max(x['incoming_fanout'] for x in m))
    for kind in ['upper','lower','address','denominator','divider','control','other']:
        hits=[x for x in m if x['kind']==kind]
        h[kind]=len(hits)
        h[kind+'_min']=min((x['slack'] for x in hits),default='')
    h.update(sha256=sha(f),report=str(f.relative_to(P.parent.parent)))
    return m,h
if __name__=='__main__':
    allpaths=[];counts=[]
    for r in csv.DictReader((T/'index.csv').open()):
        if r['sta'] not in ['PASS','FAIL']:continue
        paths,summary=analyze(r);allpaths+=paths;counts.append(summary)
    save('paths.csv',allpaths)
    save('endpoints.csv',counts)
    print('checked',len(allpaths),'reopened setup paths,',len(counts),'designs')
    for r in counts:
        if r['name'] in ['rapid','exact320','test320','eq6','guard6','vdi2','vd2','v2','B8','guard4','eco','exact321']:
            print(r['name'],*(f"{k}={r[k]}" for k in ['upper','upper_min','lower','address','incoming','divider','carry4']))
