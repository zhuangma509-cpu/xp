"""Independent schedule proof, phase II comparison, and point-in-time r1 host path check."""
from run import *
def table(p):return list(csv.DictReader(p.open()))
def one(rows,**kwargs):
    x,=[r for r in rows if all(r[k]==str(v) for k,v in kwargs.items())]
    return x

def exhaust(f,times):
    # bit k of good or bad means "some path with k offered old-read slots".
    # Require the current packet fully read before allowing this edge's transfer.
    # In a failed history, slots are still counted hypothetically.
    old=times
    assert len(old)==64 and old[-1]==f.c
    to_end=dict(zip(old,range(8,513,8)))
    count=0
    for m in range(513):
        good=1;bad=0
        for t in range(1,f.c+1):
            if t in to_end:
                overdue=(1<<max(0,to_end[t]-m))-1
                bad|=good&overdue
                good&=~overdue
            if t<f.c:
                good|=good<<1
                bad|=bad<<1
        assert not good&bad
        assert good|bad==(1<<f.c)-1
        for k in range(f.c):
            assert bool(good&(1<<k))==(k+m>=512)
            count+=1
    return count

def backward(f,report):
    key='guard' if f.c==307 else 'guard6'
    h=ROOT/'04_联合优化/recheck/overlap/check'
    traffic=table(report/'traffic.csv')
    controls=table(report/'controls.csv')
    old=table(h/'metrics.csv')
    for mode in ('peak','strict'):
        data=one(traffic,point=f.tag,mode=mode,n=5)
        isolated=one(traffic,point=f.tag,mode=mode,n=1)
        prior=one(old,key=key,strict=int(mode=='strict'))
        assert int(data['first_tail'])==int(isolated['total'])+1536
        assert [prior[k] for k in ('C','II','interval_ns','cold_first_tail','batch5','batch5_ns','isolated')]==[
              data[k] for k in ('cycles','II','II_ns','first_tail','total','total_ns')]+[isolated['total']]
    actual=table(report/'packets.csv')
    before=table(h/'deadlines.csv')
    times=[]
    for j in range(64):
        a=one(actual,point=f.tag,packet=j)
        p=one(before,key=key,j=j)
        assert [a[k] for k in ('word','latest_at_min_prefix','write','gap')]==[p[k] for k in ('last_word','read_by','replaced','gap')]
        times.append(int(a['write']))
    assert sorted(int(r['gap']) for r in actual if r['point']==f.tag)[:2]==[1,8]
    for case,miss in [('miss_start',1),('miss64',64),('miss_all',512)]:
        c=one(controls,point=f.tag,case=case)
        p=one(table(h/'negative.csv'),key=key,label='deadline_'+str(miss))
        assert (c['observed_lock'],c['conflict_packet'])==(p['cycle'],p['packet'])
    n=exhaust(f,times)
    return dict(point=f.tag,ordered_packets=64,stall_counts_n=n,min_prefix=513-f.c,
                first_tail_delta=1536,deadline_gap_min=1,deadline_gap_next=8,phase2_cases=3)

def r1(f):
    path=ENG/'physical/runs/r1'/f.tag
    done=json.loads((path/'done.json').read_text())
    cmd=json.loads((path/'command.json').read_text())
    assert done['completed'] and done['rc']==0 and done['final_sha256']==sha((path/'final.dcp').read_bytes())
    assert cmd['nine']==f.nine and cmd['plan_sha256']==f.seen[rel(ENG/'physical/plan.json')]
    assert cmd['threads']==4 and cmd['round']=='r1' and cmd['ns']==12 and cmd['designated']
    for p in f.sources:
        check=path/('shell.sv' if p.name=='shell.sv' else 'rtl/'+p.name)
        assert sha(check.read_bytes())==f.seen[rel(p)]
    assert sha((path/'design.xdc').read_bytes())==f.seen['04_联合优化/recheck/impl/guardShell12/impl/design.xdc']
    rp=path/'reopen'
    timing=(rp/'route_timing.rpt').read_text()
    fields=timing.split('| Design Timing Summary')[1].split('WNS(ns)')[1].splitlines()[2].split()
    wns,whs,wpws=(float(fields[i]) for i in (0,4,8))
    assert min(wns,whs,wpws)>=0 and all(float(fields[i])==0 for i in (1,2,5,6,9,10))
    path1=timing.split('Max Delay Paths',1)[1]
    def grab(label):
        return re.search(re.escape(label)+r'\s+(\S+)',path1).group(1)
    begin,end,delay=map(grab,['Source:','Destination:','Data Path Delay:'])
    assert end.startswith('host_rdata[') and grab('Requirement:')=='12.000ns'
    util=(rp/'route_util.rpt').read_text()
    def number(label):
        return int(re.search(r'\|\s+'+label+r'\s+\|\s+(\d+)\s+\|',util).group(1))
    lut,ff,dsp,slices,bram=map(number,['Slice LUTs','Slice Registers','DSPs','Slice','Block RAM Tile'])
    banks=[r for r in (rp/'route_util_hier.rpt').read_text().splitlines() if '.bank_u ' in r]
    assert len(banks)==8 and all(int(q.split('|')[5])==128 for q in banks)
    prior=one(table(ROOT/'04_联合优化/recheck/impl/impl.csv'),candidate=cmd['core'],run='new',ns=12,scope='overlap' if f.stream else 'shell')
    assert prior['nine']==f.nine and prior['result_dcp']!=done['final_sha256']
    assert [float(prior[k]) for k in ('WNS','WHS','WPWS','LUT','FF','DSP','Slice','BRAM')]==[wns,whs,wpws,lut,ff,dsp,slices,bram]
    return dict(point=f.tag,LUT=lut,FF=ff,DSP=dsp,Slice=slices,bank_LUTRAM=1024,BRAM=bram,
                WNS_ns=wns,WHS_ns=whs,WPWS_ns=wpws,worst_setup_source=begin,destination=end,
                path_ns=delay[:-2],r1_dcp=done['final_sha256'],phase2_dcp=prior['result_dcp'])

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    report=HERE/sys.argv[1]
    points=[];proof=[]
    for c in ['guard307','guard6']:
        for scope in ['orig','overlap']:
            f=Frozen(c+'_'+scope+'_12')
            points.append(r1(f))
            if f.stream:proof.append(backward(f,report))
    csvfile(report/'r1.csv',points)
    csvfile(report/'bounds.csv',proof)
    print('PASS historical metrics, packet windows, schedule bounds and r1 host paths')
