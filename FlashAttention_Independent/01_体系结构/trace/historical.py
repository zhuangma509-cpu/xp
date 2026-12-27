"""Recompute timeline partitions, factorial effects, failures and finite statistics.
Read only the named historical sources. Nothing is regenerated under work/nz.
"""
import csv,gzip,itertools,math
from collections import defaultdict
from pathlib import Path
from audit import rows, dump, intervals, np, ref
from probe import ROOT, BASE, COMMON, HERE, digest

V=ROOT/'work/nz/fa_verify'
A=V/'ablation'
S=ROOT/'work/nz/fa_signoff'
seen=set()
def source(p):
    seen.add(p)
    return p
def table(p): return rows(source(p))

def lineage(out):
    files=[
        '大作业-FA模块.pdf','大作业材料整合/FlashAttention大作业指南.pdf','技术深化/效率复盘/README.md',
        'work/nz/fa_full/legacy/structure.csv','work/nz/fa_full/backend/README.md',
        'work/nz/fa_full/backend/rtl/multi.sv','work/nz/fa_vivado/README.md',
        'work/nz/fa_signoff/最终决策摘要.md','work/nz/fa_signoff/技术验收报告.md',
        'work/nz/fa_signoff/research/sram/README.md','work/nz/fa_verify/README.md',
        'work/nz/fa_verify/ablation/README.md','work/nz/fa_verify/ablation/norm/l4_i4.sv',
        'work/nz/fa_verify/ablation/measure.sv','work/nz/fa_verify/audit/bounds/order.csv',
        'work/nz/fa_verify/physical/sync350/reopen/route_util_hier.rpt']
    seen.update(ROOT/p for p in files)
    seen.update(V/'docs'/f'{k}.md' for k in ['gains','timing','storage'])
    seen.update(ROOT/'大作业材料整合/code'/k for k in ['rtl/simple_sram_8port.v','rtl/flash_attention_top.v',
              'tb/tb_flash_attention.v','build/q.mem','build/k.mem','build/v.mem'])
    seen.update(COMMON.parent/'00_总控'/k for k in ['专题提示词/01_体系结构.md','原始要求与验收.md',
                '工程基准与实验标准.md','当前进度.md','验收证据/教师原件.sha256','验收证据/协议正反例.log'])
    seen.update(COMMON/k for k in ['golden/reference.py','datasets/README.md','tools/verify.py',
                                   'tools/replay.sh','tools/course_watch.sv','tools/course.sh'])
    seen.update(BASE/p for p in ['synth.f','DESIGN.md','SHA256SUMS','integer.py','design.xdc',
                                 'data/vectors.csv','data/qkv.u16be.gz',*(BASE/'synth.f').read_text().splitlines()])
    seen.update(HERE.parent/'softmax/rtl2'/p for p in ['synth.f','manifest.sha256',*(BASE/'synth.f').read_text().splitlines()])
    # The top-level 01 files are live deliverables, not fixed inputs.
    (out/'sources.sha256').write_text(''.join(f'{digest(p)}  {p.relative_to(ROOT)}\n' for p in sorted(seen)))
    return len(seen)

def events(out,data):
    timeline=defaultdict(lambda:defaultdict(set)); counts={}
    for r in table(V/'audit/expanded_counts/timeline.csv'):
        n,m,t=int(r['cycles']),r['mode'],int(r['t'])
        assert t==counts.get((n,m),0)+1
        counts[n,m]=t
        for ev in filter(None,r['events'].split(',')): timeline[n,m][ev].add(t)
    assert len(counts)==12 and all(k[0]==v for k,v in counts.items())
    for r in table(V/'audit/expanded_counts/events.csv'):
        ts=timeline[int(r['cycles']),r['mode']][r['event']]
        assert len(ts)==int(r['count']) and intervals(ts)==r['runs']
    actual=defaultdict(set)
    for d in data:
        t=d['cycle']
        if d['en']: actual['qkvo'[d['a0']//512]].add(t)
        if d['fire']: actual['PV' if d['fire_tag']>=16 else 'QK'].add(t)
        if d['pop']: actual['PV_return' if d['pop_tag']>=16 else 'QK_return'].add(t)
        for k,e in zip(('sv','take','u_valid','wr'),'STUW'):
            if d[k]: actual[e].add(t)
    for e,ts in timeline[350,'base2'].items(): assert actual[e]==ts,e
    summary=table(V/'teacher_full/results/summary.csv')
    result=[]
    for cost in table(V/'audit/expanded_counts/cost.csv'):
        n,m=int(cost['cycles']),cost['mode']
        e=timeline[n,m]
        bus=set.union(*(e[x] for x in 'qkvo')); issue=e['QK'] | e['PV']
        gap=set(range(min(issue),max(issue)+1))-issue
        drain=gap&e['D']; returned=gap&(e['QK_return']|e['PV_return'])
        assert drain.isdisjoint(returned)
        res=dict(prefix=min(issue)-1,issue=len(issue),gap=len(gap),drains_in_gap=len(drain),
                 return_in_gap=len(returned),other_gap=len(gap-drain-returned),tail=n-max(issue),mac=len(issue)*64,
                 bus=len(bus),both=len(bus&issue),bus_only=len(bus-issue),issue_only=len(issue-bus),neither=n-len(bus|issue))
        for key,v in res.items(): assert v==int(cost[key]),(n,m,key,v)
        for a in summary:
            if int(a['cycles'])!=n or a['mode']!=m: continue
            for k in 'qkvo': assert len(e[k])==int(a[k])
            assert int(a['count'])==1200 and int(a['unique'])==1198 and int(a['failures'])==0
            result.append(dict(variant=a['variant'],mode=m,cycles=n,first_tx=min(issue),last_tx=max(issue),
                first_write=min(e['o']),last_write=max(e['o']),ascending=a['ascending'],**res,
                util_pct=round(100*len(issue)/n,4),bytes=len(bus)*16,ideal_total=n+256))
    assert len(result)==15
    dump(out/'partition.csv',result)
    for p in table(V/'audit/storage/peaks.csv'):
        if p['cycles']=='350' and p['exp']=='1':
            key=p['block'].lower().replace('total','qkvp')
            target=next(a for a in rows(out/'peaks.csv') if a['design']=='sync350' and a['memory']==key)
            assert p['live_words']==target['words'] and p['peak_ticks']==target['ticks']

def factorial(out):
    plans=table(A/'results/sample.csv')
    combined=[]; effects=[]; fifo=[]
    for mode in ('base2','lut'):
        def fetch(batch,config):
            r=next(a for a in plans if (a['batch'],a['mode'],a['config'])==(batch,mode,config))
            lines=source(A/batch/mode/config/'frames.log').read_text().splitlines()
            n=int(r['frames'])
            assert lines[n+1]==f'END {n}'
            rec=list(csv.DictReader(lines[:n+1]))
            assert len(rec)==n and all(f['mac']=='16384' and f['cycles']==r['cycles'] for f in rec)
            for field,val in rec[0].items():
                if field!='id': assert val==r[field],(config,field)
            return int(r['cycles']),r
        for keys in ('FPG','QV'):
            spent={}
            for index in range(1<<len(keys)):
                state=''.join(k for j,k in enumerate(keys) if index&(1<<j))
                if keys=='FPG':
                    conf=f"f{int('F' in state)}p{int('P' in state)}g{0 if 'G' in state else 14}"
                    cycles,r=fetch('main',conf)
                    assert r['slots']=='32'
                else:
                    conf=state.lower() or 'orig0'
                    cycles,r=fetch('str_full' if state else 'snapshots',conf)
                    assert r['slots']=='16'
                spent[state]=cycles
                gain=spent['']-cycles
                credit=sum((-1)**(len(state)-len(sub))*(spent['']-spent[sub]) for sub in spent if set(sub)<=set(state))
                combined.append(dict(mode=mode,keys=keys,active=state or '-',cycles=cycles,gain=gain,interaction=credit,
                    **{k:r[k] for k in ('slots','fifo','first_tx','last_tx','first_o','gap_ticks','data_ticks','stall_in','stall_out','both')}))
            marg=defaultdict(list)
            for perm in itertools.permutations(keys):
                for j,k in enumerate(perm):
                    def value(l):return spent[''.join(c for c in keys if c in perm[:l])]
                    marg[k].append(value(j)-value(j+1))
            for k,values in marg.items():
                effects.append(dict(mode=mode,keys=keys,key=k,min=min(values),max=max(values),mean=sum(values)/len(values)))
        for depth in (23,24,25):
            key=f'fifo{depth}'; cycles,r=fetch('iv',key)
            raw=gzip.decompress(source(A/'iv'/mode/key/'trace.log.gz').read_bytes()).decode().splitlines()
            x=[line.split() for line in raw if line.split()[0]=='0']
            refused=[a for a in x if a[18]=='1' and a[5]=='0']
            assert len(x)==cycles and len(refused)==int(r['stall_in'])
            assert all(int(a[21])+8>depth and int(a[15])==0 for a in refused)
            fifo.append(dict(mode=mode,depth=depth,cycles=cycles,stalls=len(refused),
                       stall_ticks=intervals(int(a[1]) for a in refused),popping=sum(int(a[7]) for a in refused),
                       peak_reserved=max(int(a[21]) for a in x),peak_filled=max(int(a[20]) for a in x)))
    bad=table(A/'results/negative.csv')
    for item in bad: assert item['reason'] in source(A/item['batch']/item['mode']/item['config']/'frames.log').read_text()
    assert len(bad)==12 and sum(d['reason'].startswith("TIMEOUT") for d in bad)==10
    reset=table(V/'audit/final_replay/reset_failures.csv')
    for m in ('lut','base2'):
        group=[a for a in reset if a['design']=='ordered_'+m]
        assert len(group)==12 and all(int(r['t'])==int(r['cut'])+1 and len(bytes.fromhex(r['bytes']))==16 for r in group)
    for name,recs in [('factorial',combined),('marginal',effects),('fifo',fifo)]:dump(out/(name+'.csv'),recs)

def sparse(out):
    _,meta=ref.public()
    pair={(r['mode'],int(r['id'])):r for r in table(A/'results/paired.csv')}
    groups={'teacher':[0],'all':list(range(1200)),'unique':sorted(np.unique([m['sha'] for m in meta],return_index=True)[1])}
    for i,r in enumerate(meta): groups.setdefault('suite_'+r['suite'],[]).append(i)
    tab=[]
    for mode in ('lut','base2'):
        root=A/'snapshots'/mode/'orig18'
        lines=source(root/'frames.log').read_text().splitlines()
        assert lines[1201]=='END 1200'
        frames=list(csv.DictReader(lines[:1201]))
        assert gzip.decompress(source(root/'out.mem.gz').read_bytes())==source(V/'golden'/f'{mode}.mem').read_bytes()
        for i,r in enumerate(frames):
            cmp=pair[mode,i]
            assert int(r['id'])==i and r['cycles']==cmp['cycles'] and int(r['mac'])==16384-int(cmp['saved_mac'])
            assert int(r['v'])==64-int(cmp['saved_v']) and int(r['mac'])==64*(128+int(r['pv']))
        for group,idx in groups.items():
            vec=lambda col: np.array([int(frames[i][col]) for i in idx],dtype=int)
            c=vec('cycles'); mac=vec('mac')
            tab.append(dict(mode=mode,group=group,n=len(idx),mean=c.mean(),p95=np.sort(c)[math.ceil(.95*len(c))-1],
              fastest=c.min(),slowest=c.max(),worst_id=idx[c.argmax()],less336=(c<336).sum(),equal336=(c==336).sum(),
              over336=(c>336).sum(),less367=(c<367).sum(),equal367=(c==367).sum(),over367=(c>367).sum(),
              avg_mac=mac.mean(),avg_v=vec('v').mean(),avg_bytes=((192+vec('v'))*16).mean(),
              mac_pct=100*mac.sum()/(64*c.sum()),dense_pct=100*256*len(c)/c.sum()))
    dump(out/'policy18.csv',tab)
    r=pair['lut',937]
    assert (r['s1d1v0'],r['s0d0v1'],r['cycles'],r['last_v'],r['saved_mac'])==('367','376','376','274','2048')
    probe=source(A/'sparse_teacher/lut/orig18/937.log').read_text().splitlines()
    records=defaultdict(dict)
    for line in probe:
        p=line.split()
        if p and p[0] in ('V','T','B'): records[p[0]][int(p[1])]=p[2:]
    assert [t for t in range(260,276) if records['V'][t][5]=='0' and records['V'][t][7]=='13']==list(range(260,276))
    assert [t for t in range(284,295) if t in records['T']]==[284,294]
    assert max(t for t,p in records['B'].items() if int(p[0])==0)==274
    assert max(t for t,p in records['B'].items() if int(p[0])==1)==376

def physical(out):
    phase=table(V/'physical/phases.csv')
    resources=table(V/'physical/resources.csv')
    sta=table(V/'physical/sta.csv')
    mapping=table(V/'physical/mapping.csv')
    result=[]
    for row in phase:
        name,step=row['design'],row['stage']
        if name!='sync350' and step!='reopen': continue
        res=next(r for r in resources if r['design']==name and r['stage']==step)
        fields={k:res[k] for k in ('lut','logic','ram','srl','ff','ram36','ram18','dsp')}
        if step=='reopen':
            fields['extended_wns']=next(r['wns'] for r in sta if r['design']==name and r['sta']=='extended')
            mp=next(r for r in mapping if r['design']==name)
            for k in ('drc','disabled','CLR_PRE'): fields[k]=mp[k]
        else:
            fields.update(extended_wns='',drc='',disabled='',CLR_PRE='')
        result.append(dict(**row,**fields))
    dump(out/'physical.csv',result)
    assert [r['wns'] for r in table(S/'research/sram/results/checkpoints.csv')]==['-3.157','0.301','0.301']
    assert len([r for r in table(S/'timing/results/summary.csv') if r['design']=='sync350' and r['stage'] in ('slow','fast')
                 and r['full_frames']=='6' and r['aborted']=='2' and r['sdf_unclosed']=='3'])==2
    assert [r['cycle'] for r in table(S/'research/pulse/verified/pulse_exceptions.csv')]==['35','35','2']
    assert 'Fatal: unknown control at edge 567000' in source(S/'research/first_read/full1/simulate.log').read_text()
    assert 'want=2032 got=2040' in (COMMON.parent/'00_总控/验收证据/协议正反例.log').read_text()
