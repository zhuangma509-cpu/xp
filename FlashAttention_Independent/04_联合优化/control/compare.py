"""Build the numerical/physical decision table from checked observations, without a weighted score."""
from pathlib import Path
import json,csv,re,itertools,sys,hashlib
from audit import T,P,R,N,B,save,txt,mark,sha,hist,sources,physical_names
def table(f):return list(csv.DictReader(f.open()))
def gate():
    out=[]
    for k in ['eco','guard6']:
        dirs=[P/'physical/gate_eco'] if k=='eco' else sorted(d for d in (P/'physical').glob('gate_g6_*') if d.is_dir())
        samples=[]
        for d in dirs:
            if not (d/'summary.json').exists():continue
            model=T/k/'probe'
            assert txt(model/'input.sha256').split()[0]==sha(T/k/'ooc/result.dcp')
            a=json.loads(txt(d/'summary.json'));assert a[0]['mode']=='rtl' and a[0]['status']=='PASS'
            for r in a[1:]:
                name=r['mode'];leaf=d/name;cmd=txt(leaf/'commands.txt')
                if name!='func':
                    corner='fast' if name.startswith('fast') else 'slow'
                    assert ('-sdfmin' if corner=='fast' else '-sdfmax') in cmd
                    assert '-transport_int_delays' in cmd and '-pulse_int_r 0' in cmd
                    assert ('-pulse_r 0' in cmd)==('-' in name)
                    assert ('-pulse_e 0' in cmd)==name.endswith('paired')
                    attrs=json.loads(txt(d/'annotations.json'))[corner]
                    assert attrs['netlist_mismatch']==0 and r['sdf_syntax']==attrs['syntax']
                    assert attrs['sha256']==sha(model/('post_time.sdf' if corner=='slow' else 'post_time_fast.sdf'))
                first=''
                trace=leaf/'bus.txt'
                if trace.exists():
                    for line in txt(trace).splitlines():
                        if re.search('[xz]',line,re.I): first=line;break
                if r['status'] in ('PASS','SAMPLES_PASS_ONLY'):
                    assert not first and r['output_sha256']==a[0]['output_sha256'] and r['completed']==a[0]['completed']
                    assert (leaf/'bus.txt').read_bytes()==(d/'rtl/bus.txt').read_bytes()
                else:assert r['status']=='FAIL'
                out.append(dict(name=k,**r,first_unknown=first,record=str(leaf.relative_to(P))))
    save('gate.csv',out)
    return out
def data():
    idx=table(T/'index.csv')
    stats=[*table(P/'numeric/results/study/metrics.csv'),*[{**r,'mode':'wide_eq'} for r in table(P/'numeric/results/equal/math.csv')]]
    metrics={(r['mode'],r['dataset'],r['group']):r for r in stats}
    h={r['tag']:(r['public_sha'],r['stress_sha']) for r in table(P/'numeric/results/study/rtl.csv')}
    h['wide_eq']=tuple(metrics['wide_eq',d,'all']['sha'] for d in ['public','stress'])
    h['base2']=tuple(sha(N/f'numeric/results/base2.{d}.u16be') for d in ['public','stress'])
    other=table(T/'traffic.csv')
    for r in other:
        assert h[r['mode']]==(r['public_sha'],r['stress_sha']),r['name']
    traffic={r['name']:r for r in other}
    gates=gate()
    def check(k,r):
        if k in hist:return 'archived'
        if k in traffic:
            assert traffic[k]['mode']==r['mode'] and traffic[k]['cycles']==r['cycles']
            return 'full+teacher' if int(traffic[k]['fullcold'])==1233 else 'full'
        if r['test'] in ['numeric_full','physical_full']:return r['test']
        return 'limited'
    allrows=[]
    for r in idx:
        if not r['LUT']:continue
        k=r['name'];ev=check(k,r)
        m=r['mode'];q=metrics[m,'public','all'];t=metrics[m,'stress','all']
        gateinfo=[g['mode']+'='+g['status'] for g in gates if g['name']==k]
        record=dict(name=k,mode=m,validation=ev,sta=r['sta'],cycles=r['cycles'],first=r['first'],
            WNS=r['WNS'],WHS=r['WHS'],WPWS=r['WPWS'],LUT=r['LUT'],FF=r['FF'],DSP=r['DSP'],Slice=r['Slice'],
            SLICEM=r['SLICEM'],LUTRAM=r['LUTRAM'],SRL=r['SRL'],BRAM=0,MAE=q['code_mae'],p99=q['code_p99'],max_code=q['code_maximum'],
            unrounded_MAE=q['real_mae'],stress_MAE=t['code_mae'],stress_max=t['code_maximum'],utilization=r['util_pct'],speedup=r['speedup'],
            with_8port=r['host_speedup'],gates=' '.join(gateinfo) or 'see_archive' if k in hist else ' '.join(gateinfo),
            rtl_sha=r['rtl_sha'],dcp=r['dcp'],source=r['design_dir'],mode_override=r['exp_override'])
        assert r['RAMB36']==r['RAMB18']=='0'
        allrows.append(record)
    compare=['cycles','LUT','FF','DSP','Slice','MAE','max_code','stress_max']
    def eligible(a):return a['sta']=='PASS' and a['validation']!='limited'
    def dominates(a,b):
        return eligible(a) and all(float(a[j])<=float(b[j]) for j in compare) and any(float(a[j])<float(b[j]) for j in compare)
    for r in allrows:
        r['dominated_by']=' '.join(a['name'] for a in allrows if dominates(a,r)) if eligible(r) else ''
        r['frontier']=int(not r['dominated_by']) if eligible(r) else ''
    save('comparison.csv',allrows)
    print('PPA/observed error front, 14ns STA-qualified and functional evidence only:',[r['name'] for r in allrows if r['frontier']==1])
    print('total',len(allrows),'physical rows',len(traffic),'traffic records',len(gates),'gate results')
if __name__=='__main__':data()
