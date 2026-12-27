"""Independent SDF lexical and per-clock endpoint audit. No netlist or SDF edits."""
from runner import *
from collections import defaultdict,Counter
import gzip,csv
check()
ex=A/'export1'
def fingerprint(b):return hashlib.sha256(b).hexdigest()
def read(p):
    b=p.read_bytes()
    if b.startswith(b'\x1f\x8b'):b=gzip.decompress(b)
    return b.decode('ascii')
def shape(p):
    text=read(p)
    cleaned=re.sub(r'^\(DATE "[^\n]+"\)\n','',text,count=1,flags=re.M)
    assert cleaned!=text
    # Tokenize quoted strings, escaped non-strings, comments and delimiters only.
    stack=[]; count=Counter(); wires=[]; first=None; last=None
    token=re.compile(r'"(?:[^"\\]|\\.)*"|\\.|//.*|\(\s*([A-Za-z_][A-Za-z_0-9]*)?|\)')
    assert '/*' not in text
    for ln,s in enumerate(text.splitlines(),1):
        for m in token.finditer(s):
            if m[0][0]=='(':
                k=m[1];stack.append((k,ln))
                if k:count[k]+=1
            elif m[0]==')':
                assert stack
                stack.pop()
        if '(INTERCONNECT ' in s:
            t=s.split()
            assert len(t)>=5
            wires.append((t[1],t[2]))
            if not first:first=ln
            last=ln
    hdr=re.search(r'\(DESIGN "([^"]+)"\)',text).group(1)
    assert count['INTERCONNECT']==len(wires)
    hist={k:count[k] for k in ('CELL','INTERCONNECT','IOPATH','SETUPHOLD','PATHPULSE','PERIOD','WIDTH')}
    return dict(path=os.path.relpath(p,A),sha256=sha(p),content_sha256=fingerprint(text.encode()),except_date=fingerprint(cleaned.encode()),design=hdr,lines=ln,unclosed=stack,counts=hist,
            wire_first=first,wire_last=last,wire_ends=[wires[i] for i in (0,len(wires)//2,-1)],last_lines=text.splitlines()[-2:])
files=[M/'post_time.sdf',M/'post_time_fast.sdf',ex/'full.sdf',ex/'packed.sdf',ex/'core.sdf']
shapes=[shape(p) for p in files]
dump(B/'structure.json',shapes)
print('EOF',[(a['lines'],a['unclosed'],a['except_date'][:10]) for a in shapes])
def extract(p):
    cells={};wires=[]
    for b in read(p).split('\n(CELL \n')[1:]:
        k=re.search(r'\(CELLTYPE "(.+)"\)',b).group(1)
        n=re.search(r'\(INSTANCE (.*)\)',b).group(1).replace(chr(92),'')
        if n:
            assert n not in cells
            cells[n]=(k,b)
        else:
            for s in b.splitlines():
                if '(INTERCONNECT ' in s:
                    a=s.strip().split(maxsplit=3)
                    wires.append(tuple(a[1:]))
    return cells,wires
c,w=extract(files[0])
core,cw=extract(files[4])
cc={n[5:]:(k,b.replace('(INSTANCE core/','(INSTANCE ',1)) for n,(k,b) in c.items() if n.startswith('core/')}
ww=[(a[5:],b[5:],v) for a,b,v in w if a.startswith('core/') and b.startswith('core/')]
diff=dict(core_cells=len(core),core_prefixed=len(cc),core_not_whole=len(set(core)-set(cc)),whole_not_core=len(set(cc)-set(core)),
    matched_cell_text=sum(cc.get(n)==v for n,v in core.items()),core_wires=len(cw),internal_core_wires=len(ww),core_wires_not_whole=len(Counter(cw)-Counter(ww)),
    internal_wires_not_core=len(Counter(ww)-Counter(cw)),identical_order=cw==ww)
print('core',diff)
dump(B/'hierarchy.json',diff)
del core,cc,ww,cw
loc={}
for line in (M/'ff.tsv').read_text().splitlines():
    n,k,site,bel=line.split('\t')
    assert k=='FDRE' and n not in loc
    loc[n]=(site,bel)
sta=defaultdict(dict)
params=Counter()
for l in (ex/'pulse.rpt').read_text().splitlines()[20:]:
    if not l.strip(): continue
    a=l.split();kind=' '.join(a[:-8])
    side,pin,ref,lim,actual,slack,site,port=a[-8:]
    assert kind in ('Min Period','Low Pulse Width','High Pulse Width') and ref=='n/a'
    assert abs(float(actual)-float(lim)-float(slack))<0.0011
    n,q=port.rsplit('/',1)
    assert pin==c[n][0]+'/'+q
    if n in loc:assert site==loc[n][0]
    key=(kind,side)
    assert key not in sta[n]
    sta[n][key]=(lim,actual,slack)
    params[pin,kind,side,lim,actual,slack]+=1
print('STA rows',sum(params.values()),'sites/pins',len(sta))
assert len(sta)==10207 and len(loc)==7398
net=(M/'post_time.v').read_text()
ffs=re.findall(r'^  FDRE #(.*?)\);',net,re.S|re.M)
assert len(ffs)==len(loc)==net.count('\n  FDRE ')
assert {re.search(r'\.C\((.*?)\)',s).group(1) for s in ffs}=={'clk'}
assert set(re.findall(r'\.clk\((.*?)\)',net))=={'clk'} and not re.search(r'assign clk\b',net)
assert not any(k=='FDRE' and n not in loc for n,(k,b) in c.items())
assert not any(x[1].endswith(('/C','/CLK')) for x in w)
kinds=Counter(c[n][0] for n in sta)
print('kinds',kinds)
def marks(cells):
    rows={};entries=Counter()
    for n in sta:
        k,b=cells[n]
        period=re.findall(r'\(PERIOD \((posedge|negedge) (\w+)\) \(\s*([\d.:]+)\)\)',b)
        width=re.findall(r'\(WIDTH \((posedge|negedge) (\w+)\) \(\s*([\d.:]+)\)\)',b)
        assert (len(period),len(width))==(b.count('(PERIOD '),b.count('(WIDTH '))
        if k=='FDRE':
            sh=re.findall(r'\(SETUPHOLD \((\w+) (\w+)\) \(posedge C\)',b)
            assert len(sh)==6 and set(sh)=={(e,u) for e in ('posedge','negedge') for u in ('CE','R','D')}
            assert b.count('(IOPATH C Q ')==1
            if period or width:
                assert period==[('posedge','C','870.0:1000.0:1000.0')]
                assert set(width)=={(e,'C','435.0:500.0:500.0') for e in ('posedge','negedge')} and len(width)==2
        rows[n]=(len(period),len(width))
        entries[k,rows[n]]+=1
    return rows,entries
slow,sg=marks(c)
cf,wf=extract(files[1])
fast,fg=marks(cf)
assert slow==fast and sg==fg
assert [(a,b) for a,b,v in wf]==[(a,b) for a,b,v in w]
site_ff=defaultdict(list);by_bel=Counter()
for n,(site,bel) in loc.items():
    p,h=slow[n]
    by_bel[bel,p,h]+=1
    site_ff[site].append((n,p))
    assert len(sta[n])==5
assert all((val==(1,2))==loc[n][1].endswith('5FF') for n,val in slow.items() if n in loc)
assert all(val==(0,0) for n,val in slow.items() if n not in loc)
by_site=Counter(sum(p for n,p in ff) for ff in site_ff.values())
same_omitted=sum(not p for ff in site_ff.values() if any(p for n,p in ff) for n,p in ff)
print('bel',by_bel,'locations',by_site,'same omitted',same_omitted)
def dumpcsv(name,fields,rows):
    with (B/(name+'.csv')).open('x') as f:
        g=csv.writer(f);g.writerow(fields);g.writerows(rows)
dumpcsv('sta',['pin','kind','side','required_ns','actual_ns','slack_ns','rows'],[(*p,t) for p,t in sorted(params.items())])
dumpcsv('bel',['BEL','PERIOD_count','WIDTH_count','FDRE'],[(*p,t) for p,t in sorted(by_bel.items())])
dumpcsv('clock_pins',['name','kind','site','bel','STA_rows','slow_period','slow_width','fast_period','fast_width'],[(n,c[n][0],*loc.get(n,('','')),len(sta[n]),*slow[n],*fast[n]) for n in sorted(sta)])
dump(B/'timing.json',dict(STA_distinct_pins=len(sta),STA_rows=sum(params.values()),STA_clock='clk',netlist_FDRE_with_C_clk=len(ffs),SDF_by_group=[dict(kind=k,period=p,width=h,count=t) for (k,(p,h)),t in sorted(sg.items())],FF_sites=len(site_ff),clock_records_per_site=dict(by_site),omitted_with_same_site_record=same_omitted,omitted_without_same_site_record=by_bel.total()-same_omitted-sum(p for n,p in (a for ff in site_ff.values() for a in ff))))
# Resolve busy directly without borrowing results, sample the chosen field from SDF and compute the actual phase from testbench clock.
top=net.split('\nmodule flash_attention_top\n',1)[1].split('endmodule',1)[0]
assert re.search(r'active_reg\s+\(\.C\(clk\),\s+\.CE\(1\'b1\),\s+\.D\(active_i_1_n_0\),\s+\.Q\(busy\),\s+\.R\(1\'b0\)\);',top)
assert re.search(r'output busy;',top) and top.count('.Q(busy)')==1
assert not any(x[1]=='active_reg/C' for x in w)
visible=[]
for mode in ('slow_max','fast_min','slow_min','fast_max'):
    path=N/'fixtures'/tag/mode
    sim=(path/'simulate.log').read_text()
    cmd=(path/'commands.txt').read_text()
    bench=(path/'bench.sv').read_text()
    assert 'reg clk=0' in bench and 'forever #(PERIOD/2) clk=~clk;' in bench
    assert 'Fatal: bad address or enable' in sim and 'DONE_RISE' not in sim
    period,t0=map(int,re.search(r'CLOCK period_ps=(\d+) start_ps=(\d+)',sim).groups())
    assert (period,t0)==(11500,168000)
    idx=(0 if mode.endswith('_min') else 2)
    point=(cf if mode.startswith('fast') else c)['active_reg']
    assert point[0]=='FDRE'
    spec=re.search(r'\(IOPATH C Q \(\s*([\d.:]+)\)',point[1]).group(1)
    t_exp=int(float(spec.split(':')[idx]))
    t_busy=int(re.search(r'^BUSY_RISE 0 (\d+) \d+$',sim,re.M).group(1))
    t_clk=t0+period//2
    t_rel=(t_busy-t_clk)%period
    assert t_rel==t_exp and sim.count('BUSY_RISE')==1
    assert '-sdf'+mode.split('_')[1] in cmd and '-transport_int_delays -pulse_int_r 0 -pulse_r 0' in cmd
    assert t_busy-t_rel in [int(s.split()[1]) for s in (path/'samples.txt').read_text().splitlines() if s.startswith('E ')]
    visible.append(dict(mode=mode,t_busy=t_busy,t_clk=t_busy-t_rel,observed_ps=t_rel,sdf_ps=t_exp,triplet=spec,done_seen=False,full_run='Fatal: bad address or enable'))
dump(B/'busy.json',visible)
print(visible)
with (B/'references.sha256').open('x') as f:
    for p in [*files[2:],ex/'pulse.rpt',*[N/'fixtures'/tag/m/t for m in ('slow_max','fast_min','slow_min','fast_max') for t in ('simulate.log','bench.sv','commands.txt','samples.txt')],*[V/'data/verilog/src/unisims'/(k+'.v') for k in ('LUT2','LUT6','SRL16E','RAMD32','RAMS32','DSP48E1','FDRE')]]:
        print(sha(p),os.path.relpath(p,A),sep='  ',file=f)
