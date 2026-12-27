"""只读的独立复核。不给模型喂老师波形，不导入三题任一运算或发射函数。"""
from ast import literal_eval
from collections import Counter
import csv
import gzip
from hashlib import sha256
from pathlib import Path
import sys


def rows(p):
    with p.open() as f:
        return list(csv.DictReader(f))


def lanes(n,w,count):
    return [(n >> (w*i)) & ((1<<w)-1) for i in range(count)]


def readback(trace):
    report=rows(trace/'teacher_full/frames.csv')
    raw=gzip.decompress((trace/'teacher_full/rtl_output.mem.gz').read_bytes())
    expected=rows(HOME.parent/'common/baseline/fa350/data/vectors.csv')
    assert len(report)==len(expected)==1200 and len(raw)==1200*512*5
    for i,(v,e) in enumerate(zip(report,expected,strict=True)):
        data=bytes.fromhex(raw[i*2560:i*2560+2560].decode())
        assert v['actual_sha']==e['base2']==sha256(data).hexdigest()
        assert v['input_sha']==e['sha']
        assert tuple(int(v[k]) for k in 'cycles first last reads writes bad_words bad_beats ordered'.split())==(350,210,350,192,64,0,0,1)
    print('PASS 1200 cold teacher readbacks, 614400 words, all addresses checked by watcher; output SHA',sha256(raw).hexdigest())


def times(trace,sm):
    # 实测的 QK 结果与两种硬件最终 P、alpha、D 必须逐行相同，时刻可变。
    both=[]
    for label in ('evidence','pair'):
        tr=rows(trace/label/'beats.csv')
        assert len(tr)==350 and sum(int(e['mac']) for e in tr)==16384
        cap={(int(e['pop_tag'])//4,int(e['pop_row'])):(int(e['cycle']),lanes(int(e['result'],16),37,8))
             for e in tr if e['pop']=='1' and int(e['pop_tag'])<16}
        p={(int(e['sq'])*2+int(e['sk']),int(e['sr'])):(int(e['cycle']),lanes(int(e['p'],16),16,8),
            int(e['alpha'],16),int(e['dval'],16) if e['sk']=='1' else 0) for e in tr if e['sv']=='1'}
        assert len(p)==len(cap)==32
        both.append({k:v[1:] for k,v in p.items()})
        a={int(e['incoming']):int(e['cycle']) for e in tr if e['wr']=='1'}
        assert len(a)==64 and a[35]==322 and max(a.values())==336
        assert max((t+63-z,z) for z,t in a.items())==(350,35)
        writes=[(int(e['cycle']),int(e['z'])) for e in tr if e['retire']=='1']
        slots=0
        for z in range(64):
            nxt=max((a[j]+z-j) for j in range(z+1))
            assert writes[z]==(nxt,z)
            slots=max(slots,sum(t<=nxt for t in a.values())-z-1)
        assert slots==21
        print(f'PASS {label} control, MACs, 64 strict writes, critical z=35 at 322; peak={slots}')
    assert both[0]==both[1]
    # 由两路实际输入元数据解码差值，检查峰值首次可用与末次覆盖，避免仅查末字。
    prefetch,exp,fold,outputs=[],{}, {},{}
    with gzip.open(sm/'rtl2/internal.log.gz','rt') as f:
        for line in f:
            op,index,t,key,*payload=line.split()
            if index!='0':
                break
            t,ident=int(t),int(key,16)
            if op=='S':
                outputs[ident]=(t,[int(a,16) for a in payload])
                continue
            value=int(payload[0],16)
            if op=='F':
                fold[t]=(ident,lanes(value,16,2))
                continue
            assert op=='E' and t not in exp
            b,r,j=(ident>>5)&3,(ident>>2)&7,(ident&3)*2
            is_alpha=ident>>7
            dif=[]
            for i in range(2):
                rr=r+i if is_alpha else r
                ct,score=cap[b,rr]
                m0=max(cap[b&~1,rr][1])
                peak=max(m0,max(score))
                assert t-1>=ct+4
                if b<3:
                    assert t-1<cap[b+1,rr][0]+3
                if is_alpha:
                    assert b&1 and rr<8
                    dif.append(peak-m0)
                else:
                    assert ct<t-2
                    if b<3:
                        prefetch.append(cap[b+1,r][0]-(t-2))
                    dif.append(peak-score[j+i])
            assert lanes(value,37,2)==dif
            exp[t]=ident
    assert min(prefetch)==1 and set(exp)==set(range(82,218)) and len(fold)==136
    for t,ident in exp.items():
        a,(b,r),j=ident>>7,divmod((ident>>2)&31,8),2*(ident&3)
        assert ident==fold[t+4][0]
        want=[p[b,r+i][2] if a else p[b,r][1][j+i] for i in range(2)]
        assert fold[t+4][1]==want
        if not a and j==6:
            assert outputs[b*8+r][0]==p[b,r][0]==t+5
            assert outputs[b*8+r][1][2]==sum(p[b,r][1])
    print('PASS pair teacher ID 0, E=82..217, 136 metadata+diff bundles, 136 fold results, P/alpha/D equal to wide, prefetch margin=1')
    return p


def reduction(sm,p):
    for case in ('borrow2','borrow8','pressure'):
        tr=rows(sm/(case+'.csv'))
        p_available={}
        d_available={}
        launches=[]
        for e in tr:
            t=int(e['t'])
            if e['sm']:
                b,r=literal_eval(e['sm'])
                p_available[b,r]=t
            if e['fire']:
                op,b,j,beat=literal_eval(e['fire'])
                if op in ('V','R'):
                    assert all(p_available[b,i]<t for i in range(8))
                    if not beat:
                        launches.append((t,op,b,j))
            if e['pop']:
                op,b,j,r=literal_eval(e['pop'])
                if op=='R':
                    d_available[b,r]=t
            if e['take']:
                h,part=literal_eval(e['take'])
                g,r=h//32,h%8
                assert d_available[2*g,r]<d_available[2*g+1,r]<t
        assert len(launches)==20
        assert sum(int(q['mac_R']) for q in tr)==2048
        assert sum(int(q['mac_V'])+int(q['mac_Q']) for q in tr)==16384
        assert len(tr)==(411 if case=='pressure' else 382)
        print('PASS',case,'R launch times',[t for t,op,b,j in launches if op=='R'],'done',len(tr))
    tests=rows(sm/'wave/tests.csv')
    total=reductions=useful=0
    with gzip.open(sm/'wave/wave.txt.gz','rt') as f:
        target=int(next(f))
        for test in tests:
            sums=[[0]*8 for _ in range(4)]
            beat=Counter()
            for t in range(1,int(test['edges'])+1):
                fields=next(f).split()
                assert int(fields[0])==t
                total+=1
                tag=int(fields[2],16)
                if fields[6]=='1' and tag&32:
                    b=(tag>>2)&3
                    assert tag&16 and int(fields[4],16)==1
                    values=lanes(int(fields[3],16),16,8)
                    if test['id']=='0':
                        assert values==[p[b,i][1][beat[b]] for i in range(8)]
                    for i,v in enumerate(values):
                        sums[b][i]+=v
                    useful+=8
                    beat[b]+=1
                tag2=int(fields[11],16)
                if fields[8]=='1' and tag2&32:
                    b=(tag2>>2)&3
                    r=int(fields[12])
                    assert beat[b]==8 and int(fields[13],16)==sums[b][r] and sums[b][r]<(1<<19)
                    reductions+=1
            assert list(beat.values())==[8]*4
        assert not f.read().strip()
    assert total==target==19975 and reductions==51*32 and useful==51*256
    assert f'WAVE frames=51 beats=14688 reduced_rows={reductions} edges={total}' in (sm/'wave/sim.log').read_text()
    print(f'PASS decoded wave records edges={total}, 51 tests, column0 sums={reductions}, columns1..7 zero, active one-products={useful}')


def bounds(trace):
    # 每个 PV 对第 r 行到达再加写完余量多出 −2r，最紧一定是 r=0。
    # 采用子集 DP，不枚举 8! 次序。每个状态按可能的最终下界分桶。
    states=[Counter() for _ in range(256)]
    states[0][0]=1
    for mask in range(255):
        for b in range(8):
            if mask>>b & 1:
                continue
            z=32*(b//4)+b%4
            limit=210+16*mask.bit_count()+63-z
            for val,count in states[mask].items():
                states[mask|(1<<b)][max(val,limit)]+=count
    dist=states[-1]
    observed={int(r['end']):int(r['count']) for r in rows(trace/'analysis/permutations.csv')}
    assert dist==observed and sum(dist.values())==40320 and min(dist)==350 and dist[350]==1080
    raw=rows(HOME.parents[1]/'work/nz/fa_verify/ablation/results/sample.csv')
    f={r['config']:int(r['cycles']) for r in raw if r['mode']=='base2' and r['batch'] in ('main','str_full')}
    extra=f['f0p0g14']-f['f1p1g0']-sum(f['f0p0g14']-f[k] for k in ['f1p0g14','f0p1g14','f0p0g0'])
    assert extra==52 and f['q']+f['v']-f['qv']-f['earlyoff']==23
    print('PASS subset DP, complete 40320-order distribution, min=350, optimum orders=1080; historical interactions 52 and 23')
    policy=next(r for r in rows(trace/'analysis/policy18.csv') if r['mode']=='lut' and r['group']=='all')
    assert int(policy['worst_id'])==937 and int(policy['slowest'])==376
    print('PASS recorded policy 18 LUT worst case 937/376')


def stress(trace,sm):
    data=rows(sm/'grants/observed.csv')
    assert len(data)==849
    single=[r for r in data if r['case']=='single']
    bad=[int(r['lo']) for r in single if int(r['word_errors'])]
    assert bad==list(range(66,98))
    for design,n,case in [('fixed',32,'single'),('fixed',13,'burst'),('fixed',27,'random'),('gate',0,'random'),('base',0,'random')]:
        assert sum(int(r['word_errors'])>0 for r in data if r['design']==design and r['case']==case)==n
    wrong=next(r for r in single if r['lo']=='90' and r['design']=='fixed')
    assert (wrong['word_errors'],wrong['actual'],wrong['expected'],wrong['first_bad'])==('30','01f4','01f0','211')
    outcomes=rows(trace/'grant/summary.csv')
    assert len(outcomes)==18
    assert all(int(r['exit'])==int(r['design']!='base') for r in outcomes)
    assert 'expect=01f0 got=01f4' in next(r['error'] for r in outcomes if r['design']=='pair_noassert')
    print('PASS fixed-sequence negative tests: 32 single inhibits 66..97, 13 bursts, 27 random failures. At cycle 90 deny: first bad t=211, 30 words.')


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('不要用 -O')
    HOME=Path(__file__).resolve().parents[1]
    root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HOME
    trace=root/'trace'
    sm=root/'softmax'
    if root==HOME:
        sm=sm/'evidence'
    readback(trace)
    weights=times(trace,sm)
    reduction(sm,weights)
    bounds(trace)
    stress(trace,sm)
    print('PASS independent Q1 and Q3 review')
