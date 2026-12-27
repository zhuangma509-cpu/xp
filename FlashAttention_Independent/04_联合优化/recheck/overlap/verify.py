"""Rebuild synchronized comparisons from saved runs, no simulation required."""
from run import *
def emit(d,name,rows):
    fp=io.StringIO()
    w=csv.DictWriter(fp,fieldnames=rows[0],lineterminator='\n')
    w.writeheader(); w.writerows(rows)
    path=d/name
    if path.exists():assert path.read_text()==fp.getvalue(),path
    else:path.write_text(fp.getvalue())
def load(p):return json.loads(p.read_text())
def digest(path):return sha(path.read_bytes())
def verify(folder):
    assert __debug__
    d=ROOT/folder
    for f in ('LOCK.sha256','EXTRA.sha256'):
        subprocess.run(['sha256sum','--quiet','-c',f],check=True,cwd=ROOT)
    metrics=[];deadlines=[];negative=[];counts=[]
    for key in ['guard6','fast','guard','B8']:
        C=CYCLES[key];T=PERIOD[key]; p=513-C
        core=d/key; lock=ROOT/('extra' if key=='guard' else 'lock')/key
        subprocess.run(['sha256sum','--quiet','-c','source.sha256'],check=True,cwd=core)
        subprocess.run(['sha256sum','--quiet','-c','inputs.sha256'],check=True,cwd=lock)
        vectors0=vectors(key)
        for kind in ('quick','full','reserve','at_risk'):
            test=core/kind; info=load(test/'summary.json'); trace=load(test/'trace_plan.json')
            assert info['generator']==digest(ROOT/'run.py') and info['vector_sha256']==sha(vectors0.tobytes())
            assert trace['write_edges']==retire_schedule(key)
            for tool in ('vl','iv') if 'iv' in info else ('vl',):
                assert digest(test/f'{tool}.u16be')==info['expected_host_sha256']==info[tool]['host_sha256']
                assert sha(gzip.decompress((test/f'{tool}.log.gz').read_bytes()))==info[tool]['events_sha256']
                assert (test/f'{tool}.log').read_text().startswith('PASS ticks='+str(info['ticks'])+' ')
            counts.append(dict(key=key,kind=kind,tools='vl+iv' if 'iv' in info else 'vl',ticks=info['ticks'],
                conflicts=info['conflicts'],interrupts=info['counts'].get('interrupts',0),**{k:v for k,v in info['counts'].items() if k!='interrupts'}))
            if kind=='quick':
                observed=[]
                for row in gzip.decompress((test/'iv.log.gz').read_bytes()).decode().splitlines():
                    e,t,i,c,st,a,v,o,w,en,addr,data=row.split()
                    if int(i)==147:
                        c=int(c);assert int(st,16)&0x14==0x14
                        assert int(a,16)==1536+(p+c-1 if c<C else 0)
                        if int(w):
                            assert int(addr,16)%2048==1536+8*len(observed)
                            observed.append(c)
                assert observed==trace['write_edges']
                for j,edge in enumerate(observed):
                    read=max(0,8*j+8-p)
                    for b in range(C):
                        # With B extra idle reads and <= B missing requests, the
                        # latest read of the last word of each packet is bounded.
                        latest=8*j+8-(p+b)
                        assert latest<=0 or latest+b<edge
                    deadlines.append(dict(key=key,j=j,last_word=8*j+7,read_by=read,replaced=edge,gap=edge-read))
                assert sorted((v-max(0,8*j+8-p),j) for j,v in enumerate(observed))[:2]==[(1,63),(8,62)]
            if kind=='full':
                raw=(test/'vl.u16be').read_bytes()
                assert raw==vectors0[:,1536:].tobytes()
                ref=(P/'integration/basevl' if key=='B8' else (P/'results' if key=='guard6' else P/'recheck/split')/key/'teacher')
                assert raw[:1233*1024]==(ref/'actual.u16be').read_bytes()[:1233*1024]
                st=trace['streams'][0]
                assert st['ii_min']==st['ii_max']==2048 and st['ticks']==1249*2048+C-1
            if kind=='at_risk':
                negative.extend(dict(key=key,**e) for e in trace['conflicts'])
                assert trace['conflicts'][0]['first_unread']==511 and trace['conflicts'][0]['cycle']==C
                assert trace['streams'][1]['ii_min']==trace['streams'][1]['ii_max']==2048+C
                assert trace['streams'][2]['ii_min']==trace['streams'][2]['ii_max']==2065
        for strict in (0,1):
            name=f'smoke{strict}'+('_12' if key=='guard' else '')+'.log'
            lines=(lock/name).read_text().splitlines()
            ii=2048+strict
            assert [s for s in lines if s.startswith('FRAME')]==[f'FRAME {i} load={1+i*ii} start={1537+i*ii} finish={1536+C+i*ii}' for i in range(5)]
            first=1536+C+ii-1; batch=5*ii+C-1
            assert f'TAIL 0 edge={first}' in lines and f'TAIL 4 edge={batch}' in lines
            metrics.append(dict(key=key,C=C,NS=T,prefix=p,strict=strict,II=ii,interval_ns=ii*T,old_II=C+2048,
                reduction_pct=round(100*(1-ii/(C+2048)),4),fps_gain_pct=round(100*((C+2048)/ii-1),4),
                isolated=ii+C-1,cold_first_tail=first,batch5=batch,batch5_ns=batch*T))
    for name,rows in [('metrics.csv',metrics),('deadlines.csv',deadlines),('negative.csv',negative),('counts.csv',counts)]:
        emit(d,name,rows)
    print('PASS 4 keys, 16 campaigns, 256 packet deadlines, 12 missed deadlines, model and archive byte checks')
if __name__=='__main__':verify(sys.argv[1] if len(sys.argv)>1 else 'check')
