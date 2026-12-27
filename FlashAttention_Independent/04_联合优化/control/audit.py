"""Aggregate per-stage physical and functional evidence without accepting negative slack."""
import csv,json,hashlib,re,sys
from pathlib import Path
from ooc import P,R,B,N,REF,SOURCES,mark,sha,T as HIST2
T=P/'results'
hist={'B8':R.parent/'work/nz/fa_verify/physical/sync350','B2':R/'01_体系结构/physical/rtl2','C8':N/'exp/results/ooc','U8':N/'fixed/results/u10/ooc','CU8':N/'fixed/results/curve10_u10/ooc'}
numerics={'l2c':('legacy','curve10'),'l2cu':('legacy','curve10_u10'),'l2u':('legacy','u10'),'wide':('full','wide'),'fine':('full','fine')}
hmodes={'B8':'base2','B2':'base2','C8':'curve10','U8':'u10','CU8':'curve10_u10'}
def txt(p):return p.read_text(errors='replace')
def save(name,rows):
    if not rows:return
    with (T/name).open('w',newline='') as f:
        w=csv.DictWriter(f,list(dict.fromkeys(k for row in rows for k in row)),lineterminator='\n')
        w.writeheader();w.writerows(rows)
def timing(path):
    a=txt(path).splitlines()
    v=next(a[i+2].split() for i,line in enumerate(a) if line.strip().startswith('WNS(ns)'))
    names='WNS TNS setup_bad setup_count WHS THS hold_bad hold_count WPWS TPWS width_bad width_count'.split()
    assert len(v)==len(names)
    return {k:(float(x) if i%4<2 else int(x)) for i,(k,x) in enumerate(zip(names,v))}
def met(z):return all(z[t]>=0 for t in ['WNS','WHS','WPWS']) and all(z[t]==0 for t in ['TNS','THS','TPWS','setup_bad','hold_bad','width_bad']) and all(z[t]>0 for t in ['setup_count','hold_count','width_count'])
def pathdata(path):
    t=txt(path)
    m=re.search(r'Slack \(\w+\)\s*:\s*([-\d.]+)ns',t)
    if not m:return {}
    q=dict(slack=float(m[1]))
    for field,label in [('src','Source'),('dst','Destination')]:
        q[field]=re.search(r'\s+'+label+r':\s+(.+)',t)[1].strip()
    timing=re.search(r'Data Path Delay:\s*([\d.]+)ns\s+\(logic\s+([\d.]+)ns.*?route\s+([\d.]+)ns\s+\(([\d.]+)%',t)
    if timing:q.update(zip(['delay','logic_ns','net_ns','net_pct'],map(float,timing.groups())))
    return q
def usage(path):
    lines=[list(map(str.strip,l.strip('|').split('|'))) for l in txt(path).splitlines() if l.startswith('|')]
    a=next(r for r in lines if r[0]=='flash_attention_top')
    u=dict(zip('LUT logic LUTRAM SRL FF RAMB36 RAMB18 DSP'.split(),map(int,a[2:]),strict=True))
    assert u['LUT']==u['logic']+u['LUTRAM']+u['SRL'],u
    for sub,n in [('array','array'),('sm','sm'),('(core)','misc'),('(flash_attention_top)','rob')]:
        rows=[r for r in lines if r[0]==sub]
        assert len(rows)==1,sub
        for i,k in [(2,'lut'),(4,'ram'),(6,'ff'),(9,'dsp')]:u[n+'_'+k]=int(rows[0][i])
    assert u['array_dsp']==64
    u['div_lut']=sum(int(r[2]) for r in lines if r[0].endswith('].unit'))
    u['div_ff']=sum(int(r[6]) for r in lines if r[0].endswith('].unit'))
    return u
def validate(d):
    tt=[timing(d/p) for p in ['reopen/route_timing.rpt','p14/extended.rpt']]
    x=txt(d/'p14/active.xdc')
    assert x.count('create_clock ')==1 and 'create_clock -period 14.000 -name clk ' in x
    for direction in ['input','output']:
        for bound in ['min','max']:
            assert f'set_{direction}_delay -clock clk -{bound} 2.000 ' in x
    assert not re.search(r'(?m)^\s*set_(false_path|multicycle_path|clock_groups|disable_timing)',x)
    for path in ['reopen/route_check.rpt','p14/checks.rpt']:
        a=dict(re.findall(r'checking (\w+) \((\d+)\)',txt(d/path)))
        assert len(a)>=12 and all(int(q)==0 for q in a.values())
    drc=txt(d/'reopen/expanded_drc.rpt')
    assert 'flash_attention_top' in drc and 'xc7a35tcpg236-1' in drc
    assert not re.search(r'(?i)\|\s*(critical warning|error)\s*\|',drc)
    count=int(re.search(r'Checks found:\s*(\d+)',drc)[1])
    route=txt(d/'reopen/route_status.rpt')
    def num(n):return int(re.search(n+r'\.+\s*:\s*(\d+)',route)[1])
    assert num('routable nets')==num('fully routed nets')>0 and num('nets with routing errors')==0
    assert len(txt(d/'cascade.tsv').splitlines())==1
    pins=list(csv.DictReader((d/'direct.tsv').open(),delimiter='\t'))
    assert len(set(r['name'] for r in pins))==64 and len({(r['name'],r['bus'],r['bit']) for r in pins})==len(pins)==3072
    active=0;slacks=[]
    for r in pins:
        assert r['a_input']==r['b_input']=='DIRECT'
        if int(r['bit'])>=16:
            assert r['net_type']=='GROUND';continue
        for side in ['min','max']:
            assert r[side+'_end']==r['name']+'/'+r['bus']+'['+r['bit']+']'
            slacks.append(float(r[side+'_slack']))
        active+=1
    assert active==2048
    method=txt(d/'reopen/methodology.rpt')
    assert 'No valid timing exceptions found' in txt(d/'reopen/route_exceptions.rpt')
    return dict(sta='PASS' if all(met(t) for t in tt) and min(slacks)>=0 else 'FAIL',
        ext_WNS=tt[1]['WNS'],ext_WHS=tt[1]['WHS'],routed=num('routable nets'),DRC=count,
        XDCH_2=method.count('XDCH-2#'),bits=active,min_dsp_slack=min(slacks),dcp=sha(d/'result.dcp'))
def phase(key,d,stage):
    folder=d/stage
    q=dict(name=key,stage=stage)
    q.update(usage(folder/'route_util_hier.rpt'))
    q.update(timing(folder/'route_timing.rpt'))
    for t in ['max','min']:
        meta=pathdata(folder/f'route_paths_{t}.rpt')
        q.update({f'{t}_{a}':b for a,b in meta.items()})
    if stage=='reopen':
        q.update(validate(d))
        report=txt(folder/'route_util.rpt')
        for key,attr in [('Slice','Slice'),('SLICEM','SLICEM'),('MUXF7','MUXF7'),('MUXF8','MUXF8'),('control_sets','Unique Control Sets')]:
            m=re.search(r'(?m)^\|\s*'+attr+r'\s*\|\s*(\d+)',report)
            if m:q[key]=int(m[1])
            else:assert key.startswith('MUXF');q[key]=0
    return q
physical_names={'v2':'v','vd2':'vd','vdi2':'vdi','d':'d','vdic':'vdic','ce':'ce'}
def sources(key):
    f={'B8':B,'B2':HIST2,'C8':N/'exp/results/design','U8':N/'fixed/results/u10/design','CU8':N/'fixed/results/curve10_u10/design'}
    return f[key] if key in hist else T/key/'design'
def data_identity(key,r):
    design=sources(key)
    digests=mark(design)
    r.update(rtl_sha=hashlib.sha256(b''.join(bytes.fromhex(digests[n]) for n in SOURCES)).hexdigest(),
             design_dir=str(design.relative_to(R)),exp_override=1)
    if key in hist or key in numerics:
        r.update(lanes=2 if key=='B2' or key in numerics else 8,stages=16,layout='normal')
    if key in physical_names:
        tag=physical_names[key]
        assert digests==mark(P/'physical/designs'/tag)
        r.update(lanes=8,stages=16,layout='normal',phys=tag)
        info=re.search(r'(?m)^PASS '+tag+r' complete=(\d+) aborted=(\d+) words=(\d+) D_rows=(\d+) D_uses=(\d+) D_gap=(\d+) beats=(\d+) busSHA=([a-f0-9]+)',txt(P/'physical/full.log'))
        if info:
            assert int(info[1])==1363 and int(info[2])==94 and int(info[5])==1363*128
            r.update(test='physical_full',complete=1363,cut=94,bus_sha=info[8],cycles=350,first=210)
            r.pop('adjacent',None)
    if key.startswith('d') and key[1:2].isdigit():
        x=re.fullmatch(r'd(\d+)([a-z]*)',key)
        r.update(lanes=8,stages=int(x[1]),arch=x[2],layout='normal')
    if key in ['v','vd','vdi']:r.update(phys=key,mode='base2',lanes=8,stages=16,layout='normal')
    r['default_exp']=int(re.search(r'parameter EXP_MODE\s*=\s*([01])',txt(design/'rtl/course381.sv'))[1])
    if r.get('test')=='teacher' and 'complete' in r:r['test']='full+teacher'
    if r.get('mode')=='wide_eq':
        r['correction']='guard' if 'wire full_tie' in txt(design/'rtl/div.sv') else 'pre'
    if 'sta' in r and r['sta'] in ('PASS','FAIL') and key not in hist:
        base=T/key/'ooc';log=txt(base/'console.log')
        assert re.search(r'(?m)^Command: synth_design .* -generic EXP_MODE=1\s*$',log)
        assert (base/'inputs.json').is_file()
        r.update(route_35_198=log.count('WARNING: [Route 35-198]'),ooc_only=True)
    if key not in hist:
        for h in (T/key).glob('*/teacher.compile'):assert '-DFA_EXP_MODE=1 ' in txt(h)
    if 'cycles' in r:
        r['dense_mac']=16384;r['speedup']=round(350/r['cycles'],6)
        r['host_speedup']=round(606/(256+r['cycles']),6)
    return r
def inspect():
    phases=[];summary=[];probes=[];errors=[]
    for key in [*hist,*sorted(d.name for d in T.iterdir() if d.is_dir() and (d/'design/synth.f').exists())]:
        archive=key in hist
        d=hist[key] if archive else T/key/'ooc'
        parent=T/key
        r=dict(name=key,source='phase1' if archive else 'phase2')
        if archive:r.update(mode=hmodes[key],cycles=350,first=210,test='historical')
        else:
            manifest=mark(parent/'design')
            r['rtl_sha']=hashlib.sha256(b''.join(bytes.fromhex(manifest[s]) for s in SOURCES)).hexdigest()
            config=parent/'config.json'
            if config.exists():
                j=json.loads(txt(config));assert j['sha256']==manifest
                r.update({k:v for k,v in j['recipe'].items() if k not in ['name','expect']})
            for kind in ['smoke','stress','full','teacher']:
                f=parent/kind/'pass.json'
                if not f.exists():continue
                j=json.loads(txt(f));assert j['sha256']==manifest
                r.update(mode=j['mode'],cycles=j['last'],first=j['first'],test=kind,cold=j['cold'])
                for k in ['complete','cut','adjacent']:
                    if k in j:r[k]=j[k]
                if 'shards' in j:r['peak']=max(a['peak'] for a in j['shards'])
            if key in numerics:
                level,mode=numerics[key]
                info=P/'numeric/results'/level/mode/'check/summary.json'
                if info.exists():
                    j=json.loads(txt(info));assert j['status']=='PASS' and j['public_count']==1200 and j['extra_count']==32
                    same=P/'numeric/results'/level/mode/'design'
                    if same.exists():assert mark(same)==manifest
                    r.update(mode=mode,test='numeric_full',cycles=j['cycles'],first=j['first'],complete=sum(a['completed'] for a in j['runs']),cut=sum(a['aborted'] for a in j['runs']),adjacent=sum(a['adjacent'] for a in j['runs']))
            if (d/'inputs.json').exists():
                j=json.loads(txt(d/'inputs.json'));assert j['sha256']==manifest and j['EXP_MODE']==1
                assert j['tcl']=={f.name:sha(f) for f in REF.glob('*.tcl')}
                log=txt(d/'console.log')
                if re.search(r'(?m)^ERROR:',log):r['sta']='BUILD_FAIL'
                elif not re.search(r'(?m)^COMPLETE reports only\.',log):r['sta']='RUNNING'
                else:
                    assert 'PRE_OR_CLR_PINS=0' in log and 'Vivado v2025.2' in log and 'SW Build 6299465' in log
            else:r['sta']='not_run'
        if archive or 'sta' not in r:
            for stage in 'synth opt place route physopt reopen'.split():
                try:q=phase(key,d,stage)
                except Exception as e:
                    import traceback
                    errors.append((key,stage,repr(e)))
                    traceback.print_exc(limit=2);continue
                phases.append(q)
                if stage=='reopen':
                    for k in 'LUT logic LUTRAM SRL FF DSP RAMB36 RAMB18 WNS WHS WPWS TNS THS sta DRC XDCH_2 routed max_src max_dst dcp Slice SLICEM MUXF7 MUXF8 control_sets'.split():r[k]=q[k]
        if 'cycles' in r:r.update(util_pct=round(25600/r['cycles'],4),target_ns=14*r['cycles'],host_ns=14*(256+r['cycles']))
        summary.append(data_identity(key,r))
        for f in sorted((parent/'probe').glob('*_max.rpt')):
            if f.name!='route_paths_max.rpt':probes.append(dict(name=key,group=f.name[:-8],**pathdata(f)))
    save('phases.csv',phases);save('index.csv',summary);save('probes.csv',probes)
    print('indexed',len(summary),'stages',len(phases),'groups',len(probes),'errors',errors)
    for r in summary:
        if 'LUT' in r:print(*[r.get(a,"-") for a in 'name cycles LUT FF DSP RAMB18 WNS WHS sta'.split()])
    if errors:raise ValueError('check stage audits')
if __name__=='__main__':inspect()
