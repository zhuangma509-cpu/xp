"""Rising-edge model, one frame. No trace is an input. Times start at 1.
op Q = QK, V = PV, R = sum of P via a true 8-beat wave descriptor.
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, asdict

@dataclass(frozen=True)
class Config:
    lanes: int = 8
    borrow: bool = False
    pipe: int = 4       # registered Exp, cycles from input to consumer
    ii: int = 1
    delay: int = 0      # shift the narrow sequencer
    banks: int = 1      # 1,2,4 generations of score, max and m0
    front: bool = True  # narrow starts row 0 as soon as mf[0] available
    block: tuple = ()   # throttle 'take', not the teacher interface
    depth: int = 25
    cut: int = 0        # diagnostic initial 0..8 PV pairs before remaining R
    before: int = 2     # first R count before 'cut' pairs

class Hazard(Exception):
    pass

def microprogram(c, first):
    # Each token selects some contiguous keys in one P row, or consecutive α rows.
    # d register @t, lane consumes @t+1, result folded @t+pipe+1, delivered @t+pipe+2.
    n = c.lanes
    assert n in (1,2,4,8) and c.ii >= 1
    t = first+4+c.delay
    for b in range(4):
        if not c.front or n >= 4:
            # Keep the block-level ready guard until the previous S is accepted.
            earliest = t-c.ii+c.pipe+3 if b else t
            t = max(earliest, first+32*b+11+c.delay)
            if b%2:
                for r in range(0,8,n):
                    yield t,('A',b,r,0)
                    t += c.ii
            else:
                t += 1  # historical prime cycle
        for r in range(8):
            for j in range(0,8,n):
                if c.front and n <= 2 and b%2 and r%n == 0 and j == n:
                    # After first pair of row r, peak r+1 is ready too.
                    yield t,('A',b,r,0)
                    t += c.ii
                yield t,('P',b,r,j)
                t += c.ii

def simulate(c):
    rows = []
    jobs = [('Q',b,0) for b in range(4)]
    pairs = [('V',g*2+k,s) for g in range(2) for s in range(4) for k in range(2)]
    if c.borrow:
        red = [('R',b,0) for b in range(4)]
        jobs += red[:c.before] + pairs[:2*c.cut] + red[c.before:] + pairs[2*c.cut:]
    else:
        jobs += pairs
    jobs = deque(jobs)
    beat = reserved = 0
    pushes, fifo = {}, deque()
    pv = [{},{}]
    p_rows, d_ready = set(), set()
    valid = set()
    cap, prep, exp, alpha, sm, prod = {}, {}, {}, {}, {}, {}
    issued, writes, stalls = [], [], Counter()
    times = defaultdict(list)
    head = part = z = 0
    min_slack = 1000
    for t in range(1,3001):
        tx = {}
        def event(name,payload):
            assert name not in tx
            tx[name] = payload
            times[name].append(t)
        if 2 <= t <= 193:
            event('load',('QKKQVV'[(t-2)//32],t-2))
        returned = 0 if 63 in prod.values() and t>max(prod)+1 else max(0,min(192,t-3))
        if jobs:
            op,b,s = jobs[0]
            stop = None
            if op=='Q' and returned < min((b+1)*32+1+beat,128):
                stop = 'qk_inputs'
            elif op=='V' and 2*(b//2)+1 not in p_rows:
                stop = 'p_second'
            elif op=='R' and b not in p_rows:
                stop = 'p_for_sum'
            elif op=='V' and returned < (168+8*s if b%2 else 160):
                stop = 'v'
            elif beat==0 and reserved > c.depth-8:
                stop = 'credit'
            if stop:
                tx['stall'] = stop
                stalls[stop] += 1
            else:
                if beat==0:
                    reserved += 8
                event('fire',(op,b,s,beat))
                issued.append((t,op,b,s,beat))
                beat += 1
                if beat == (32 if op=='Q' else 8):
                    for r in range(8):
                        assert t+9+r not in pushes
                        pushes[t+9+r] = (op,b,s,r)
                    jobs.popleft()
                    beat = 0
        # Consumers see only pre-edge values. Same-cycle pop cannot reclaim launch credits.
        pop = None
        if fifo:
            op,b,s,r = fifo[0]
            h = b//2*32+s*8+r
            if op=='V' and h%16 in pv[b%2]:
                stalls['bank'] += 1
                tx['stall_pop'] = h
            else:
                pop = fifo.popleft()
                reserved -= 1
                event('pop',pop)
        if head < 64 and all(bank.get(head%16)==head for bank in pv) and (head//32,head%8) in d_ready:
            if t in c.block:
                stalls['take_block'] += 1
            else:
                event('take',(head,part))
                if part == 1:
                    for bank in pv:
                        assert bank.pop(head%16)==head
                    prod[t+19] = head//32*32+head%8*4+(head//8)%4
                    head += 1
                part ^= 1
        if pop is not None:
            op,b,s,r = pop
            if op=='Q':
                cap[b,r] = t
                if (b,r)==(0,0):
                    for u,tok in microprogram(c,t):
                        typ,i,k,j = tok
                        assert u not in exp
                        exp[u] = tok
                        if typ=='A':
                            for rr in range(k,k+c.lanes):
                                alpha[i,rr] = u+c.pipe+1
                        else:
                            pref = u-int(c.lanes<=2 and c.front)
                            assert pref not in prep
                            prep[pref] = tok
                            if j+c.lanes==8:
                                sm[u+c.pipe+2] = (i,k)
            elif op=='V':
                pv[b%2][h%16] = h
            elif b%2:
                assert ('partial',b//2,r) in d_ready
                d_ready.add((b//2,r))
            else:
                d_ready.add(('partial',b//2,r))
        if t in pushes:
            event('push',pushes[t])
            fifo.append(pushes[t])
        if t in prep:
            event('prefetch',prep[t])
        if t in exp:
            event('dif',exp[t])
        if t-1 in exp:
            event('exp',exp[t-1])
        if t-c.pipe-1 in exp:
            event('fold',exp[t-c.pipe-1])
        if t in sm:
            b,r = sm[t]
            if b%2:
                assert alpha[b,r] < t
                if not c.borrow:
                    d_ready.add((b//2,r))
            if r==7:
                p_rows.add(b)
            event('sm',(b,r))
        if t in prod:
            assert prod[t] not in valid
            valid.add(prod[t])
            event('incoming',prod[t])
        if z in valid and t>193:
            writes.append((t,z))
            valid.remove(z)
            event('write',z)
            z += 1
        assert len(fifo)<=reserved<=c.depth and len(valid)<=64
        rows.append(dict(t=t,returned=returned,reserved=reserved,filled=len(fifo),
                         bank0=len(pv[0]),bank1=len(pv[1]),reorder=len(valid),**tx))
        if z==64:
            break
    if z != 64:
        raise Hazard(f'no completion by 3000; head={head}, reserved={reserved}')
    assert not (jobs or fifo or reserved or sum(map(len,pv)) or valid)
    # Liveness proof for delayed score reads, per-row maxima, tag and α pairing.
    for t,(_,b,r,j) in prep.items():
        assert t > cap[b,r]
        if (b+c.banks,r) in cap:
            gap = cap[b+c.banks,r]-t
            min_slack = min(min_slack,gap)
            if gap<=0:
                raise Hazard(f'score b{b} r{r} key{j} prefetch {t}, overwrite {t+gap}, margin {gap}')
    for t,(typ,b,r,j) in exp.items():
        for rr in range(r,r+(c.lanes if typ=='A' else 1)):
            assert t >= cap[b,rr]+4
            if (b+c.banks,rr) in cap:
                if t>=cap[b+c.banks,rr]+3:
                    raise Hazard(f'peak b{b} r{rr} overwritten at {cap[b+c.banks,rr]+3}, needed {t}')
    assert len(exp)*c.lanes==272 and len(sm)==32
    assert len(issued)==256+32*int(c.borrow)
    # Anti-diagonal d accepts product at fire+d, accumulates at fire+d+1.
    for row in rows:
        t = row['t']
        cnt = Counter()
        for d in range(15):
            if t>=d+2 and 'fire' in rows[t-d-2]:
                cnt[rows[t-d-2]['fire'][0]] += 8-abs(7-d)
        for op in 'QVR':
            row['mac_'+op] = cnt[op]
        assert sum(cnt.values())<=64
    assert sum(x['mac_'+op] for x in rows for op in 'QVR')==len(issued)*64
    fire = times['fire']
    done = len(rows)
    slots = {op:[t for t,x,*_ in issued if x==op] for op in 'QVR'}
    def peak(key): return max(x[key] for x in rows)
    summary = dict(lanes=c.lanes,reduce=int(c.borrow),pipe=c.pipe,ii=c.ii,delay=c.delay,banks=c.banks,
        start=fire[0],last_qk=max(slots['Q']),first_pv=min(slots['V']),last_pv=max(slots['V']),
        first_exp=min(times['exp']),last_exp=max(times['exp']),first_sm=min(sm),last_sm=max(sm),
        first_take=times['take'][0],last_take=times['take'][-1],
        first_write=writes[0][0],last_write=writes[-1][0],z35=writes[35][0],done=done,
        frame_II=done,total_host=done+256,frames_s_14ns=1e9/(done*14),host_frames_s_14ns=1e9/((done+256)*14),
        all_mac=len(issued)*64,dense_mac=16384,util=256/done,read=192,write=64,words=2048,bytes=4096,
        overlap=len(set(fire)&(set(times['load'])|set(times['write']))),
        issue_gaps=fire[-1]-fire[0]+1-len(fire),score_margin=min_slack if min_slack<1000 else '',
        credit_peak=peak('reserved'),fifo_peak=peak('filled'),pv0_peak=peak('bank0'),pv1_peak=peak('bank1'),
        buffer_peak=peak('reorder'),red_beats=len(slots['R']),stall_credit=stalls['credit'],
        stall_p=stalls['p_second']+stalls['p_for_sum'],stall_pop=stalls['bank'],
        stall_take=stalls['take_block'])
    return summary,rows
