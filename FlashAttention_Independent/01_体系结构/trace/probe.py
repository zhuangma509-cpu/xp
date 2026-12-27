"""Read-only RTL probe. Receives a new output directory; optional drop-in Softmax."""
import csv, gzip, hashlib, itertools, os, re, shlex, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
COMMON=ROOT/'FlashAttention_Independent/common'
BASE=COMMON/'baseline/fa350'
sys.path.insert(0,str(COMMON/'golden'))
import reference as ref

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def dump(path,records):
    with path.open('x', newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(records)

def process(args,out,log,wd=None,**env):
    with (out/'commands.log').open('a') as f:
        print('cd',wd or Path.cwd(),'\n',shlex.join(map(str,args)),file=f)
    with (out/log).open('x') as stream:
        cmd=subprocess.run(args,cwd=wd,env={**os.environ,**env},stdout=stream,stderr=subprocess.STDOUT)
    if cmd.returncode:
        raise RuntimeError(f"{cmd.args} exit={cmd.returncode}; {out/log}\n"+'\n'.join((out/log).read_text().splitlines()[-5:]))
    return (out/log).read_text()

def inputs(out,tmp):
    public,meta=ref.public()
    # Full-scale accumulation with an exact one-code difference in the raw QK sums.
    near=np.full((3,16,32),65535,dtype=np.int64)
    near[0,:,0]=1
    near[1,:8,0]=65534
    near[2,:8]=0
    check=near[0]@near[1].T
    assert (check[:,8]-check[:,0]==1).all() and check.min()>2**36
    # Test vectors beyond the public set, independent of any hidden data.
    rng=np.random.default_rng(20261226350)
    directed={"near1":near,"binary":rng.integers(0,2,size=near.shape)*65535,
              "fresh":rng.integers(0,65536,size=near.shape)}
    for x in directed.values():
        assert hashlib.sha256(x.astype(">u2").tobytes()).hexdigest() not in {m['sha'] for m in meta}
    # Interrupt at the last edge, then overwrite the incomplete output with all zero.
    runs=[(0,0,0,0),(2,350,0,0),(1,0,0,0),("near1",0,0,0),("binary",0,0,0),
          (938,0,0,0),(937,0,0,0),("fresh",0,0,0),("near1",0,210,246),
          ("binary",0,248,307),(938,0,336,372),(0,0,36,47),(2,0,0,0)]
    x=np.stack([public[i] if isinstance(i,int) else directed[i] for i,*_ in runs])
    y=ref.integer(x)
    real,target=ref.mathematical(x)
    bases=list(itertools.permutations([0,512,1024,1536]))
    plan=[]
    with (tmp/'plan.txt').open("x") as tf:
        print(len(runs),file=tf)
        for n,(case,cut,lo,hi) in enumerate(runs):
            qa,ka,va,oa=bases[0 if n<3 else (n*7)%24]
            print(qa,ka,va,oa,cut,lo,hi,file=tf)
            words=np.r_[x[n].ravel(),y[n].ravel()]
            (tmp/f'frame{n}.mem').write_text(''.join(f'{v:04x}\n' for v in words))
            plan.append(dict(frame=n,case=case,q=qa,k=ka,v=va,o=oa,abort=cut,inhibit_from=lo,inhibit_to=hi,
                input_sha256_be=hashlib.sha256(x[n].astype('>u2').tobytes()).hexdigest(),
                expected_sha256_be=hashlib.sha256(y[n].astype('>u2').tobytes()).hexdigest()))
    dump(out/'stimuli.csv',plan)
    dump(out/'stress_reference.csv',[dict(case=case,**ref.metrics(y[[n]],real[[n]],target[[n]],[case]))
                                for n,(case,*_) in enumerate(runs) if not isinstance(case,int) and n<8])
    return plan,x,y

FMT="""frame cycle rst_n start allow write en addr bus returned issue ready fire launch finish fire_tag beat
lhs rhs diag push push_tag push_row aligned pop pop_tag pop_row result smgo smtag smcount
exp exp_alpha exp_row exp_q exp_k exp_out dif exp_data p sv sq sk sr alpha dval
take head part ce u_valid u_id merged d2 norm_valid norm wr target incoming bypass store retire z wd
busy_after done_after reserved_after filled_after first_after second_after valid_after""".split()
HEX=set('addr bus lhs rhs diag aligned result dif exp_data p alpha dval merged d2 norm wd first_after second_after valid_after'.split())
def fields(tokens):
    d={}
    for k,v in zip(FMT,tokens,strict=True):
        if k in HEX: d[k]=v
        else: d[k]=int(v) if v.isdigit() else -1
    for j in range(8):
        d[f'a{j}']=((int(d['addr'],16)>>(11*j))&2047) if d["en"]&(1<<j) else -1
    d['mac']=sum(min(i+1,15-i) for i in range(15) if (int(d['diag'],16)>>i)&1)
    for field in ('first','second','valid'):
        d[field+'_count_after']=int(d[field+'_after'],16).bit_count()
    return d

def probe(out,design=BASE):
    if not __debug__ or not sys.dont_write_bytecode: raise SystemExit("Use python3 -B without -O")
    candidate=design.resolve()!=BASE
    with tempfile.TemporaryDirectory() as t:
        tmp=Path(t)
        plan,x,y=inputs(out,tmp)
        sources=[design/name.strip() for name in (design/'synth.f').read_text().splitlines() if name.strip()]
        assert len(sources)==9 and len(set(sources))==9
        sources+=[BASE/'tb/simple_sram_8port.v',HERE/'observe.sv']
        (out/'compiled.sha256').write_text(''.join(f'{digest(p)}  {p}\n' for p in sources))
        flags=['-DOTHER_SM'] if candidate else []
        process(["iverilog","-g2012","-s","observe",*flags,"-o",tmp/"sim",*sources],out,"compile.log",tmp)
        raw=process(["vvp","-N","sim"],out,"observe.log",tmp)
    assert f'PASS {len(plan)} frames including aborts' in raw and not re.search('ERROR:|FATAL:|FAIL:',raw)
    (out/'observe.log.gz').write_bytes(gzip.compress(raw.encode(),mtime=0))
    (out/'observe.log').unlink()
    rows=[]; groups=[[] for p in plan]; stamps=[]
    for line in raw.splitlines():
        if line.startswith("ACCEPT_NEXT"):
            stamps.append(int(line.split('=')[-1]))
        elif line.startswith("C "):
            d=fields(line.split()[1:])
            groups[d["frame"]].append(d)
        elif line.startswith("END "):
            keys='frame cycles first read_words write_words abort ce_stall feed_block pop_block writes_while_inhibited changed'.split()
            summary=dict(zip(keys,map(int,line.split()[1:]),strict=True))
            n=len(rows)
            assert summary['frame']==n and summary['abort']==plan[n]['abort']
            beat=groups[n]
            assert [d['cycle'] for d in beat]==list(range(1,summary['cycles']+1))
            assert all(d['allow']==int(not plan[n]['inhibit_from']<=d['cycle']<=plan[n]['inhibit_to']) for d in beat)
            if not n: dump(out/'beats.csv',beat)
            if not summary['abort']:
                assert len(beat)==350 or plan[n]['inhibit_to']>0
                assert sum(d['mac'] for d in beat)==16384
                assert sum(d['wr'] for d in beat)==64 and sum(d['retire'] for d in beat)==64
                assert sum(d['take'] for d in beat)==128 and sum(d['sv'] for d in beat)==32
            first_issue=min(d['cycle'] for d in beat if d['fire'])
            last_issue=max(d['cycle'] for d in beat if d['fire'])
            rows.append(dict(**summary,first_issue=first_issue,last_issue=last_issue,
                       overlap=sum(d['fire'] and d['en']==255 for d in beat),
                       peak_rsv=max(d['reserved_after'] for d in beat),peak_fifo=max(d['filled_after'] for d in beat),
                       peak_o=max(d['valid_count_after'] for d in beat),edge_ns=stamps[n],
                       delta_start=(stamps[n]-stamps[n-1])//10 if n else 0))
    assert len(rows)==len(plan)==len(stamps) and rows[1]['write_words']==504 and rows[2]['changed']>=504
    assert all(n==0 or row['delta_start']==rows[n-1]['cycles'] for n,row in enumerate(rows))
    dump(out/'pressure.csv',rows)
    return groups,x,y,plan

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('destination',type=Path)
    ap.add_argument('--design',type=Path,default=BASE)
    args=ap.parse_args()
    out=args.destination.resolve()
    out.mkdir(parents=True,exist_ok=False)
    probe(out,args.design.resolve())
    print("PASS independent BASE2 protocol and payload probe",out)
