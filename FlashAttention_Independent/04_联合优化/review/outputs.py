"""Certify mathematical target codes for the 1,233 canonical frames.
Reconstruct Q,K,V from active SRAM messages, without loading project models.
"""
from collections import Counter
import gzip, hashlib, json, re
from proof import R,H,interval,mul,powers,rne
from products import pred,lanes

ncase=1233
digest=lambda raw:hashlib.sha256(raw).hexdigest()
def canonical():
    # Canonical inputs are reconstructed by their observed addresses, not
    # by assuming a specific physical read ordering.
    c=R/'eco'
    seen={}
    for sh in sorted((c/'full').glob('s[0-9][0-9]')):
        rows=[list(map(int,r.split())) for r in (sh/'plan.txt').read_text().splitlines()]
        it=iter(gzip.open(sh/'bus.log.gz','rb'))
        for u,(idx,*row) in enumerate(rows):
            if len(seen)==ncase:break
            assert idx==len(seen) and row[4]==0
            base=row[:4]
            assert sorted(base)==[0,512,1024,1536]
            logical=[base.index(512*b)*512 for b in range(4)]
            mem=[-1]*2048
            last=0
            for i in range(256):
                uid,cyc,reset,wr,addr,word=next(it).split()
                addr=int(addr,16);word=int(word,16)
                assert int(uid)==u and int(reset)==0 and int(wr)==(i>=192)
                assert int(cyc)>last
                if i<192:assert int(cyc)==2+i
                last=int(cyc)
                for p in range(8):
                    a=addr&2047;addr>>=11
                    z=logical[a>>9]+(a&511)
                    assert mem[z]==-1 and (z<1536 if i<192 else z==1536+(i-192)*8+p)
                    mem[z]=word&65535;word>>=16
            assert last==325 and min(mem)>=0
            seen[idx]=mem
    assert len(seen)==ncase
    return list(seen.values())

# Ratios below exp(-128) are smaller than 1/S. For larger gaps with
# leading-cancelled coefficients we shift the remaining exponents first.
while len(powers)<23:powers.append(mul(powers[-1],powers[-1]))
def box(gap):
    return (0,1) if gap>=128*H else interval(gap)
def exact_target(inp,counts):
    q,k,v=(inp[i:i+512] for i in [0,512,1024])
    vs=[v[i::32] for i in range(32)]
    target=[];uniform=[]
    for i in range(16):
        scores=[sum(q[i*32+r]*k[j*32+r] for r in range(32)) for j in range(16)]
        gaps=[max(scores)-s for s in scores]
        uniform.extend([not max(gaps)]*32)
        weights=[box(g) for g in gaps]
        lo,hi=zip(*weights);dl,dh=sum(lo),sum(hi)
        for col in vs:
            y0=rne(sum(a*b for a,b in zip(lo,col)),dh)
            y1=rne(sum(a*b for a,b in zip(hi,col)),dl)
            assert 0<=y0<=y1<=y0+1
            if y0==y1:
                counts['direct']+=1; target.append(y0);continue
            # Determine the sign relative to y0+1/2 exactly. Remove equal-gap
            # cancellations symbolically, including arbitrarily suppressed tails.
            cf=Counter()
            for g,val in zip(gaps,col):cf[g]+=2*val-2*y0-1
            cf={g:a for g,a in cf.items() if a}
            if not cf:
                counts['ties']+=1;target.append(y0+(y0%2));continue
            anchor=min(cf)
            bounds=[sum(a*box(g-anchor)[j^(a<0)] for g,a in cf.items()) for j in (0,1)]
            assert bounds[0]>0 or bounds[1]<0,(bounds,gaps,col)
            counts['tail_resolved']+=1;target.append(y0+int(bounds[0]>0))
    return target,uniform

def raw(vals):
    import array,sys
    q=array.array('H',vals)
    if sys.byteorder=='little':q.byteswap()
    return q.tobytes()

def summarize(ds,ys,target,mask):
    a,b=ds[0]*512,ds[1]*512
    result={}
    err={k:[x-z for x,z in zip(v[a:b],target[a:b])] for k,v in ys.items()}
    for k,e in err.items():
        diff=[abs(t) for t in e]
        result[k]=dict(code_mae=sum(diff)/len(diff),max=max(diff),nonzero=sum(t!=0 for t in e),
                       bias=sum(e)/len(diff),same_score_nonzero=sum(t!=0 and m for t,m in zip(e,mask[a:b])),
                       hash=digest(raw(ys[k][a:b])))
    for k in ['wide','wide_eq']:
        rel=Counter()
        for e,f in zip(err[k],err['base2']):
            rel['worse' if abs(e)>abs(f) else 'better' if abs(e)<abs(f) else 'equal']+=1
        result[k]['against_base2']=dict(rel)
    result['same_score_words']=sum(mask[a:b])
    result['target_sha']=digest(raw(target[a:b]))
    return result

def compare(ys,in_hash):
    checked={}
    for f in sorted(R.glob('*/full/pass.json')):
        c=f.parent.parent;j=json.loads(f.read_text());mode=j['mode']
        if mode not in ys:continue
        expected=raw(ys[mode])
        got=bytearray();n,cut=0,0
        for sh in sorted(f.parent.glob('s[0-9][0-9]')):
            data=(sh/'actual.u16be').read_bytes()
            off=0
            for row in (sh/'plan.txt').read_text().splitlines():
                idx,*rest=map(int,row.split())
                if rest[4]:cut+=1;continue
                assert data[off:off+1024]==expected[1024*idx:1024*(idx+1)],(c.name,idx)
                if n<ncase:
                    assert idx==n;got+=data[off:off+1024]
                n+=1;off+=1024
            assert off==len(data)
        assert n==j['complete'] and cut==j['cut'] and got==expected
        teacher=None
        if (c/'teacher/pass.json').exists():
            assert (c/'teacher/actual.u16be').read_bytes()==expected
            logs=gzip.decompress((c/'teacher/cold.log.gz').read_bytes()).decode()
            trace=re.findall(r'(?m)^FRAME (\d+) INPUT (\w+)$',logs)
            assert len(trace)==ncase and all((int(i),s)==(j,h) for j,((i,s),h) in enumerate(zip(trace,in_hash)))
            assert logs.count('PASS: all 512 output words match golden')==ncase
            teacher=ncase
        checked[c.name]=dict(mode=mode,pass_frames=n,skipped_aborted=cut,raw_teacher_checked=teacher)
    # Newly generated two-lane numeric runs in phase two.
    for group in ['legacy','full']:
        for base in sorted((R.parent/'numeric/results'/group).glob('*/check')):
            mode=base.parent.name
            if mode not in ys:continue
            n=cut=0;expected=raw(ys[mode])
            for sh in sorted(base.glob('public_*'))+[base/'stress',base/'protocol']:
                data=(sh/'actual.u16be').read_bytes()
                off=0
                for line in (sh/'plan.txt').read_text().splitlines():
                    idx,*row=map(int,line.split())
                    if row[4]:cut+=1;continue
                    if n<1232:assert idx==n
                    assert data[off:off+1024]==expected[1024*idx:1024*(idx+1)],(base,idx)
                    n+=1;off+=1024
                assert off==len(data)
            assert n==1354 and cut==86
            checked['numeric/'+mode]=dict(mode=mode,pass_frames=n,skipped_aborted=cut)
    # Physical-optimization agent's extra reset cases, new phase-two records only.
    ph=R.parent/'physical/full'
    entries=[list(map(int,l.split())) for l in (ph/'plan.txt').read_text().splitlines()]
    ids=[r[0] for r in entries if not r[5]]
    assert ids[:1233]==list(range(1233)) and len(ids)==1363 and len(entries)==1457
    expected=raw(ys['base2'])
    for summary in sorted(ph.glob('*/summary.txt')):
        folder=summary.parent
        got=bytes.fromhex(gzip.decompress((folder/'actual.mem.gz').read_bytes()).decode())
        assert got==b''.join(expected[1024*u:1024*(u+1)] for u in ids)
        checked['physical/'+folder.name]=dict(mode='base2',pass_frames=len(ids),skipped_aborted=len(entries)-len(ids))
    return checked

def study():
    cases=canonical()
    counts=Counter();ys={k:[] for k in [*lanes,'wide_eq']}
    target=[];mask=[];in_hash=[]
    for i,z in enumerate(cases):
        inp=z[:1536];in_hash.append(digest(raw(inp)))
        t,m=exact_target(inp,counts)
        target.extend(t);mask.extend(m)
        w=pred(inp,'wide')[0]
        assert w==z[1536:]
        ys['wide'].extend(w)
        for mode in lanes:
            if mode!='wide':ys[mode].extend(pred(inp,mode)[0])
        ys['wide_eq'].extend(a if flag else y for flag,a,y in zip(m,t,w))
    return dict(counts=counts,unique_public=len(set(in_hash[:1200])),
                public=summarize([0,1200],ys,target,mask),stress=summarize([1200,1232],ys,target,mask),
                unequal=summarize([1232,1233],ys,target,mask),checks=compare(ys,in_hash))
def refresh(cache):
    # Recheck later RTL against the byte digests in a previous complete math run.
    # Run without --refresh to regenerate the integer and mathematical results.
    import array,sys
    y={}
    cases=canonical()
    for f in sorted(R.glob('*/full/pass.json')):
        mode=json.loads(f.read_text())['mode']
        if mode in y or mode not in cache['public']:continue
        stored=b''.join(p.read_bytes() for p in sorted(f.parent.glob('s[0-9][0-9]/actual.u16be')))[:ncase*1024]
        assert len(stored)==ncase*1024
        for label,i,j in [('public',0,1200),('stress',1200,1232),('unequal',1232,1233)]:
            assert digest(stored[1024*i:1024*j])==cache[label][mode]['hash']
        a=array.array('H');a.frombytes(stored)
        if sys.byteorder=='little':a.byteswap()
        y[mode]=a
    added=compare(y,[digest(raw(z[:1536])) for z in cases])
    cache['checks'].update(added)
    return cache
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--refresh',type=argparse.FileType('r'))
    opt=parser.parse_args()
    result=refresh(json.load(opt.refresh)) if opt.refresh else study()
    print(json.dumps(result,indent=2))
