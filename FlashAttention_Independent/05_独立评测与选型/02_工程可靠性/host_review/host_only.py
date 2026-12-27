"""External deadline monitor. Uses sampled requests and external status only.
Program output is subsequently checked against the separate internal evidence."""
from run import *

def external(records,C):
    t=remaining=expected_done=0
    warning=None;events=[]
    for tick,row in enumerate(records):
        # Only B/E host fields. No kernel bus, no fault bit, no data oracle.
        p=row.split()
        rst,start,en,we=map(int,p[2])
        addr=int(p[3],16)
        host=int(p[10],16)
        assert int(p[5],16)==host
        busy,done,ready=[(host>>i)&1 for i in (18,17,16)]
        assert done==expected_done
        new=bool(rst and start and not busy)
        expected_done=0
        if not rst:
            t=remaining=0
            if warning:
                warning['next_reset_tick0']=tick
                warning=None
            continue
        if new:
            assert not t
            launch=tick
            if warning:warning['extra_launches']+=1
        if new or busy:t+=1
        assert busy==int(2<=t<=C)
        if t==C:
            expected_done=1
            t=0
            if warning:
                assert not ready
                warning['completed_while_lost']+=1
                if warning['first_external_rejection_t'] is None and remaining and en and not we and addr==2048-remaining:
                    warning['first_external_rejection_t']=C
                continue
            assert remaining==0
            remaining=512
        if remaining and en and not we and addr==2048-remaining and not ready:
            assert warning
            if warning['first_external_rejection_t'] is None:warning['first_external_rejection_t']=t
        if ready and en and not we:
            assert remaining>0 and addr==2048-remaining
            remaining-=1
        if 1<=t<C and not warning and remaining>C-1-t:
            warning=dict(launch_tick0=launch,warning_t=t,due_words=remaining,slots_left=C-1-t,
                         first_external_rejection_t=None,completed_while_lost=0,extra_launches=0)
            events.append(warning)
    assert not t and not remaining and not warning
    return events

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    out=HERE/sys.argv[2]
    rows=[]
    for c,C in [('guard307',307),('guard6',323)]:
        tag=c+'_overlap_12'
        with gzip.open(HERE/sys.argv[1]/tag/'capture.txt.gz','rt') as r:
            warnings=external(r,C)
        with (out/'events.csv').open() as f:
            locks=[e for e in csv.DictReader(f) if e['point']==tag and e['action']=='lock']
        assert len(warnings)==len(locks)==7
        for w,l in zip(warnings,locks):
            hit=int(l['core_t'])
            assert w['launch_tick0']+hit-1==int(l['tick0'])
            assert w['warning_t']<hit<=w['first_external_rejection_t']<=C
            assert w['completed_while_lost']==1+int(l['case']=='held_start')
            rows.append(dict(point=tag,case=l['case'],**w,lock_t=hit,advance=hit-w['warning_t']))
    csvfile(out/'external.csv',rows)
    print('PASS external-only warnings precede all',len(rows),'observed locks')
