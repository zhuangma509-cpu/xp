"""Memory effects at the common routed stage, before post-route physical optimization."""
from pathlib import Path
import csv,sys,re
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parents[1]/'control'))
from verify import P, SOURCES, mark, sha, nine, audit,load, ooc
def values(key,design,root):
    data=mark(design)
    if key!='B8':
        assert load(P/'results'/key/'config.json')['sha256']==data==load(root/'inputs.json')['sha256']
        assert load(root/'inputs.json')['EXP_MODE']==1
        func=(D/'flatRegression/ram_flat/full' if key=='ram_flat' else P/'results'/key/'full')
        assert load(func/'pass.json')['sha256']==data
        assert b''.join(f.read_bytes() for f in sorted(func.glob('s*/actual.u16be')))==b''.join(f.read_bytes() for f in sorted((P/'results/ram_shared_xor_flat/full').glob('s*/actual.u16be')))
    else:
        assert nine(data)=='7c547adb28f1e487c3907b2ccfe622cd0f4f89105a51e2db0b768ce4fa56e3d7'
    stage=root/'route'
    assert 'No valid timing exceptions found.' in audit.txt(stage/'route_exceptions.rpt')
    assert re.search(r'(?m)^clk +14\.000 +',audit.txt(stage/'route_clocks.rpt'))
    status=audit.txt(stage/'route_status.rpt')
    n,b,err=[int(re.search('of '+k+r'\.+ *: *(\d+)',status)[1]) for k in ('routable nets','fully routed nets','nets with routing errors')]
    assert n==b>0 and err==0
    u=audit.usage(stage/'route_util_hier.rpt')
    t=audit.timing(stage/'route_timing.rpt')
    slices=int(re.search(r'(?m)^\|\s*Slice\s*\|\s*(\d+)',audit.txt(stage/'route_util.rpt'))[1])
    assert u['RAMB36']==u['RAMB18']==0 and u['array_dsp']==64
    a={k:u[k] for k in ('LUT','logic','LUTRAM','SRL','FF','DSP')}
    q=audit.pathdata(stage/'route_paths_max.rpt')
    assert q['slack']==t['WNS']
    return dict(name=key,**a,Slice=slices,WNS=t['WNS'],WHS=t['WHS'],setup_bad=t['setup_bad'],src=q['src'],dst=q['dst'],
       nine=nine(data),route_dcp=sha(root/'route.dcp'),path=str(stage.relative_to(P)) if stage.is_relative_to(P) else '../../work/nz/fa_verify/physical/sync350/route')
def report():
    rows=[values('B8',ooc.B,audit.hist['B8'])]
    for key in ['ram_shared','ram_xor','ram_flat','ram_shared_xor_flat']:
        folder=P/'results'/key if key=='ram_shared_xor_flat' else D/(key+'14')/key
        rows.append(values(key,folder/'design',folder/'ooc'))
    assert 'Abnormal program termination (11)' in audit.txt(D/'ram_xor14/ram_xor/ooc/console.log')
    assert rows[2]['route_dcp']=='a56d10f19e28c28462f67ad8ded262a64d305d0eca8299af797556d5dc7eb291'
    metrics='LUT logic LUTRAM SRL FF DSP Slice'.split()
    estimate={k:sum(r[k] for r in rows[1:4])-2*rows[0][k] for k in metrics}
    residual={k:rows[4][k]-estimate[k] for k in metrics}
    w=csv.DictWriter(sys.stdout,list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    w.writerow({'name':'linear_estimate',**estimate})
    w.writerow({'name':'observed_minus_estimate',**residual})
if __name__=='__main__':report()
