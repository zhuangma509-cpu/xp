"""Check observed payloads per port and per stage; reconstruct live ranges from consumers."""
import csv, gzip, itertools, re
from collections import defaultdict, deque
from probe import fields,dump,np,ref,HERE

def rows(path):
    with path.open() as f: return list(csv.DictReader(f))

def intervals(ts):
    ts=sorted(ts)
    groups=(list(x[1] for x in grp) for _,grp in itertools.groupby(enumerate(ts),lambda p:p[1]-p[0]))
    return ' '.join(str(g[0]) if len(g)==1 else f'{g[0]}-{g[-1]}' for g in groups)

def bus128(a,bits=16):
    return sum(int(x)<<(i*bits) for i,x in enumerate(a))

def equal(raw,a,bits=16):
    want=bus128(a,bits)
    assert int(raw,16)==want, (raw,hex(want))

def sample(d,flag):
    return [r['cycle'] for r in d if r[flag]==1]

def parse_raw(path):
    groups=defaultdict(list)
    for s in gzip.decompress((path/'observe.log.gz').read_bytes()).decode().splitlines():
        if s.startswith('C '):
            d=fields(s.split()[1:])
            groups[d['frame']].append(d)
    return groups

def frame_check(beat,plan,spec,x,second):
    read_at={}; uses=defaultdict(list)
    task_done={}; pushq=deque(); dq=deque(); vals={}; late=[]
    firsts=[{},{}]; weights_at={}
    jobs=[4*k for k in range(4)]+[16+8*g+4*k+j for g in range(2) for j in range(4) for k in range(2)]
    ident=deque((tag,i) for tag in jobs for i in range(8 if tag>=16 else 32))
    q,k,v=x
    order=deque((h,part) for h in range(64) for part in range(2))
    delays=deque([None]*18)
    previous=0; rsv=0; act=0; done=0; pos=0
    for d in beat:
        t=d['cycle']
        if not d['rst_n']:
            assert d['valid_after']==16*'0' and t==350 and pos==63
            break
        assert int(d['diag'],16)==previous
        previous=((previous<<1)|d['fire'])&32767
        if d['en'] and not d['write']:
            for j in range(8):
                addr=d[f'a{j}']
                name,off=next((name,addr-plan[name]) for name in 'qkv' if 0<=addr-plan[name]<512)
                assert (name,off) not in read_at
                read_at[name,off]=t+1
        if d['fire']:
            tag,kk=ident.popleft()
            assert (tag,kk)==(d['fire_tag'],d['beat']) and (kk==0)==d['launch'] and (kk==(7 if tag>=16 else 31))==d['finish']
            g,b,j=(tag>>3)&1,(tag>>2)&1,tag&3
            assert d['returned']==sum(c<t for (name,_),c in read_at.items() if name!='p')//8
            if tag<16:
                equal(d['lhs'],q[g*8:g*8+8,kk])
                equal(d['rhs'],k[b*8:b*8+8,kk])
                for a in range(8):
                    uses['q',(g*8+a)*32+kk].append(t)
                    uses['k',(b*8+a)*32+kk].append(t)
            else:
                equal(d['lhs'],spec[f'P{b}'][8*g:8*g+8,kk])
                equal(d['rhs'],v[b*8+kk,8*j:8*j+8])
                for i in range(8):
                    uses['p',(8*g+i)*16+8*b+kk].append(t)
                    uses['v',(8*b+kk)*32+8*j+i].append(t)
            if d['finish']: task_done[tag]=t
        assert d['push']==sum(9<=t-fin<=16 for fin in task_done.values())
        if d['pop']:
            tag,r,data=pushq.popleft()
            assert (d['pop_tag'],d['pop_row'],d['result'])==(tag,r,data)
            if tag>=16:
                h=32*((tag>>3)&1)+8*(tag&3)+r
                b=(tag>>2)&1
                assert h%16 not in firsts[b]
                firsts[b][h%16]=(h,t)
        if d['push']:
            tag,r=d['push_tag'],d['push_row']
            assert t==task_done[tag]+9+r
            g,b,j=(tag>>3)&1,(tag>>2)&1,tag&3
            output=spec[f'U{b+1}'][8*g+r,8*j:8*j+8] if tag>=16 else spec[f'S{b}'][8*g+r]
            equal(d['aligned'],output,37)
            pushq.append((tag,r,d['aligned']))
        if d['launch']: assert rsv<=17
        rsv+=d['launch']*8-d['pop']
        assert 0<=len(pushq)==d['filled_after']<=rsv==d['reserved_after']<=25
        if not second:
            if d['exp']:
                g,b=d['exp_q'],d['exp_k']
                if d['exp_alpha']:
                    assert b==1
                    gap=spec['m_final'][8*g:8*g+8,0]-spec['m0'][8*g:8*g+8,0]
                    expected=spec['A'][8*g:8*g+8,0]
                else:
                    r=8*g+d['exp_row']
                    gap=spec['m_final' if b else 'm0'][r,0]-spec[f'S{b}'][r]
                    expected=spec[f'P{b}'][r]
                equal(d['dif'],gap,37)
                vals[t+4]=expected
            assert d['exp_out']==(t in vals)
            if d['exp_out']: equal(d['exp_data'],vals[t])
        if d['sv']:
            g,b,i=d['sq'],d['sk'],d['sr']
            r=8*g+i
            assert (g,b,i) not in weights_at
            weights_at[g,b,i]=t
            equal(d['p'],spec[f'P{b}'][r])
            if b:
                assert int(d['alpha'],16)==spec['A'][r,0] and int(d['dval'],16)==spec['D'][r,0]
            for a in range(8): read_at['p',16*r+8*b+a]=t
        if d['take']:
            h,part=order.popleft()
            assert d['ce'] and (h,part)==(d['head'],d['part'])
            for bank in firsts:
                owner,written=bank[h%16]
                assert owner==h and written<t
                if part==1: del bank[h%16]
            g=h//32; r=8*g+h%8; start=8*((h//8)%4)+4*part
            assert weights_at[g,1,h%8]<t
            new=(h,part,r,start)
        else: new=None
        for ix,field in enumerate(['first_after','second_after']):
            assert int(d[field],16)==sum(1<<s for s in firsts[ix])
        assert d['u_valid']==(delays[1] is not None)
        if d['u_valid']:
            h,part,r,start=delays[1]
            assert d['u_id']==8*h+part and int(d['d2'],16)==spec['D'][r,0]
            equal(d['merged'],spec['U'][r,start:start+4],35)
        assert d['norm_valid']==(delays[-1] is not None)
        if d['norm_valid']:
            h,part,r,start=delays[-1]
            equal(d['norm'],spec['out'][r,start:start+4])
            if part and d['ce']: dq.append((h,t))
        if d['ce']:
            delays.pop()
            delays.appendleft(new)
        if d['wr']:
            h,stamp=dq.popleft()
            z=32*(h//32)+4*(h%8)+(h//8)%4
            assert d['target']==h and d['incoming']==z and t>stamp and not act&(1<<z)
            equal(d['wd'],spec['out'].reshape(64,8)[z])
            assert d['bypass']==(z==pos) and d['store']==(z!=pos)
            act|=1<<z
        assert (d['retire']==1)==(bool(act&(1<<pos)) and not (d['en'] and not d['write']))
        if d['retire']:
            assert d['write'] and d['z']==pos and d['a0']==plan['o']+8*pos
            act^=1<<pos
            pos+=1
        assert act==int(d['valid_after'],16)
    assert not ident and not order and not dq and not pushq and len(weights_at)==32
    assert len(read_at)==1792 and set(uses)==set(read_at)
    for key,ts in uses.items():
        assert len(ts)==(4 if key[0]=='p' else 2) and min(ts)>read_at[key], (key,ts,read_at[key])
    if not plan['abort']: assert pos==64 and act==0
    return read_at,uses,weights_at

def analyze(root,out,stim):
    base=parse_raw(root/'evidence'); pair=parse_raw(root/'pair')
    plan,x,y=stim
    integer=ref._spec.evaluate(x,'base2')
    lives=[]; peaks=[]; checks=[]; delta=[]; words=[]
    assert len(plan)==len(base)==len(pair)==13
    assert rows(root/'pair/pressure.csv')==rows(root/'evidence/pressure.csv')
    for n,item in enumerate(plan):
        for second,group in enumerate((base[n],pair[n])):
            name=('sync350','rtl2')[second]
            obj={k:a[n] for k,a in integer.items()}
            stored,uses,w=frame_check(group,item,obj,x[n],second)
            if n==0:
                for (m,i),start in sorted(stored.items()):
                    words.append(dict(design=name,matrix=m,i=i,stored=start,first=min(uses[m,i]),last=max(uses[m,i]),
                                      count=len(uses[m,i]),ticks=' '.join(map(str,uses[m,i]))))
                changes={m:np.zeros(351,dtype=int) for m in 'qkvp'}
                for (m,i),start in stored.items():
                    changes[m][start]+=1
                    changes[m][max(uses[m,i])]-=1
                live={k:np.cumsum(a)[1:] for k,a in changes.items()}
                live.update(qkv=live['q']+live['k']+live['v'])
                live['qkvp']=live['qkv']+live['p']
                for key,arr in live.items():
                    ticks=np.flatnonzero(arr==arr.max())+1
                    peaks.append(dict(design=name,memory=key,words=arr.max(),ticks=len(ticks),runs=intervals(ticks)))
                for j,d in enumerate(group):
                    lives.append(dict(design=name,cycle=j+1,**{k:v[j] for k,v in live.items()},
                           slots0=d['first_count_after'],slots1=d['second_count_after'],reorder=d['valid_count_after']))
            checks.append(dict(frame=n,design=name,case=item['case'],cycles=len(group) if not item['abort'] else '',
                 abort=item['abort'],stored_and_consumed=len(stored),all_reads=sum(map(len,uses.values())),
                 rows=len(sample(group,'pop')),softmax=len(w),parts=len(sample(group,'take')),
                 generated=len(sample(group,'wr')),retired=len(sample(group,'retire')),mac=sum(d['mac'] for d in group)))
        for a,b in zip(base[n],pair[n],strict=True):
            assert all(a[key]==b[key] for key in ('cycle','en','write','fire','pop','take','wr','retire','diag','done_after'))
            if a['en']: assert (a['addr'],a['bus'])==(b['addr'],b['bus'])
            if a['fire']: assert (a['lhs'],a['rhs'])==(b['lhs'],b['rhs'])
        if n==0:
            for case,group in [('sync350',base[0]),('rtl2',pair[0])]:
                for d in group:
                    if d['sv']:
                        g,k=d['sq'],d['sk']
                        earliest=min(r['cycle'] for r in group if r['fire'] and r['fire_tag']==16+8*g+4*k)
                        delta.append(dict(design=case,g=g,k=k,row=d['sr'],sv=d['cycle'],first_pv=earliest,
                                          margin_cycles=earliest-1-d['cycle']))
    for filename,table in [('checked',checks),('peaks',peaks),('words',words),('live',lives),('sm',delta)]:
        dump(out/f'{filename}.csv',table)
    return base[0],pair[0]
