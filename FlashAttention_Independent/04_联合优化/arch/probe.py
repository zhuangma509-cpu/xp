"""Recompute timing, array operands and values from external input and integer reference.
The external bus and reset tests are inherited unmodified from 01/trace/observe.sv.
"""
import argparse,csv,gzip,hashlib,itertools,json,re,sys,subprocess,tempfile,shutil
from collections import defaultdict
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]; BASE=ROOT/'common/baseline/fa350'
sys.path.insert(0,str(HERE.parent/'numeric'))
import model
sys.path.insert(0,str(BASE))
import integer

def select_row(layout, row):
    # Return the query within a four-query subgroup and which V stream.
    if layout=='middle': return (row//4)*2+row%2,int(2<=row<=5)
    if layout=='pair': return (row//4)*2+row%2,(row//2)%2
    if layout=='half': return row%4,row//4
    raise ValueError(layout)

def query_slice(layout,g,j,r):
    if g==0 or layout=='base': return 8*g+r,j
    q,v=select_row(layout,r)
    return 8+4*(j//2)+q,(j%2)*2+v

def order(layout,natural):
    for g,j in itertools.product(range(2),range(4)):
        pick=range(8)
        if g and not natural:
            if layout=='middle': pick=[0,2,1,3,6,4,7,5]
            if layout=='pair': pick=[0,2,1,3,4,6,5,7]
            if layout=='half': pick=[0,1,4,5,2,6,3,7]
        for r in pick:
            q,v=query_slice(layout,g,j,r)
            yield 4*q+v

def time_model(layout,first,natural=False):
    prod={z:first+2*h for h,z in enumerate(order(layout,natural))}
    prev=193;writes={}
    for z in range(64):
        prev=max(prod[z],prev+1)
        writes[z]=prev
    return prod,writes

def pack(arr,bits=16):
    return sum(int(x)<<(bits*i) for i,x in enumerate(arr))

def bench(design,depth):
    raw=(design/'rtl/direct4.sv').read_text()
    t=(HERE/'monitor.sv').read_text()
    t=t.replace('LASTIDX',str(depth+1))
    for marker,key in [('HITQ','hit_q'),('HITK','hit_k'),('PVHIT','pv_match')]:
        t=t.replace(marker,'`C.'+key if key in raw else '0')
    t=t.replace('ODD','(`C.split ? `C.rhs_odd : 0)' if 'rhs_odd' in raw else '0')
    t=t.replace('COEFFICIENT','if(`C.coef_write) $display("D %0d %h %h",cy,`C.coef_row,`C.coef_payload);' if 'coef_write' in raw else '')
    old=(ROOT/'01_体系结构/trace/observe.sv').read_text()
    return old[:old.index(' task capture;')]+t+old[old.index(' endtask')+8:]

def check(raw,x,mode,drop,layout,depth,first,natural,tick0,wave,pv,recip):
    a={k:v[0] for k,v in model.evaluate(x[None],mode,drop).items()}
    if mode=='base2' and not drop:
        frozen=integer.evaluate(x[None],'base2')
        for key,orig in [('out','out'),('d','D'),('u0','U1'),('u1','U2'),('a','A')]:
            assert np.array_equal(a[key],frozen[orig][0]),key
    Q,K,V=x
    prod,writes=time_model(layout,first,natural)
    e=defaultdict(list)
    for line in raw:
        kind,t,*values=line.split()
        e[kind].append((int(t),*[int(v,16) for v in values]))
    assert len(e['I'])==256 and len(e['R'])==160 and len(e['P'])==32
    assert [len(e[key]) for key in 'TUNAW']==[128,128,128,64,64]
    assert len(e['D'])==(16 if recip else 0)
    # Advance the 64 independent MAC activity bits using the anti-diagonal valid bus.
    assert sum(sum((m>>(i+j))&1 for i in range(8) for j in range(8)) for _,m,*_ in e['M'])==16384
    q_hits=pv_hits=0
    for idx,(t,tag,beat,lhs,rhs,odd,hitq,hitk) in enumerate(e['I']):
        if idx<128:
            job,b=divmod(idx,32);g,k=divmod(job,2)
            assert (t,tag,beat)==(tick0+idx,job*4,b)
            assert lhs==pack(Q[8*g:8*g+8,b]) and rhs==pack(K[8*k:8*k+8,b]),(t,idx)
            assert (hitq,hitk)==(int(tick0==35 and job==2),int(tick0==35 and job<2))
            q_hits+=hitq+hitk
        else:
            job,b=divmod(idx-128,8);g,p=divmod(job,8);j,k=divmod(p,2)
            assert (t,tag,beat)==(tick0+idx,16+8*g+4*k+j,b)
            cols=[query_slice(layout,g,j,r) for r in range(8)]
            assert lhs==pack([a['p'][q,8*k+b] for q,_ in cols]),(t,idx)
            v=cols[0][1]
            assert rhs==pack(V[k*8+b,v*8:v*8+8])
            if layout!='base' and g: assert odd==pack(V[k*8+b,v*8+8:v*8+16])
    live=[{},{}];states={t:(f,s) for t,_,_,_,f,s,_ in e['M']}
    pop={}; sm={}
    for i,(t,tag,r,word,slot) in enumerate(e['R']):
        if i<32:
            job,row=divmod(i,8);g,k=divmod(job,2)
            assert (tag,r)==(job*4,row)
            assert t==tick0+job*32+41+row-wave
            assert word==pack(a['score'][8*g+row,8*k:8*k+8],37)
        else:
            job,row=divmod(i-32,8);g,part=divmod(job,8);j,k=divmod(part,2)
            assert (t,tag,r)==(tick0+128+job*8+17+row-wave,16+8*g+4*k+j,row)
            q,v=query_slice(layout,g,j,row)
            assert word==pack(a['u'+str(k)][q,8*v:8*v+8],37)
            assert slot==8*(j%2)+row
            assert (states[t][k]>>slot)&1==0
            pop[t]=(k,slot,q*4+v)
    for i,(t,g,k,r,p,alpha,total,d) in enumerate(e['P']):
        assert (g,k,r)==(i//16,(i//8)%2,i%8)
        q=8*g+r
        assert p==pack(a['p'][q,8*k:8*k+8])
        assert total==a['d'+str(k)][q,0]
        assert (alpha,d)==((a['a'][q,0],a['d'][q,0]) if k else (0,0))
        if k: sm[q]=t
    coeff={}
    for t,q,c in e['D']:
        d=int(a['d'][q,0]);s=21-d.bit_length()
        assert c==(s<<17)+min(131071,2**37//(d<<s))
        assert t-sm[q] in (10,11)
        coeff[q]=t
    agenda={t:v for t,*v in e['T']}
    for t in sorted(states):
        assert states[t]==tuple(sum(1<<idx for idx in bank) for bank in live),(t,states[t],live)
        if t in pop:
            k,slot,z=pop[t]
            assert slot not in live[k];live[k][slot]=z
        if t in agenda:
            h,part,slot,match=agenda[t];z=4*(8*(h//32)+h%8)+(h//8)%4
            assert live[0][slot]==live[1][slot]==z
            assert match==int(t in pop and pop[t]==(1,slot,z))
            if part:
                for bank in live: del bank[slot]
    assert not live[0] and not live[1]
    slack=1000;cs=1000
    for i,((t,h,part,slot,match),(tu,iu,merged,d),(tn,ident,norm)) in enumerate(zip(e['T'],e['U'],e['N'],strict=True)):
        q=8*(h//32)+h%8;v=(h//8)%4;z=q*4+v;b=v*8+part*4
        assert (t,part,tu,tn)==(first-4-depth+i,i%2,t+2,t+2+depth)
        assert (prod[z],iu,ident)==(first+2*(i//2),h*8+part,h*8+part)
        assert d==a['d'][q,0]
        assert merged==pack(a['n'][q,b:b+4]//2,35)
        assert norm==pack(a['out'][q,b:b+4])
        pv_hits+=match
        slack=min(slack,t-sm[q]-1)
        if recip:cs=min(cs,t-coeff[q]-1)
    assert bool(pv_hits)==bool(pv)
    for t,z,data,bypass in e['A']:
        assert t==prod[z] and data==pack(a['out'].reshape(64,8)[z])
        assert bypass==(writes[z]==t)
    for i,(t,z,data) in enumerate(e['W']):
        assert (i,t)==(z,writes[z]) and data==pack(a['out'].reshape(64,8)[z])
    return dict(first_issue=tick0,last_issue=tick0+255,take=e['T'][0][0],last_take=e['T'][-1][0],
                q_bypass=q_hits,pv_bypass=pv_hits,den_slack=slack,coef_slack=cs if recip else '-',
                first=first,z35=prod[35],last_prod=first+126,done=writes[63],
                reserved=max(i[2] for i in e['M']),filled=max(i[3] for i in e['M']),
                bank0=max(i[4].bit_count() for i in e['M']),bank1=max(i[5].bit_count() for i in e['M']),
                reorder=max(i[6].bit_count() for i in e['M']),bypass=sum(i[-1] for i in e['A']))

def probe(design,dest,layout='base',mode='base2',drop=0,depth=16,q=False,pv=False,wave=False,
          natural=False,recip=False,ids=(0,2,568,938,1072,1204,1230,1231),fault=None):
    design=Path(design).resolve();dest=Path(dest).resolve()
    dest.mkdir(parents=True,exist_ok=False)
    x=np.concatenate([model.ref.public()[0],model.stress()])[list(ids)]
    y=model.integer(x,mode,drop)
    benchcode=bench(design,depth)
    (dest/'observe.sv').write_text(benchcode)
    first=210+depth-16-int(q)-int(pv)-int(wave)
    work=dest/'runs';work.mkdir()
    paths=[design/f for f in (design/'synth.f').read_text().splitlines()]
    inputs=paths+[BASE/'tb/simple_sram_8port.v',dest/'observe.sv']
    cmd=['iverilog','-g2012','-s','observe','-o','run.vvp',*map(str,inputs)]
    (dest/'sha256').write_text(''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+str(f)+'\n' for f in inputs))
    result=subprocess.run(cmd,cwd=work,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (dest/'compile.log').write_text(' '.join(cmd)+'\n'+result.stdout)
    result.check_returncode()
    maps=list(itertools.permutations([0,512,1024,1536]));plan=[]
    for i,(xx,yy) in enumerate(zip(x,y,strict=True)):
        plan.append(' '.join(map(str,(*maps[(5*i)%24],0,*(fault if fault else (0,0))))))
        frame=np.concatenate([xx.reshape(-1),yy.reshape(-1)])
        (work/f'frame{i}.mem').write_text(''.join(f'{j:04x}\n' for j in frame))
    (dest/'plan.txt').write_text(str(len(plan))+'\n'+'\n'.join(plan)+'\n')
    shutil.copyfile(dest/'plan.txt',work/'plan.txt')
    r=subprocess.run(['vvp','-N','run.vvp'],cwd=work,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=180)
    (dest/'events.log.gz').write_bytes(gzip.compress(r.stdout.encode(),compresslevel=2,mtime=0))
    shutil.rmtree(work)
    if r.returncode or any(a in r.stdout for a in ('FATAL','ERROR','FAIL')):
        print(r.stdout[-800:]); raise RuntimeError('monitor error')
    assert f'PASS {len(ids)} frames including aborts' in r.stdout
    if fault:
        return [s for s in r.stdout.splitlines() if s.startswith('END ')]
    records=[];raw=[]
    for line in r.stdout.splitlines():
        if line.startswith('ACCEPT_NEXT'): raw=[]
        elif line.startswith('END '):
            idx=len(records)
            stats=check(raw,x[idx],mode,drop,layout,depth,first,natural,35 if q else 36,wave,pv,recip)
            assert int(line.split()[2])==stats['done']
            records.append(dict(id=ids[idx],**stats))
        else: raw.append(line)
    assert len(records)==len(ids)
    with (dest/'audit.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=records[0]);w.writeheader();w.writerows(records)
    print(design.name,'PASS',len(ids),records[0],flush=True)
    return records[0]

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('design');p.add_argument('dest')
    p.add_argument('--layout',default='base');p.add_argument('--mode',default='base2')
    p.add_argument('--drop',type=int,default=0);p.add_argument('--depth',type=int,default=16)
    for name in ['q','pv','wave','natural','recip']:p.add_argument('--'+name,action='store_true')
    p.add_argument('--ids',type=lambda s:list(map(int,s.split(','))),default=(0,2,568,938,1072,1204,1230,1231))
    probe(**vars(p.parse_args()))
