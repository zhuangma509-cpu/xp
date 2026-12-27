"""Independent event timing for direct and reciprocal-corrected tails.
The 4-reciprocal controller waits until all 8 denominators in a group exist.
The 2-reciprocal case uses two results every 22 clocks; compare to archived RTL.
No physical claims. Inputs are measured Softmax delivery times, not replayed PV times.
"""
from collections import deque
from itertools import permutations
from audit import rows, dump, sample

def strict(arrivals,delay=0):
    out=[]
    for z,a in enumerate(arrivals):
        out.append(max(a+delay,1+out[-1] if out else 1))
    return out

def required(out,old,data):
    table=[]
    for f in (210,241):
        a=[f+2*(32*(z//32)+8*(z%4)+(z//4)%8) for z in range(64)]
        for extra in (0,1):
            w=strict(a,extra)
            hist=[r for r in rows(old/'audit/bounds/order.csv') if int(r['core'])==f+126 and int(r['extra'])==extra]
            for z,r in enumerate(hist):
                end=a[z]+extra+63-z
                count=sum(t<=w[z] for t in a)-z-1
                assert [int(v) for v in r.values()]==[f+126,extra,z,1536+8*z,a[z],w[z],count,end]
                if f==210 and extra==0:
                    assert data[a[z]-1]['incoming']==z and data[a[z]-1]['wr']
                    assert data[w[z]-1]['retire'] and data[w[z]-1]['z']==z
                table.append(dict(f=f,extra=extra,z=z,addr=1536+8*z,ready=a[z],
                                  submit=w[z],slots=count,limit=end,critical=int(end==w[-1])))
            assert len(hist)==64 and w[-1]==f+140+extra
    dump(out/'order.csv',table)
    # Relaxed search over all 8! sequences of paired PV tasks.
    # Give all QKV/P from the outset of PV, unlimited buffers, no SRAM conflicts.
    # This gives the reorder-only route every benefit of the doubt.
    hist={}
    for order in permutations(range(8)):
        a=[0]*64
        for index,job in enumerate(order):
            g,j=divmod(job,4)
            for r in range(8): a[32*g+4*r+j]=210+16*index+2*r
        end=max(t+63-z for z,t in enumerate(a))
        if end not in hist: hist[end]=[0,order]
        hist[end][0]+=1
    assert min(hist)==350 and sum(n for n,_ in hist.values())==40320
    dump(out/'permutations.csv',[dict(end=end,count=n,example=' '.join(map(str,p))) for end,(n,p) in sorted(hist.items())])

def model(soft,shift=0,inv=0,fifo_depth=25):
    # Launch the first legal QK streams with step 32; compare to baseline/old fixed read.
    # All QK pop before the first PV pushes, release 8 reserved slots for each.
    window={(d['sq'],d['sk'],d['sr']):d['cycle']+shift for d in soft if d['sv']}
    group=[1+window[g,1,7] for g in range(2)]
    reciprocal=[0]*16
    controller_free=0
    if inv:
        for g,release in enumerate(group):
            start=max(release,controller_free)
            # next edge launches workers; 21 updates, one edge to transfer,
            # one edge to save row flags, following edge can first consume them.
            for r in range(8): reciprocal[g*8+r]=start+25+22*(r//inv)
            controller_free=reciprocal[8*g+7]-1
    latency=5 if inv else 19
    later={}; fifo=deque()
    banks=[{},{}]; rsv=0; job=0; beat=0; head=0; part=0; idle=0; ib=0; ob=0
    rsmax=0; fmax=0; peaks=[0,0]; last_fire=0; takes=[]; gen=[0]*64; go=[]
    for cycle in range(36+shift,1100):
        # Launch reservation is made against the pre-pop count.
        if job<20:
            if job<4: k=32; tag=4*job; can=True
            else:
                g,j,b=(job-4)//8,((job-4)//2)%4,job%2
                k=8; tag=16+8*g+4*b+j
                vready=(195 if shift else 171+8*j) if b else 163
                can=max(group[g],vready)<=cycle
            if can and (beat or rsv+8<=fifo_depth):
                if beat==0: rsv+=8; go.append(cycle)
                if beat==k-1:
                    for row in range(8):
                        assert cycle+9+row not in later
                        later[cycle+9+row]=(tag,row)
                    job+=1; beat=0
                else: beat+=1
                last_fire=cycle
            elif can: ib+=1
        if fifo:
            tag,row=fifo[0]
            if tag>=16:
                h=32*((tag>>3)&1)+8*(tag&3)+row
                bank=banks[(tag>>2)&1]
                if h%16 in bank: ob+=1
                else:
                    bank[h%16]=(h,cycle)
                    fifo.popleft(); rsv-=1
            else: fifo.popleft(); rsv-=1
        if cycle in later: fifo.append(later.pop(cycle))
        if head<64:
            slot=head%16; g=head//32; r=head%8
            if all(slot in bank and bank[slot][0]==head and bank[slot][1]<cycle for bank in banks):
                if cycle>=reciprocal[g*8+r]:
                    takes.append(cycle)
                    if part:
                        gen[32*g+4*r+(head//8)%4]=cycle+latency
                        for bank in banks: del bank[slot]
                        head+=1
                    part^=1
                else: idle+=1
        fmax=max(fmax,len(fifo)); rsmax=max(rsmax,rsv)
        assert len(fifo)<=rsv<=fifo_depth
        for i,bank in enumerate(banks): peaks[i]=max(peaks[i],len(bank))
        if head==64: break
    assert head==64 and min(gen)>193 and len(go)==20 and len(takes)==128
    assert all(b-a>=2 for a,b in zip(sorted(gen),sorted(gen)[1:]))
    release=strict(gen)
    return dict(shift=shift,reciprocal_units=inv,fifo_depth=fifo_depth,first_issue=go[0],last_issue=last_fire,
        launch_pv=go[4],take0=takes[0],take127=takes[-1],wait_reciprocal=idle,stall_issue=ib,stall_pop=ob,
        peak_fifo=fmax,peak_reserved=rsmax,peak_first=peaks[0],peak_second=peaks[1],
        first=min(gen),blocked_order=max(gen),strict=release[-1],z35=gen[35],
        earliest_inv=' '.join(map(str,reciprocal)) if inv else '',launches=' '.join(map(str,go)))

def timing(out,old,base,pair):
    required(out,old,base)
    samples=rows(old/'ablation/results/sample.csv')
    table=[]
    for name,d in [('sync350',base),('rtl2',pair)]:
        for shift in ([31,0] if name=='sync350' else [0]):
            for units in (0,2,4):
                for depth in ([23,24,25] if units==0 else [25]):
                    record=model(d,shift,units,depth)
                    ref=''
                    if shift:
                        batch,ref=('norm_full',f'l4_inv{units}_early1') if units else ('iv',f'fifo{depth}')
                        row=next(r for r in samples if r['mode']=='base2' and r['batch']==batch and r['config']==ref)
                        for k,c in zip('first_issue last_issue first blocked_order wait_reciprocal stall_issue stall_pop peak_fifo peak_reserved peak_first peak_second'.split(),
                                       'first_tx last_tx first_o cycles inv_wait stall_in stall_out peak_f peak_r peak_a peak_b'.split(),strict=True):
                            assert record[k]==int(row[c]),(name,ref,k,record[k],row[c])
                        ref='old_block_'+ref
                    elif not units and depth==25:
                        assert list(map(int,record['launches'].split()))==sample(d,'launch')
                        assert [record['first'],record['blocked_order'],record['strict']]==[210,336,350]
                        ref='new_strict_probe'
                    table.append(dict(design=name,evidence=ref or 'model_only',**record))
    dump(out/'tails.csv',table)
