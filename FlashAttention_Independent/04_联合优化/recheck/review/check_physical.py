"""Independent read-only extraction from archived DCP headers, constraints, six report stages, raw stream simulations."""
from teacher import R,U,CANDIDATES,digest,sha,sources
import csv,json,re,sys
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree
ROOT=R.parent/'impl'
def table(path,delim=','):
    return list(csv.DictReader(path.read_text().splitlines(),delimiter=delim))
def dump(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,rows[0],lineterminator='\n')
        w.writeheader();w.writerows(rows)
def xdc(s,ns):
    active='\n'.join(i for i in s.splitlines() if i and not i.startswith(('#','set_property src_info','set_property SRC_FILE_INFO')))
    assert active.count('create_clock')==1 and f'create_clock -period {ns:.3f} -name clk [get_ports clk]' in active,active
    assert 'set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]' in active
    assert '[get_ports -filter {DIRECTION == IN && NAME != clk}]' in active and '[all_outputs]' in active
    for kind in ('input','output'):
        for bound in ('min','max'):
            assert active.count(f'set_{kind}_delay -clock clk -{bound} 2.000 ')==1
    assert not re.search('false_path|disable_timing|multicycle_path|clock_groups|set_(min|max)_delay',active)
def checkpoint(d,top,ns):
    p=d/'result.dcp'
    with ZipFile(p) as z:
        assert z.testzip() is None
        h=ElementTree.fromstring(z.read('dcp.xml'))
        for tag,item in [('BUILD_NUMBER','6299465'),('Top',top),('Part','xc7a35tcpg236-1'),('OutOfContext','1')]:
            assert h.find(tag).attrib['Name']==item
        xdc(z.read(top+'.xdc').decode()+'\n'+z.read(top+'_late.xdc').decode(),ns)
    xdc((d/'reopen/active.xdc').read_text(),ns)
    assert 'No valid timing exceptions found' in (d/'reopen/route_exceptions.rpt').read_text()
    checks=re.findall(r'checking \w+ \((\d+)\)',(d/'reopen/route_check.rpt').read_text())
    assert len(checks)>=12 and not any(map(int,checks)),checks
    status=(d/'reopen/route_status.rpt').read_text()
    routed=[int(re.search(fr'# of {name}.*?:\s*(\d+)',status)[1]) for name in ['routable nets','fully routed nets','nets with routing errors']]
    assert routed[0]==routed[1]>0 and routed[2]==0
    drc=(d/'reopen/route_drc.rpt').read_text()
    assert not re.search('\\|\\s*(Critical Warning|Error)\\s*\\|',drc)
    return dict(result=sha(p),route=sha(d/'route.dcp'),synth=sha(d/'synth.dcp'),routed=routed[0],default_drc=re.search('Checks found: +(\\d+)',drc)[1])
def stages(d,top,ns):
    t=(d/'route_timing.rpt').read_text()
    assert float(re.search(r'^clk\s+\{.*?\}\s+([0-9.]+)',t,re.M)[1])==ns
    g=t[t.index('WNS(ns)'):].splitlines()[2].split()
    assert len(g)==12
    metrics=dict(zip(['WNS','TNS','setup_bad','setup_count','WHS','THS','hold_bad','hold_count','WPWS','TPWS','width_bad','width_count'],map(float,g)))
    assert all(metrics[k]>0 for k in ('setup_count','hold_count','width_count'))
    good=all(float(g[i])>=0 and float(g[i+1])==0 and int(g[i+2])==0 for i in (0,4,8))
    assert good==('All user specified timing constraints are met.' in t)
    h=(d/'route_util_hier.rpt').read_text()
    rows=[[w.strip() for w in line.split('|')[1:-1]] for line in h.splitlines() if line.startswith('|') and line.endswith('|')]
    vals=next(row for row in rows if row[0]==top)
    count=dict(zip(['LUT','logic','LUTRAM','SRL','FF','RAM36','RAM18','DSP'],map(int,vals[2:])))
    assert count['LUT']==count['logic']+count['LUTRAM']+count['SRL']
    assert [int(w[-1]) for w in rows if w[0]=='array' and w[1].startswith('wave')]==[64],(d,rows[:6])
    banks=[int(w[4]) for w in rows if w[0].startswith('banks[')]
    assert banks==([128]*8 if top=='fa_sram_top' else [])
    sl=re.search(r'\| Slice +\| +(\d+) ',(d/'route_util.rpt').read_text())
    return dict(STA='PASS' if good else 'FAIL',**metrics,**count,Slice=int(sl[1]) if sl else '',bank_ram=sum(banks))
def pins(d):
    rows=table(d/'direct.tsv','\t')
    active=[r for r in rows if int(r['bit'])<16]
    seen={(r['loc'],r['bus'],int(r['bit'])) for r in active}
    locs={r['loc'] for r in rows}
    assert len(rows)==3072 and len(locs)==64 and len(seen)==len(active)==2048
    assert all((l,s,b) in seen for l in locs for s in 'AB' for b in range(16))
    assert all(r['a_input']==r['b_input']=='DIRECT' and (int(r['bit'])<16 or r['net_type']=='GROUND') for r in rows)
    for r in active:
        assert r['min_end']==r['max_end']==f"{r['name']}/{r['bus']}[{r['bit']}]"
    return min(float(r[k+'_slack']) for k in ('min','max') for r in active)
def streams(d,rec):
    target=int(rec['cycles'])
    if rec['scope']=='overlap':
        for strict in (0,1):
            lines=(d/f'smoke{strict}.log').read_text()
            f=re.findall(r'FRAME (\d+) load=(\d+) start=(\d+) finish=(\d+)',lines)
            tails=[int(v) for v in re.findall('TAIL [0-9]+ edge=([0-9]+)',lines)]
            assert len(f)==len(tails)==5
            for i,event in enumerate(f):
                a=1+i*(2048+strict)
                assert list(map(int,event))==[i,a,a+1536,a+1535+target]
                assert tails[i]==(a+1535+target+(511+strict if i==4 else 2047+strict))
    else:
        f=d/('stream.log' if rec['run']=='archive' else f"stream{rec['ns']}.log")
        rows=re.findall(r'^FRAME (\d+) (\d+) (\d+) (\d+) (\d+)',f.read_text(),re.M)
        assert len(rows)==5,(d,rows)
        for i,r in enumerate(rows):
            idx,load,start,end,span=map(int,r)
            assert idx==i and span==target+2048 and start-load==1536 and end-load+1==span
            if i:assert load==int(rows[i-1][3])+1
def main():
    out=R/sys.argv[1]
    assert out.parent==R
    rows=table(ROOT/'impl.csv')
    summaries=[];times=[]
    for r in rows:
        k,scope,ns=r['key'],r['scope'],float(r['ns'])
        d=U/r['dcp_dir']
        tag=dict(name=k,scope=scope,ns=ns,path=r['dcp_dir'])
        core=scope=='core'
        top='flash_attention_top' if core else 'fa_sram_top'
        p=d.parent/'design' if core else d
        rtl=(p/'synth.f').read_text().splitlines()
        assert len(rtl)==9
        nine=digest(b''.join(bytes.fromhex(sha(p/v)) for v in rtl))
        assert nine==r['nine']
        if k in CANDIDATES:
            assert [sha(p/v) for v in rtl]==[sha(i) for i in sources(k)]
        if not core:
            assert sha(d/'shell.sv')==sha((U/'integration/impl' if scope=='shell' else R.parent/'overlap')/'shell.sv')
            streams(d,r)
        c=checkpoint(d,top,ns)
        assert c['result']==r['result_dcp'] and c['routed']==int(r['route_nets'])
        m=pins(d) if core else ''
        if core:assert m==float(r['min_DSP_slack'])
        summaries.append(dict(**tag,nine=nine,**c,min_dsp=m))
        for phase in ['synth','opt','place','route','physopt','reopen']:
            s=stages(d/phase,top,ns)
            times.append(dict(**tag,phase=phase,**s))
        assert s['STA']==r['STA']
        for n,z in s.items():
            if n in r and n!='STA':assert float(r[n])==z,(k,n,r[n],z)
        assert {k:v for k,v in times[-1].items() if k!='phase'}=={k:v for k,v in times[-2].items() if k!='phase'},tag
    out.mkdir()
    dump(out/'dcp.csv',summaries)
    dump(out/'stages.csv',times)
    print('PASS',len(summaries),'DCP',len(times),'stages',len([r for r in summaries if r['scope']=='core']),'bare cores')
if __name__=='__main__': main()
