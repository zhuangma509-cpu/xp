"""Only reads development evidence. Run with project Python, -B, under 04."""
from pathlib import Path as P
import csv,gzip,hashlib,json,re,sys
import numpy as np
from decimal import Decimal as D, localcontext
sys.path.insert(0,str(P('numeric').resolve()))
import model

def rows(p):
    with P(p).open() as f:return list(csv.DictReader(f))
def sha(p):return hashlib.sha256(P(p).read_bytes()).hexdigest()
def text(p):return P(p).read_text()
def timing(p):
    t=text(P(p)/'route_timing.rpt').split('WNS(ns)',1)[1].splitlines()
    return [float(i) for i in t[2].split()]
def src(p):
    names=text(p/'synth.f').split()
    assert len(names)==9
    return hashlib.sha256(b''.join(bytes.fromhex(sha(p/n)) for n in names)).hexdigest()

def physical():
    matched=[]
    for r in rows('recheck/impl/impl.csv'):
        p=P(r['dcp_dir']);d=p/'reopen';t=timing(d)
        assert [float(r[k]) for k in 'WNS TNS setup_bad setup_count WHS THS hold_bad hold_count WPWS TPWS width_bad width_count'.split()]==t, p
        assert all(t[i]>=0 for i in (0,4,8))==(r['STA']=='PASS')
        u=text(d/'route_util.rpt')
        for k,title in zip(['LUT','FF','DSP','Slice'],['Slice LUTs','Slice Registers','DSPs','Slice']):
            assert int(re.search(r'\|\s*'+title+r'\s*\|\s*(\d+)',u)[1])==int(r[k]), (p,k)
        x=text(d/'active.xdc')
        assert float(re.findall(r'create_clock -period ([\d.]+)',x)[-1])==float(r['ns'])
        assert src(p.parent/'design' if r['scope']=='core' else p)==r['nine'],p
        if r['ns']=='11.5':
            assert sha(p/'result.dcp')==r['result_dcp']
            print(r['candidate'],r['scope'],r['ns'],t[0],t[4],r['LUT'],r['FF'],r['DSP'],r['Slice'])
        matched.append(r['STA'])
    print('phys',len(matched),matched.count('PASS'),'pass')
    for r in rows('recheck/impl/faults.csv'):
        p=P(r['path']);t=timing(p)
        assert [t[i] for i in (0,4,2)]==[float(r[k]) for k in ('WNS','WHS','setup_bad')]
        assert not (p.parent/'result.dcp').exists() and r['method'] in text(r['log'])
    print('faults validated',timing('recheck/impl/alt/shell307/reopen')[:5])
    for s in range(2):
        log=text(f'recheck/impl/guard6Overlap115/impl/smoke{s}.log')
        assert f'PASS frames=5 II={2048+s} total={10562+5*s} writes=7680 reads=2560 PS=11500 C=323 STRICT={s}' in log
        assert all(int(b)==1537+int(a)*(2048+s)==int(c)-322 for a,b,c in re.findall(r'FRAME (\d+) load=\d+ start=(\d+) finish=(\d+)',log))
    print('guard6 overlap 11500ps 2048/2049')

def times():
    assert min((max(139+m,171-m)+149,m) for m in range(1,33))==(304,16)
    for k,c in [('fast',304),('guard',307),('exact',304)]:
        events=rows(f'recheck/split/timing/{k}/trace.csv')
        def at(col,value='1'):return [int(x['c']) for x in events if x[col]==value]
        assert at('read')==list(range(2,194)) and at('qk')==list(range(19,147)) and at('pv')==list(range(147,275))
        assert sum(int(x['mac']) for x in events)==16384
        assert [at('sm',str(i))[0] for i in (7,15,23,31)]==[133,154,170,188]
        assert at('offer')==list(range(c-126,c+1,2))
        assert len(at('retire'))==64 and min(at('retire'))==194 and max(at('retire'))==c
    vals=[]
    for r in rows('recheck/overlap/check/metrics.csv'):
        if int(r['strict']):continue
        c=int(r['C'])
        js=[x for x in rows('recheck/overlap/check/deadlines.csv') if x['key']==r['key']]
        assert len(js)==64 and int(r['prefix'])==513-c
        for b in range(c):
            for x in js:
                k=8*int(x['j'])+8-(513-c+b)
                vals.append(int(x['replaced'])-(k+b if k>0 else 0))
    d,u=65536,32768
    shift=20-(d.bit_length()-1)
    recip=min(131071,(1<<37)//(d<<shift))
    q0=(u*recip)>>(36-shift)
    assert q0==0 and 2*u==d and 0<2*u*(1<<(36-shift))-d*u*recip<d*(1<<(36-shift))
    print('schedule verified 304/307, deadlines',len(vals),'min',min(vals))
    assert min(vals)==1

def width_model():
    """Analytical counterexample to an unconditional claim, no 8-lane RTL.
    Keep the measured PV returns, paired slot map, 6-edge tail, and one in-order
    external packet per edge, with first allowed write on 194. Assume one matching
    PV1 return can bypass on its arrival edge at the chosen width.
    """
    trace=rows('recheck/split/timing/fast/trace.csv')
    raw=[int(r['c']) for r in trace if r['raw_pv']=='1']
    assert raw==list(range(163,291))
    for width in (4,8):
        offer={};events={};slots=[{},{}]; last=0
        for h in range(64):
            s,i=divmod(h,8)
            row=i if s<4 else (0,2,1,3,4,6,5,7)[i]
            z=4*i+s if s<4 else 32+16*((s-4)//2)+4*(i//2)+2*(s%2)+i%2
            slot=8*(s%2)+row
            first,second=[raw[16*s+8*j+row] for j in (0,1)]
            take=max(last+1,first+1,second)
            last=take+8//width-1
            for n,t in enumerate((first,second)):
                assert slots[n].get(slot,0)<t
                slots[n][slot]=last
            assert z not in offer and last+6 not in events
            offer[z]=last+6; events[last+6]=z
        # Prevent reuse of a folded slot even on another packet's retirement.
        head=peak=0;pending=set();written=[]
        for c in range(1,370):
            packet=events.get(c)
            if packet is not None:
                assert packet^32 not in pending
                pending.add(packet)
            if c>=194 and head in pending:
                pending.remove(head);head+=1;written.append(c)
            peak=max(peak,len(pending))
        assert head==64 and not pending
        bound,z=max((offer[i]+63-i,i) for i in range(64))
        assert written[-1]==bound==(304 if width==4 else 303)
        if width==4:
            assert written==[int(r['c']) for r in trace if r['retire']=='1']
            assert sorted(events)==[int(r['c']) for r in trace if r['offer']=='1']
        print('event model only',width,'lanes, last offer',max(events),'critical packet',z,'at',offer[z],'final write',bound,'peak',peak)

def numeric():
    q,meta=model.ref.public()
    assert len({r['sha'] for r in meta})==1198
    real,target=model.ref.mathematical(q)
    actual={}
    teacher=P('../../大作业材料整合/code').resolve()
    checks=json.loads(text('recheck/direct3/direct/source.json'))
    assert all(sha(teacher/f)==v for f,v in checks['teacher'].items())
    for k,c in [('fast',304),('guard',307),('guard309',309),('exact',304),('guard6',323),('slim',337),('rapid',320)]:
        extra=k in {'guard6','slim','rapid'}
        p=P('recheck/direct3/direct' if extra else 'recheck/review/direct')/k
        d=P('results' if extra else 'recheck/impl/g309' if k=='guard309' else 'recheck/split')/k/'design'
        data=p.with_suffix('.u16be').read_bytes()
        j=json.loads(text(p.with_suffix('.json')))
        cmd=text(p.with_suffix('.compile')).splitlines()[0].split()
        assert cmd[:5]==['iverilog','-g2012','-s','tb_flash_attention','-o']
        files=[d.resolve()/name for name in text(d/'synth.f').split()]
        assert len(files)==9 and list(map(P,cmd[6:]))==files+[teacher/'rtl/simple_sram_8port.v',teacher/'tb/tb_flash_attention.v']
        assert all(sha(v)==(j['sources'][str(v.relative_to(P.cwd()))] if extra else j['rtl'][v.name]) for v in files)
        if extra:
            assert src(d)==j['nine'] and not j['override'] and not j['watcher'] and j['default']==1
            assert data==P(f'results/{k}/teacher/actual.u16be').read_bytes()==actual['fast'].astype('>u2').tobytes()
        assert (j['cycles'],j['frames'],j['words'])==(c,1233,631296)
        log=gzip.decompress(p.with_suffix('.log.gz').read_bytes()).decode()
        assert log.count(f'PASS: all 512 output words match golden ({c} compute cycles)')==1233
        assert [s for s in log.splitlines() if s.startswith('ID ')]==[
            f'ID {i} SHA {hashlib.sha256(data[1024*i:1024*(i+1)]).hexdigest()}' for i in range(1233)]
        print('teacher',k,c,1233,len(data)//2,hashlib.sha256(data).hexdigest())
        actual[k]=np.fromfile(p.with_suffix('.u16be'),'>u2').reshape(1233,16,32).astype(np.int64)
    assert all(np.array_equal(actual[k],actual['fast']) for k in ('guard','guard309'))
    odd=P('../02_数值计算/audit/unequal/base2')
    unequal=np.stack([np.frombuffer(bytes.fromhex(text(odd/(f+'.mem'))),'>u2') for f in 'qkv']).reshape(1,3,16,32)
    full=np.concatenate([q,model.stress(),unequal]).astype(np.int64)
    assert full.shape==(1233,3,16,32)
    assert hashlib.sha256(full.astype('>u2').tobytes()).hexdigest()==checks['input_sha256']
    assert np.array_equal(actual['fast'],model.integer(full,'wide_eq',11))
    assert np.array_equal(actual['exact'],model.ref.integer(full))
    assert np.array_equal(target,np.fromfile('../02_数值计算/numeric/results/ideal_target.public.u16be','>u2').reshape(target.shape))
    refs=[l.split()[1] for l in text('recheck/direct3/verify.log').splitlines() if l.startswith('REF ')]
    assert len(refs)==14 and all(P(f).read_bytes()==actual['fast'].astype('>u2').tobytes() for f in refs)
    def stats(k):
        e=actual[k][:1200]-target
        print(k,np.abs(e).mean(),np.abs(e).max(),np.count_nonzero(e),np.abs(actual[k][:1200]/256-real).mean())
        return np.abs(e)
    de=stats('fast')-stats('exact'); f=de.sum(axis=(1,2))
    assert [int((f<0).sum()),int((f==0).sum()),int((f>0).sum()),int((de>0).sum())]==[778,381,41,8732]
    for d,h,w,v,expected in [(478114,101,594920,65426,-9),(528783,233,561152,65371,9)]:
        gaps=[d]+[d+h]*7+[0]+[w]*7; x=np.zeros((1,3,16,32),dtype=np.int64)
        x[:,0,:,0]=65535;x[:,0,:,31]=1
        for i,z in enumerate(gaps):x[0,1,i,0],x[0,1,i,31]=divmod(max(gaps)-z,65535)
        x[0,2,8,:]=v
        with localcontext() as ctx:
            ctx.prec=90
            ideal=round(D(v)/sum((-D(z)/65536).exp() for z in gaps))
        result=int(model.integer(x,'wide_eq',11)[0,0,0])
        assert result-ideal==expected
        print('witness',ideal,result,result-ideal)
    return actual['fast']

def gates(y):
    for folder,c,bs in [('timing/rapid',320,None),('timing/gate304',304,565000),('timing/gate307',307,508000),('timing115/gate/307',307,493750),('timing115/gate/309',309,None)]:
        p=P('recheck')/folder
        mem=bytes.fromhex(text(p/'func/output.mem'))
        assert mem==y[[0,147,2,1232]].astype('>u2').tobytes()
        bus=[line.split() for line in text(p/'func/bus.txt').splitlines()]
        assert len(bus)==1150
        func,rtl=[text(p/m/'samples.txt').lower().splitlines() for m in ('func','rtl')]
        assert len(func)==len(rtl)-1==2*(4*c+153)
        assert rtl[-1].split()[0]=='b' and rtl[-1].split()[2:8]==['1','0','0','0','0','00']
        for a,b in zip(func,rtl):
            a,b=a.split(),b.split()
            assert a[:8]==b[:8],(p,a,b)
            if a[7]!='00':
                idx=9 if a[6]=='1' else 10
                assert a[7]=='ff' and a[8]==b[8] and a[idx]==b[idx]
        for i in ['0','1','2','4']:
            writes=[r for r in bus if r[0]==i and r[3]=='1']
            assert len(writes)==64 and int(writes[0][2])==194 and int(writes[-1][2])==c
            for n,r in enumerate(writes):
                assert r[4]=='ff'
                for lane in range(8):
                    assert ((int(r[5],16)>>(lane*11))&2047)==1536+8*n+lane
                    assert ((int(r[6],16)>>(lane*16))&65535)==y[int(r[1])].flat[8*n+lane]
        assert 'FINISHED completed=4 aborted=1' in text(p/'func/simulate.log')
        if bs is None:
            assert not list(p.glob('*-extra/simulate.log'))
            if 'rapid' in folder:
                cmds=text(p/'slow-extra/commands.txt')
                assert cmds.count('xvlog')==2 and 'xelab' not in cmds and 'xsim' not in cmds
            print(folder,'func only');continue
        for corner,flag in [('slow','-sdfmax'),('fast','-sdfmin')]:
            d=p/(corner+'-extra');cmd=text(d/'commands.txt')
            assert all(z in cmd for z in (flag,'-transport_int_delays','-pulse_r 0','-pulse_int_r 0')) and '-pulse_e' not in cmd
            a=text(d/'samples.txt').splitlines()[-1].split()
            assert a[:2]==['B',str(bs)] and a[7]=='ff' and 'x' in a[8].lower()
            report=text(d/'simulate.log')
            timestamp,unit=re.search(r'Time: (\d+) (ps|ns) ', report).groups()
            assert 'Fatal: bad address or enable' in report and int(timestamp)*{'ps':1,'ns':1000}[unit]==bs+2000
            assert cmd.count('# exit=0 ')==4
            if folder.startswith('timing115'):
                sdf=text(re.search(r'/check_course/dut=([^\']+.sdf)',cmd)[1])
                assert (sdf.count('(')-sdf.count(')'),sdf.count('(INTERCONNECT '),sdf.count('(IOPATH '))==(3,74625,81359)
            print(folder,'func OK',corner,'FAIL B',a[1],a[8])
def gate_failures():
    for corner in ('slow','fast'):
        d=P('physical/gate_g6_'+corner+'-paired')
        modes=[d/'rtl',d/(corner+'-paired')]
        a,b=[text(x/'bus.txt').splitlines() for x in modes]
        assert len(a)==len(b)
        mem=[bytes.fromhex(text(x/'output.mem')) for x in modes]
        diff=[]
        for x,z in zip(a,b):
            if x==z:continue
            l,r=x.split(),z.split()
            assert l[:6]==r[:6] and l[0]=='0' and l[3]=='1' and l[4]=='ff'
            for lane in range(8):
                i=((int(l[5],16)>>(11*lane))&2047)-1536
                v=[((int(j[6],16)>>(16*lane))&65535) for j in (l,r)]
                if v[0]!=v[1]:
                    assert v==[int.from_bytes(m[2*i:2*i+2],'big') for m in mem]
                    diff.append((int(l[2]),i//32,i%32,*[f'{t:04x}' for t in v]))
        assert sum(u!=v for u,v in zip(*[np.frombuffer(t,'>u2') for t in mem]))==len(diff)
        print(corner,'four flags',diff)
        if corner=='slow':
            assert diff==[(264,5,17,'0277','025f'),(265,5,31,'0354','0360'),(267,6,10,'02b1','02e9')]
        else: assert len(diff)==1 and diff[0][0]==273
    caps=rows('recheck/timing/incident/capture.csv')
    assert len(caps)==69
    for key,want in [('before_minus_setup_ps',7284),('after_minus_hold_ps',1509)]:
        assert min(float(x[key]) for x in caps if x[key] not in ('-',''))==want
    for order in ['normal','reverse']:
        data=[x for x in rows('recheck/timing/calibration/arcs.csv') if x['mode']==f'111_paired_{order}_max']
        counts=[sum(float(x['observed_ps'])==float(x[k]) for x in data) for k in ['arc_ps','max_per_vector_ps','final_entry_ps']]
        assert len(data)==36==counts[2]
        if order=='normal':assert counts[0]==18
        else:assert counts[1]==6
        print(order,'arc/max/final matches',counts)
def tables():
    old=[r|{'candidate':r['name'],'scope':'core','ns':'14'} for r in rows('results/index.csv') if r['LUT']]
    records={(r['candidate'],r['scope'],r['ns']):r for r in old+rows('recheck/impl/impl.csv')}
    count=[0,0]
    for i,l in enumerate(text('第二阶段综合研究成果.md').splitlines(),1):
        if not l.startswith('|'):continue
        p=[q.strip().replace('**','').replace(',','').replace('−','-') for q in l.split('|')[1:-1]]
        if len(p)==11 and p[2][0].isdigit():
            count[0]+=1
            r=records[(p[0].split()[0],'core',p[2])]
            cols=['cycles','LUT','FF','DSP','Slice','LUTRAM','SRL','WNS','WHS']
            vals=p[3:4]+p[5:9]+p[9].split(' / ')+p[10].split(' / ')
            if r.get('STA',r.get('sta'))=='PASS':assert float(p[2])*int(p[3])==float(p[4])
        elif len(p)==5 and p[1] in ['11.5','12','14']:
            count[1]+=1
            r=records[(p[0].split()[0],'shell' if p[0].endswith('原壳') else 'overlap',p[1])]
            cols=['frame_II','LUT','FF','Slice','WNS','WHS']
            vals=p[2].split(' / ')[:1]+p[3].split(' / ')+p[4].split(' / ')
        else: continue
        assert len(cols)==len(vals) and all(float(r[k])==float(v) for k,v in zip(cols,vals)),i
    print('tables core/shell',count)
    assert count==[17,7]
def links():
    for p in (P('第二阶段综合研究成果.md'),P('../00_总控/README.md')):
        s=text(p);n=0;size=None
        for l,line in enumerate(s.splitlines(),1):
            if line.startswith('|'):
                cells=line.replace('\\|','').count('|')
                assert size in (None,cells),(p,l,size,cells)
                size=cells
            else:size=None
            for ref in re.findall(r'\]\(([^)]+)\)',line):
                if ref.startswith(('http:','https:','#')):continue
                assert (p.parent/ref.split('#')[0]).exists(),('broken',p,l,ref)
                n+=1
            assert not re.search(r'@@|TODO|待补充|未填|FIXME',line),('placeholder',p,l)
        print(p,len(s.splitlines()),n,'local refs',sha(p))
if __name__=='__main__':
    assert __debug__
    tables();links()
    if len(sys.argv)>1:sys.exit()
    physical();times();width_model();gates(numeric());gate_failures()
