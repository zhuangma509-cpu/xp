"""Cross-check every sampled edge independently of the DUT's pending, packet and cursor registers."""
from run import *
def audit(out,f,capture_open=gzip.open):
    T=Traffic(f)
    assert json.loads((out/'plan.json').read_text())==json.loads(json.dumps(T.plan))
    src=json.loads((out/'inputs.json').read_text())
    assert src['locked']==f.seen and src['nine']==f.nine
    assert all(sha((HERE/p).read_bytes())==h for p,h in src['ancillary'].items())
    cmds=json.loads((out/'commands.json').read_text())
    assert len(cmds)==2 and all(x['exit']==0 for x in cmds)
    assert not (out/'compile.log').read_bytes()
    log=(out/'simulate.log').read_text()
    assert log.count('OBSERVED')==1 and f'OBSERVED ticks={len(T.req)}' in log
    assert not re.search('error|fatal|fail|stop|warning|timeout',log,re.I)
    S=f.stream; C=f.c
    dram=[None]*2048
    run=busy=done=locked=0
    old=None; next_old=512
    labels={p['offset']:p for p in T.plan}
    cases=[]; events=[]; flows=[]; controls=[]; frame_rows=[]; counts=collections.Counter()
    actual_writes_seen=set()
    def check(cond,detail=''):
        if not cond:raise AssertionError(f'{f.tag}/{name} i={i} core_t={t} {detail!r}\n{line}')
    def event(action):
        events.append(dict(point=f.tag,case=name,action=action,tick0=i,relative=ds,core_t=t,
                    rst=rst,start=s,en=e,we=we,address=a,write_data=d,busy=busy,done=done,ready=grant,
                    read_data=value,post_busy=pb,post_done=pd,post_locked=pl))
    with capture_open(out/'capture.txt.gz','rt') as cap,gzip.open(out/'requests.txt.gz','rt') as stim:
        assert int(next(stim))==len(T.req)
        for i,req in enumerate(T.req):
            line=next(cap)
            r=line.split()
            rst,s,e,we,a,d=req
            if i in labels:
                p=labels[i]; name=p['name']
                info=dict(point=f.tag,case=name,ticks=p['end']-i,starts=[],completions=[],firsts=[],tails=[],faults=[],
                          hwr=0,hrd=0,denied=0,blocked=0,core_reads=0,core_writes=0,aborts=0,extra=0,disabled_ready=0)
                cases.append(info)
            ds=i-p['offset']+1
            strobe=bool(rst and not busy and s)
            t=(run+1 if busy else int(strobe))
            check(tuple(int(v,16) for v in next(stim).split())==req)
            check(len(r)==15 and int(r[0])==i and int(r[1])==436000+i*12000 and int(r[9])==438000+i*12000)
            check(tuple(map(int,r[2]))+(int(r[3],16),int(r[4],16))==req)
            check(r[5:7]==r[10:12] and (r[6]=='000' or r[7:9]==r[12:14]),'B/E')
            obs=int(r[5],16); ctl=int(r[6],16)
            grant=(obs>>16)&1;value=obs&65535
            pb,pd,pl=map(int,r[14])
            check((obs>>17)==2*busy+done,'pre status')
            if strobe:
                k=p['ids'][len(info['starts'])]
                check(dram[:1536]==f.x[k],'QKV completeness')
                info['starts'].append(ds);event('start')
                rw=ww=0;trace=[]
            if busy and rst and s:info['extra']+=1
            wr=bool(rst and t in f.wp)
            rd=bool(rst and 2<=t<=193)
            check(ctl==(0x1ff if wr else 0xff if rd else 0),'internal enable/dir')
            addrs=[]
            if rd or wr:
                check(int(r[7],16)==f.addr[t],'internal address')
                addrs=[(f.addr[t]>>(11*n))&2047 for n in range(8)]
                data=[(int(r[8],16)>>(16*n))&65535 for n in range(8)]
                if wr:
                    check(data==[f.y[k][a-1536] for a in addrs],'core O')
                    trace.append(t)
                    info['core_writes']+=1;ww+=1
                else:
                    check(data==[f.x[k][a] for a in addrs],'core QKV')
                    info['core_reads']+=1;rw+=1
            last=wr and t==C
            # First lost word judged from actual old-read progress vs actual write address.
            hit=S and next_old<512 and wr and (1536+next_old) in addrs
            if S:
                readok=(next_old<512 and not hit and a==1536+next_old) or (next_old==512 and last and a==1536)
                expect=rst and not locked and ((not busy and not s and a<1536) if we else readok)
            else:
                expect=rst and not busy and not s
            check(grant==int(expect),'grant')
            if e and grant:
                if we:
                    check(not busy and not s and a<1536)
                    dram[a]=d;info['hwr']+=1
                else:
                    check(value==dram[a] and a not in addrs,'host data / simultaneous access')
                    if S:
                        if next_old==512:
                            check(last and a==1536)
                            old=k;next_old=0
                        check(value==f.y[old][next_old],'old frame alias')
                        next_old+=1
                    info['hrd']+=1
                    if a in (1536,2047):
                        info['firsts' if a==1536 else 'tails'].append(ds)
                        event('O0' if a==1536 else 'O511')
            if not(e and grant and not we):check(value==0,'inactive payload')
            if e and not grant:
                info['denied']+=1
                if locked:info['blocked']+=1
                if not locked and (info['denied']<=12 or t==C):event('reject')
            if not e and grant and i<p['end']:info['disabled_ready']+=1
            if not rst and busy:
                event('abort')
                info['aborts']+=1
            if hit and not locked:
                check(not grant)
                info['faults'].append(t);event('lock')
            if wr:
                for j,v in zip(addrs,data):dram[j]=v
            if last:
                if S and not (locked or hit):
                    if not (e and grant and not we):
                        check(next_old==512); old=k;next_old=0
                info['completions'].append(ds);event('complete')
                check(ds-info['starts'][-1]==C-1 and (rw,ww)==(192,64) and trace==f.w)
                actual_writes_seen.add(tuple(trace))
            if i<len(f.frozen_requests):
                script=f.frozen_requests[i]
                check(obs==int(script[6],16),'frozen expected')
                for idx in (0,1):
                    b=f.frozen_samples[2*i+idx].split()
                    check(b==['BE'[idx],r[1+8*idx],*script[:6],str(busy),str(done),str(grant),f'{value:04x}'],'frozen sample')
            if not rst:
                run=busy=done=locked=0;old=None;next_old=512
            else:
                locked=int(locked or hit);done=int(last);busy=int(0<t<C);run=t if busy else 0
            check((pb,pd,pl)==(busy,done,locked),'post status')
            if i==p['end']-1:
                check(len(info['starts'])==len(p['ids'])==len(info['completions'])+info['aborts'],'frame count')
                if name=='native':
                    check(info['aborts']==1 and info['hrd']==2048 and info['hwr']==7680 and not info['denied'])
                if 'mode' in p:
                    mode=p['mode']; n=len(p['ids']);peak=mode=='peak'
                    ii=2048+(0 if peak else 1 if S else C)
                    check(info['hwr']==n*1536 and info['hrd']==n*512 and info['denied']==0)
                    check(info['starts']==[1537+j*ii for j in range(n)])
                    check(info['firsts']==[ds+C-int(peak) for ds in info['starts']])
                    check(info['tails'][-1]==info['ticks']==2048+C-int(peak)+(n-1)*ii)
                    check(info['tails']==[d+511+1536*(S and j<n-1) for j,d in enumerate(info['firsts'])])
                    flows.append(dict(point=f.tag,mode=mode,n=n,cycles=C,II=ii if n>1 else None,
                                II_ns=ii*12 if n>1 else None,first_o0=info['firsts'][0],
                                first_tail=info['tails'][0],first_tail_ns=info['tails'][0]*12,
                                total=ds,total_ns=ds*12))
                    for j,k in enumerate(p['ids']):
                        frame_rows.append(dict(point=f.tag,mode=mode,n=n,id=k,start=info['starts'][j],
                                   last_write=info['completions'][j],O0=info['firsts'][j],O511=info['tails'][j]))
                should=p.get('must_lock',False)
                if name=='held_start':
                    check(info['starts']==[1537+C*j+int(j==2) for j in range(3 if S else 2)])
                    if S:check(info['faults']==[f.w[0]] and info['blocked']>=C+1)
                if name=='reset_on_last':check(info['aborts']==1 and info['hwr']==3*1536 and info['hrd']==1024+2*(not S))
                if name=='retry':check(info['extra']==4 and info['hrd']==(512 if S else 520))
                if 'budget' in p:
                    b=p['budget'];skips=set(p['dropped']);m=p['prefix']
                    check(info['starts'][1]-1537==2048+b+int(p['strict']))
                    # Independent prediction using opportunities, with strict-before-write semantics.
                    j=next((j for j,w in enumerate(f.w) if m+w-1-sum(t<w for t in skips)<8*(j+1)),None)
                    check((j is not None)==should==(len(skips)>b))
                    check(info['faults']==([f.w[j]] if should else []),'lock edge')
                    if should:
                        check(info['blocked']>=32 and info['hrd']>=m+512 and info['tails']==[ds] and not locked)
                    else:
                        check(info['hrd']==1024 and len(info['tails'])==2)
                        check(ds==2048+C-int(not p['strict'])+2048+b+int(p['strict']))
                    controls.append(dict(point=f.tag,case=name,strict=int(p['strict']),m=m,budget=b,
                                  misses=len(skips),II=info['starts'][1]-1537,impossible_t=sorted(skips)[b] if should else None,
                                  conflict_packet=j,observed_lock=info['faults'][0] if should else None,
                                  first_tail=info['tails'][0] if not should else None,denied_after_lock=info['blocked'],
                                  recovery_tail=info['tails'][-1] if should else None))
                if not (should or name=='held_start' and S):check(not info['faults'])
        assert not cap.read() and not stim.read()
    assert actual_writes_seen=={tuple(f.w)}
    deadlines=[]
    for j,w in enumerate(next(iter(actual_writes_seen))):
        latest=C-1-8*(63-j)
        gap=w-latest
        assert gap>=1
        deadlines.append(dict(point=f.tag,packet=j,word=8*j+7,write=w,latest_at_min_prefix=max(0,latest),
                              gap=w-max(0,latest),signed_latest_bound=latest))
    f.recheck()
    totals={key:sum(p[key] for p in cases) for key in ('hwr','hrd','denied','core_reads','core_writes','aborts')}
    between=len(T.req)-sum(q['ticks'] for q in cases)
    assert between==len(cases)-1+2
    summary=dict(point=f.tag,ticks=len(T.req),between_or_trailing=between,native_ticks=len(f.frozen_requests),cases=len(cases),
                 complete=sum(len(p['completions']) for p in cases),locks=sum(len(p['faults']) for p in cases),**totals)
    return dict(scenarios=cases,traffic=flows,frames=frame_rows,controls=controls,events=events,packets=deadlines,summary=[summary])

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Required assertions disabled')
    target=HERE/sys.argv[1]
    results=collections.defaultdict(list)
    for tag in ['guard6_overlap_12','guard6_orig_12','guard307_overlap_12','guard307_orig_12']:
        data=audit(target/tag,Frozen(tag))
        print(data['summary'][0],flush=True)
        for name,rows in data.items():results[name].extend(rows)
    destination=HERE/sys.argv[2]
    destination.mkdir()
    for name,rows in results.items():csvfile(destination/(name+'.csv'),rows)
    print('PASS all four host points verified')
