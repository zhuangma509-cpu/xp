"""Independent read-only checks for 11.5 ns logs. Exit zero verifies the record, not sign-off."""
from pathlib import Path
import json,datetime,sys,hashlib,re,shlex
from decimal import Decimal
from export import P,src,sha,digest,HERE
manifest=P.parent/'impl/cores115.sha256'
period=11500
expected='bcbf110a7d3d635f789c49182c176e5f2f5cff262f5978aada3eca1a1cf36d9c'
def read(f):return json.loads(f.read_text())
def rows(f):return [l.split() for l in f.read_text().splitlines()]
def verify_entries(f,root):
    n=0
    for ln in f.read_text().splitlines():
        h,name=ln.split(None,1);n+=1
        assert digest(root/name)==h,(f,name)
    return n
def flatten(row):
    x=[s.lower() for s in row]
    assert len(x)==11 and x[0] in ('b','e')
    return x[:8]+([] if x[7]=='00' else [x[8],x[9 if x[6]=='1' else 10]])
def phases(observed):
    for j,val in enumerate(observed):
        assert val[0]=='BE'[j%2] and int(val[1])==424750+j//2*period+j%2*2000
    return [flatten(row) for row in observed]
def metadata(k,d):
    f=read(d/'config.json')
    assert f['cycles']==int(k) and f['dcp']==sha[k]==digest(src(k)/'ooc/result.dcp')
    assert f['period_ps']==period and f['short'] and f['mode']=='wide_eq'
    m=Path(f['model_dir'])
    assert m==P/('export'+k)/'models' and sha[k]==(m/'input.sha256').read_text().split()[0]
    ooc=src(k)/'ooc'
    original=read(ooc/'inputs.json')
    assert original['period']==11.5 and original['reference12']!=sha[k]
    clock=(ooc/'reopen/active.xdc').read_text()
    assert clock.count('create_clock -period 11.500 -name clk ')==1
    for side in ('input','output'):
        for bound in ('min','max'):
            assert f'set_{side}_delay -clock clk -{bound} 2.000 ' in clock
    assert f['writes'][0]==194 and f['writes'][-1]==int(k)
    days=rows(d/'plan.txt')
    assert days==[['5'],['0','0'],['147','0'],['2','0'],['569','127'],['1232','0']]
    b=(d/'bench.sv').read_text()
    old=(P.parent/'timing/gate307/bench.sv').read_text()
    assert b==old.replace('PERIOD=12000','PERIOD=11500').replace('307',k)
    return dict(cycles=int(k),period_ps=period,sha256=sha[k],reference_12ns_sha256=original['reference12'],
        first_offer=f['first'],first_write=f['writes'][0],last_write=f['writes'][-1],
        expected_bus_sha256=digest(d/'expected_bus.txt'),functional_netlist_sha256=digest(m/'post_func.v'))
def functional(k,d):
    v=metadata(k,d);t=rows(d/'expected_bus.txt');assert len(t)==1150
    allrows=[]
    for mode in ('rtl','func'):
        path=d/mode
        s=read(path/'result.json')
        assert s['status']=='PASS' and s['output_sha256']==expected
        assert (s['completed'],s['aborted'],s['beats'],s['words'])==(4,1,1150,2048)
        raw=bytes.fromhex((path/'output.mem').read_text())
        assert len(raw)==4096 and hashlib.sha256(raw).hexdigest()==expected
        assert raw==bytes.fromhex((d/'expected.mem').read_text())
        sim=(path/'simulate.log').read_text()
        assert 'CLOCK period_ps=11500 start_ps=168000' in sim
        assert 'START 0 0 0 474750' in sim
        assert 'ABORT 3 569 127 62 64 0 0' in sim
        assert sim.count('FINISHED completed=4 aborted=1')==1
        assert len(re.findall(r'^RESULT \d+ \d+ '+k+' 64 64 64 64 '+k+' ',sim,re.M))==4
        if mode=='func':
            assert s['annotations']==0 and 'Time resolution is 1 ps' in sim
            assert 'post_func.v' in (path/'commands.txt').read_text()
        bus=rows(path/'bus.txt');assert bus==t
        a=phases(rows(path/'samples.txt'));allrows.append(a)
        assert len(a)==s['samples']
        assert a[11][:8]==['e','484250','1','1','0','0','0','00']
        assert a[12][1]=='493750' and a[13][1]=='495750'
        assert a[12][2:]==a[13][2:] and a[12][8]=='1c0300500800c010010000'
        assert all(x[2:]==y[2:] for x,y in zip(a[::2],a[1::2]))
        assert all(not re.search('[xz]',''.join(row[2:])) for row in a)
        for seq in range(5):
            b=[row for row in bus if int(row[0])==seq]
            assert len(b)==(126 if seq==3 else 256)
            if seq!=3:
                writes=[int(row[2]) for row in b if row[3]=='1']
                assert writes==read(d/'config.json')['writes']
        v[mode]=dict(samples=len(a),beats=len(bus),words=len(raw)//2,output_binary_sha256=expected,status='PASS')
    common=min(map(len,allrows))
    assert allrows[0][:common]==allrows[1][:common] and len(allrows[0])//2==len(allrows[1])//2
    v['identical_rtl_functional_boundaries']=common
    return v
def edges(log):
    m=re.search(r'(?m)^Time: ([.0-9]+) (ps|ns|us)\b',log)
    if not m:return None
    v=Decimal(m[1])*{'ps':1,'ns':1000,'us':1000000}[m[2]]
    assert v==int(v);return int(v)
def timing(d,side):
    mode=side+'-extra';x=d/mode;s=read(x/'result.json')
    m=P/'export307/models';sdf=m/('post_time.sdf' if side=='slow' else 'post_time_fast.sdf')
    field='max' if side=='slow' else 'min'
    cmd=shlex.split(next(l for l in (x/'commands.txt').read_text().splitlines() if ' xelab ' in l))
    assert '-sdf'+field in cmd and cmd.count('/check_course/dut='+str(sdf))==1
    assert '-transport_int_delays' in cmd and all(cmd[cmd.index(z)+1]=='0' for z in ('-pulse_r','-pulse_int_r'))
    assert all(switch not in cmd for switch in ('-pulse_e','-sdfnoerror','-sdfnowarn','-nosdfinterconnectdelays','-notimingchecks'))
    ann=read(d/'annotations.json');a=ann[side]
    assert digest(sdf)==a['sha256'] and digest(m/'post_time.v')==ann['netlist']
    assert a['netlist_mismatch']==0 and a['INTERCONNECT']==ann['internal_wires']==74625
    assert a['unclosed']==s['sdf_paren_delta']==3 and s['sdf_syntax']=='OPEN_EOF' and s['runtime_coverage']=='UNPROVEN'
    assert s['annotations']==1 and s['status'] in ('FAIL','SAMPLES_PASS_ONLY')
    sim=(x/'simulate.log').read_text()
    assert 'Time resolution is 1 ps' in sim and 'CLOCK period_ps=11500 start_ps=168000' in sim and 'START 0 0 0 474750' in sim
    actual=rows(x/'samples.txt');obs=phases(actual);rtl=phases(rows(d/'rtl/samples.txt'))
    result=dict(status=s['status'],sdf_field=field,sdf_sha256=digest(sdf),sdf_syntax=s['sdf_syntax'],
        runtime_coverage=s['runtime_coverage'],annotations=s['annotations'],boundary_count=len(obs),
        fatal=[l for l in sim.splitlines() if l.startswith('Fatal:')],fatal_ps=edges(sim),
        violations=[l for l in sim.splitlines() if re.search(r'timing violation|BOUNDARY_CHANGE|\$(setup|hold|width|period|recrem)',l,re.I)][:5])
    n=next((j for j,(u,v) in enumerate(zip(obs,rtl)) if u!=v),None)
    if n is not None:
        row=actual[n];t=int(row[1]);edge=t+(2000 if row[0]=='B' else 0)
        result.update(matched_before_difference=n,first_different=row,expected_active=rtl[n],boundary_ps=t,
                      corresponding_edge_ps=edge,address_hex=row[8],expected_address_hex=rtl[n][8] if len(rtl[n])>8 else None,
                      first_frame_cycle=(edge-484250)//11500+1 if 484250<=edge<=4003250 else None)
    bus=rows(x/'bus.txt');target=rows(d/'expected_bus.txt')
    j=next((p for p,(u,v) in enumerate(zip(bus,target)) if u!=v),None)
    result.update(bus_beats_captured=len(bus),first_bad_bus=None if j is None else dict(index=j,got=bus[j],expected=target[j]))
    if result['fatal'] and result['fatal'][0]=='Fatal: bad address or enable':
        assert n is not None and j is not None
        assert any(z in row[8].lower() for z in 'xz') and row[7]=='ff'
        assert result['fatal_ps']==edge and int(bus[j][2])==result['first_frame_cycle']
        assert bus[j][5].lower()==row[8].lower()
    return result
def main():
    assert __debug__
    d=P/sys.argv[1]
    assert digest(manifest)=='e6faf1fb5501f0b0c797be94a09a05999e534f13ee08c762accaedb80acaae92'
    result=dict(qualification=False,core_hash_count=verify_entries(manifest,P.parents[1]),cases={})
    for k in ['307','309']:result['cases'][k]=functional(k,d/k)
    if '--func' not in sys.argv:
        result['timing']={side:timing(d/'307',side) for side in ('slow','fast')}
    hashes=[*d.rglob('*.sha256'),*(P/'export307').rglob('*.sha256'),*(P/'export309').rglob('*.sha256')]
    result['run_hash_count']=sum(verify_entries(f,f.parent) for f in hashes)
    print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
