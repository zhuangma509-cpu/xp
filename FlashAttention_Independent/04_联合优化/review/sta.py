"""Read phase-two reports directly. No Vivado calls or access to historical trees."""
import csv, hashlib, json, re, sys
from pathlib import Path
from collections import Counter
from proof import R,sha

def txt(f):return f.read_text(errors='replace')
def constraint(f,period):
    lines=[s.strip() for s in txt(f).splitlines() if s.strip() and not s.strip().startswith('#')]
    clocks=[s for s in lines if s.startswith('create_clock ')]
    assert clocks[-1]==f'create_clock -period {period}.000 -name clk [get_ports clk]'
    if len(clocks)>1:
        assert clocks==[f'create_clock -period {p}.000 -name clk [get_ports clk]' for p in range(14,period-1,-1)]
    expect=['set _xlnx_shared_i0 [get_ports -filter {DIRECTION == IN && NAME != clk}]',
            'set _xlnx_shared_i1 [all_outputs]','set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]',
            'current_instance -quiet']
    for i,io in enumerate(['input','output']):
        for kind in ['min','max']:
            expect.append(f'set_{io}_delay -clock clk -{kind} 2.000 $_xlnx_shared_i{i}')
    assert sorted(lines)==sorted(expect+clocks),(f,lines)

def timing(path,check,period):
    raw=txt(path)
    actual=re.findall(r'(?m)^clk\s+\{0\.000\s+[0-9.]+\}\s+(\d+.\d+)',raw)
    assert actual==[f'{period}.000']
    counts=re.findall(r'(?m)^\d+\. checking (\w+) \((\d+)\)',txt(check))
    assert len(set(name for name,ct in counts))==12 and all(int(ct)==0 for name,ct in counts)
    # Parse single-clock row in the intra-clock table independently of global headings.
    row=next(l for l in raw.splitlines() if l.startswith('clk ') and '{' not in l)
    v=list(map(float,row.split()[1:]));assert len(v)==12
    ok=all(v[i]>=0 and v[i+1:i+3]==[0,0] and v[i+3]>0 for i in (0,4,8))
    assert ok==('All user specified timing constraints are met.' in raw)
    return dict(WNS=v[0],TNS=v[1],WHS=v[4],THS=v[5],WPWS=v[8],sta='PASS' if ok else 'FAIL')

def device(d):
    p=d/'reopen'
    util=txt(p/'route_util.rpt')
    def used(name):
        return int(re.search(r'(?m)^\|\s*'+re.escape(name)+r'\s*\|\s*(\d+)\s*\|',util)[1])
    fields=['Slice LUTs','LUT as Logic','LUT as Distributed RAM','LUT as Shift Register',
            'Register as Flip Flop','DSPs','Block RAM Tile','Slice','SLICEM','F7 Muxes','F8 Muxes','Unique Control Sets']
    counts=dict(zip('LUT logic LUTRAM SRL FF DSP BRAM Slice SLICEM MUXF7 MUXF8 control_sets'.split(),map(used,fields)))
    assert counts['LUT']==counts['logic']+counts['LUTRAM']+counts['SRL']
    assert used('Bonded IOB')==used('Register as Latch')==0
    assert re.search(r'(?m)^\|\s*array\s*\|\s*wave\s*\|[^\n]*\|\s*64\s*\|\s*$',txt(p/'route_util_hier.rpt'))
    assert 'No valid timing exceptions found' in txt(p/'route_exceptions.rpt')
    st=txt(p/'route_status.rpt')
    vals=[int(re.search(x+r'\.+\s*:\s*(\d+)',st)[1]) for x in ['routable nets','fully routed nets','nets with routing errors']]
    assert vals[0]==vals[1]>0 and vals[2]==0
    drc=txt(p/'expanded_drc.rpt')
    assert 'xc7a35tcpg236-1' in drc and not re.search(r'(?i)\|\s*(critical warning|error)\s*\|',drc)
    warn=Counter(re.findall(r'(?m)^([A-Z0-9_]+-\d+)#\d+ Warning',drc))
    assert sum(warn.values())==int(re.search(r'Checks found:\s+(\d+)',drc)[1])
    counts.update(DRC=sum(warn.values()),rtstat_nets=int(re.search(r'(\d+) net\(s\) have no routable loads',drc)[1]),
                  XDCH_2=len(re.findall('XDCH-2#',txt(p/'methodology.rpt'))))
    assert counts['XDCH_2']==401
    return counts

def array(d):
    rows=list(csv.DictReader((d/'direct.tsv').open(),delimiter='\t'))
    assert len(rows)==3072 and len(set(r['loc'] for r in rows))==64
    assert len(txt(d/'cascade.tsv').splitlines())==1
    observed=set();diag=0;values=[]
    for r in rows:
        i,j=map(int,re.search(r'lane\[(\d)\].pe\[(\d)\]',r['name']).groups())
        bit=int(r['bit']);side=r['bus']
        assert i<8 and j<8 and side in ('A','B') and 0<=bit<(30 if side=='A' else 18)
        observed.add((i,j,side,bit))
        assert r['a_input']==r['b_input']=='DIRECT'
        if bit>=16:assert r['net_type']=='GROUND';continue
        assert r['net_type']=='SIGNAL'
        if i+j>0:
            idx,reg=(i,'x') if side=='A' else (j,'y')
            assert r['net']==f'core/array/lane[{idx}].step[{i+j}].{reg}[{bit}]',(d,r)
            diag+=1
        for bound in ['min','max']:
            assert r[f'{bound}_end']==r['name']+'/'+side+f'[{bit}]'
            values.append(float(r[f'{bound}_slack']))
    assert len(observed)==3072 and len(values)==4096 and diag==2016
    return dict(diagonal_bits=diag,min_dsp_slack=min(values))

def physical(d,period):
    log=txt(d/'console.log')
    assert 'Parameter EXP_MODE bound to: 1' in log and '-generic EXP_MODE=1' in log
    assert 'PRE_OR_CLR_PINS=0' in log and 'COMPLETE reports only.' in log
    assert not re.search(r'(?m)^(CRITICAL WARNING|ERROR):',log)
    p=d/'reopen'; ext=d/'p14'
    constraint(p/'active.xdc',period);constraint(ext/'active.xdc',period)
    a=timing(p/'route_timing.rpt',p/'route_check.rpt',period)
    assert a==timing(ext/'extended.rpt',ext/'checks.rpt',period)
    a.update(device(d),**array(d))
    assert a['sta']!='PASS' or a['min_dsp_slack']>=0
    for kind in ['max','min']:
        path=txt(p/f'route_paths_{kind}.rpt')
        for key,label in [('src','Source'),('dst','Destination')]:
            a[kind+'_'+key]=re.search(label+r':\s+([^\n]+)',path)[1].strip()
    a.update(dcp=sha(d/'result.dcp'),route_35_198=log.count('WARNING: [Route 35-198]'),
             ooc_drc_23_814=log.count('WARNING: [DRC 23-814]'))
    return a

def buffers(m):
    # Simulate logical retirement and record every simultaneous live pair,
    # including a same-edge read/write before the retire frees a slot.
    arrival={m['first']+2*j:z for j,z in enumerate(m['order'])}
    live=set();diff=set();writes=[];head=0;peak=0
    for t in range(1,m['last']+1):
        z=arrival.get(t,-1)
        if z>=0 and z!=head:
            assert z not in live and z>=head
            diff.update(abs(z-k) for k in live);live.add(z)
            peak=max(peak,len(live))
        if t>=194 and (z==head or head in live):
            live.discard(head);head+=1;writes.append(t)
    assert not live and head==64 and writes==m['writes']
    mod=next(n for n in range(1,65) if all(d%n for d in diff))
    return dict(peak_words=peak,legal_mod_min=mod)

def inspect():
    summary=[]
    idx={r['name']:r for r in csv.DictReader((R/'index.csv').open()) if r['source']=='phase2'}
    for d in sorted(R.glob('*/design')):
        name=d.parent.name
        if not (d/'synth.f').exists():continue
        files=txt(d/'synth.f').splitlines();assert len(files)==9
        m={k:sha(d/k) for k in files+['synth.f','design.xdc']}
        h=hashlib.sha256(b''.join(bytes.fromhex(m[k]) for k in files)).hexdigest()
        r=idx.get(name,{})
        assert r.get('rtl_sha',h)==h,(name,r.get('rtl_sha'),h)
        c=d.parent
        for f in [c/'config.json',*c.glob('*/pass.json'),c/'ooc/inputs.json']:
            if f.exists():assert json.loads(txt(f))['sha256']==m,(f,h)
        data=dict(name=name,run='fixed14',source=h,exp_default=re.search(r'EXP_MODE\s*=\s*(\d+)',txt(d/'rtl/course381.sv'))[1])
        typ='-'
        for k in ['smoke','stress','full','teacher']:
            f=c/k/'pass.json'
            if f.exists():
                j=json.loads(txt(f));typ=k
                assert sorted(j['order'])==list(range(64)) and len(j['writes'])==64
                arrival={z:j['first']+2*u for u,z in enumerate(j['order'])}
                assert all(j['writes'][x]==max(194+x,max(arrival[z]+x-z for z in range(x+1))) for x in range(64))
                assert j['last']==j['writes'][-1]
                data.update(mode=j['mode'],cycles=j['last'],**buffers(j))
                if 'folded ROB collision' in txt(d/'rtl/course381.sv'):
                    assert data['peak_words']==21 and data['legal_mod_min']==27
                if k=='teacher' and (c/'full/pass.json').exists():typ='full+teacher' 
        nm={'wide':'wide','fine':'fine','l2u':'u10','l2c':'curve10','l2cu':'curve10_u10'}.get(name)
        if nm:
            root=R.parent/'numeric/results'/('legacy' if name.startswith('l2') else 'full')/nm
            rs=json.loads(txt(root/'check/summary.json'))
            assert all(sha(root/'design'/k)==u for k,u in m.items())
            assert rs['status']=='PASS' and rs['public_count']==1200 and rs['extra_count']==32
            data.update(mode=nm,cycles=rs['cycles']);typ='numeric_full'
        ph={'v2':'v','vd2':'vd','vdi2':'vdi','vdic':'vdic','d':'d','ce':'ce'}.get(name)
        if ph:
            root=R.parent/'physical'
            if (root/f'full/{ph}/summary.txt').exists():
                assert all(sha(root/'designs'/ph/k)==u for k,u in m.items())
                assert 'complete=1363 aborted=94' in txt(root/f'full/{ph}/summary.txt')
                data.update(mode='base2',cycles=350);typ='physical_full'
        data.update(test=typ)
        o=c/'ooc';console=o/'console.log'
        if not console.exists():data.update(sta='NO_OOC')
        elif re.search('(?m)^ERROR:',txt(console)):data.update(sta='BUILD_FAIL')
        elif not re.search('(?m)^COMPLETE reports only.',txt(console)):data.update(sta='PENDING')
        else:
            data.update(physical(o,14))
            if r.get('sta') in ('PASS','FAIL'):
                for k in ('sta','WNS','WHS','TNS','THS','WPWS','LUT','FF','DSP','LUTRAM','SRL','DRC','dcp','Slice','SLICEM','MUXF7','MUXF8','control_sets'):
                    assert str(data[k])==r[k],(name,k,data[k],r[k])
        summary.append(data)
        if data['sta'] not in ('PASS','FAIL'):continue
        sw=c/'period'
        if (sw/'p11.path').exists():
            assert txt(sw/'dcp.sha').split()[0]==data['dcp']
            for p in [14,13,12,11]:
                constraint(sw/f'p{p}.xdc',p)
                out=timing(sw/f'p{p}.rpt',sw/f'p{p}.check',p)
                if p==14:assert all(data[k]==v for k,v in out.items())
                else:summary.append({**data,'run':f'sweep{p}',**out,'max_src':'','max_dst':'','min_src':'','min_dst':'','min_dsp_slack':''})
        for fresh in sorted(c.glob('fresh*/ooc')):
            if not re.search('(?m)^COMPLETE reports only.',txt(fresh/'console.log')):continue
            for f in files:assert sha(fresh.parent/'design'/f)==m[f]
            p=int(fresh.parent.name[5:])
            summary.append({**data,'run':f'new{p}',**physical(fresh,p)})
    csvout=csv.DictWriter(sys.stdout,list(dict.fromkeys(k for row in summary for k in row)),lineterminator='\n')
    csvout.writeheader();csvout.writerows(summary)

if __name__=='__main__':inspect()
