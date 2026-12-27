"""guard6 startup controls. Each output is a diagnostic simulation of the exact control cone, never a full-core qualification."""
import csv, re, json, datetime, sys
from pathlib import Path
from xrun import HERE, run, trim, stamp, digest, LIBS, TRANSPORT, EXTRA, SRC
from cone import compare
P=Path(__file__).resolve().parent
old=HERE/'trace_guard6'
def active(line):
    fields=line.lower().split()
    return fields[:8]+([] if fields[7]=='00' else [fields[8]])
def case(out,corner,field,edit):
    print(datetime.datetime.now(),corner,field,edit,flush=True)
    out.mkdir()
    f=corner=='fast'
    src=old/('post_time_fast.sdf' if f else 'post_time.sdf')
    orig=src.read_bytes()
    assert orig.count(b'(')-orig.count(b')')==3
    data=orig if edit=='original' else orig+b'\n)\n)\n)\n'
    target='core/addr[79]_INST_0_i_2' if f else 'sram_addr[4]_INST_0'
    mark=b'(PATHPULSE (50.0))'
    if edit=='one':
        i=data.index(next(s for s in data.splitlines() if s.replace(b'\\',b'').strip()==f'(INSTANCE {target})'.encode()))
        assert data.index(mark,i)<data.index(b'(ABSOLUTE',i)
        data=data[:i]+data[i:].replace(mark,b'',1)
        assert data.count(mark)==orig.count(mark)-1
    elif edit=='all': data=data.replace(mark,b'')
    sdf=out/'cone.sdf'
    sdf.write_bytes(data)
    full=HERE/('gate_g6_'+corner+'-extra')/(corner+'-extra')
    rtl=HERE/'gate_g6_slow-extra/rtl/samples.txt'
    hist=old/(corner+'-extra')
    stamp(out,[Path(__file__),HERE/'cone.py',HERE/'xrun.py',src,sdf,old/'tb.sv',old/'cone.v',SRC/'glbl.v',full/'samples.txt',hist/'samples.txt',hist/'events.txt',rtl])
    run(out,'net_compile',['xvlog',old/'cone.v',SRC/'glbl.v'])
    run(out,'compile',['xvlog','--sv',old/'tb.sv'])
    flags=['-sdf'+field,'/check_course/dut='+str(sdf),*TRANSPORT,*EXTRA]
    x=run(out,'elab',['/usr/bin/time','-v','-o','elab.usage','xelab','work.check_course','work.glbl',*LIBS,*flags,'-s','test','-mt','2'])
    assert x.count('SDF backannotation was successful')==1 and all('43-3431' in l for l in x.splitlines() if l.startswith('WARNING:'))
    log=run(out,'sim',['xsim','test','-runall'])
    assert 'CONE_END' in log and 'Fatal:' not in log
    trim(out)
    samples=(out/'samples.txt').read_text().splitlines()
    base=rtl.read_text().splitlines()
    errors=[(active(l)[1],active(l)[7:],active(r)[7:]) for l,r in zip(samples,base) if int(l.split()[1])<=5061000 and active(l)!=active(r)]
    count=sum(int(l.split()[1])<=5061000 for l in samples)
    cut=593000 if f else 565000
    focused=[l for l in samples if int(l.split()[1])==cut]
    assert len(focused)==1
    result=dict(corner=corner,field=field,edit=edit,paren_delta=data.count(b'(')-data.count(b')'),removed=orig.count(mark)-data.count(mark),identical_samples=digest(out/'samples.txt')==digest(hist/'samples.txt'),identical_events=digest(out/'events.txt')==digest(hist/'events.txt'),prefix_vs_historical=compare(out,full),first_frame_boundaries=count,diff_boundaries=len(errors),first_diff=errors[0] if errors else None,focused=focused[0],timing_alerts=log.count('Timing violation'))
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result,flush=True)
    return [corner,field,edit,result['paren_delta'],result['removed'],result['identical_samples'],result['identical_events'],result['prefix_vs_historical']['matched'],count,len(errors),errors[0][0] if errors else '',focused[0].split()[8],result['timing_alerts']]
if __name__=='__main__':
    out=P/sys.argv[1];out.mkdir()
    with (out/'summary.csv').open('x') as s:
        w=csv.writer(s,lineterminator='\n')
        w.writerow('corner field edit paren_delta removed identical_samples identical_events historical_prefix boundaries diffs first_diff_ps focused_hex timing_alerts'.split())
        for kind in ['closed','one','all','original']:
            for c in ['slow','fast']:
                field=('min' if c=='fast' else 'max') if kind!='original' else ('max' if c=='fast' else 'min')
                w.writerow(case(out/(c+'_'+kind),c,field,kind));s.flush()
    print(datetime.datetime.now())
