"""Paired structural and PATHPULSE controls on the new candidate control slices only."""
from startup import *
import trace_compare
def one(out,candidate,corner,omit):
    tag=candidate+'_'+corner+('_all' if omit else '_closed')
    print(datetime.datetime.now(),tag,flush=True)
    dest=out/tag;dest.mkdir()
    gate=P/('gate'+candidate);cfg=json.loads((gate/'config.json').read_text())
    trace=P/('address'+candidate)/'trace'
    field='min' if corner=='fast' else 'max'
    src=trace/('post_time_fast.sdf' if corner=='fast' else 'post_time.sdf')
    original=src.read_bytes();mark=b'(PATHPULSE (50.0))'
    assert original.count(b'(')-original.count(b')')==3 and original.count(mark)>0
    changed=(original.replace(mark,b'') if omit else original)+b'\n)\n)\n)\n'
    sdf=dest/'cone.sdf';sdf.write_bytes(changed)
    base=trace/(corner+'-extra');ref=gate/'rtl/samples.txt'
    stamp(dest,[Path(__file__),HERE/'trace_compare.py',HERE/'xrun.py',src,sdf,trace/'tb.sv',trace/'cone.v',SRC/'glbl.v',base/'samples.txt',base/'events.txt',ref,gate/'config.json'])
    run(dest,'net_compile',['xvlog',trace/'cone.v',SRC/'glbl.v'])
    run(dest,'compile',['xvlog','--sv',trace/'tb.sv'])
    flags=['-sdf'+field,'/check_course/dut='+str(sdf),*TRANSPORT,*EXTRA]
    x=run(dest,'elab',['/usr/bin/time','-v','-o','elab.usage','xelab','work.check_course','work.glbl',*LIBS,*flags,'-s','test','-mt','2'])
    assert x.count('SDF backannotation was successful')==1 and all('43-3431' in l for l in x.splitlines() if l.startswith('WARNING:'))
    log=run(dest,'sim',['xsim','test','-runall'])
    assert 'CONE_END' in log and 'Fatal:' not in log
    trim(dest)
    start,period=(553000,14000) if candidate=='304' else (498000,12000)
    end=start+(cfg['cycles']+1)*period
    a=trace_compare.read(dest/'samples.txt',end)
    b=trace_compare.read(ref,end)
    assert len(a)==len(b)
    errors=[(p,q) for p,q in zip(a,b) if p!=q]
    r=dict(candidate=candidate,corner=corner,field=field,removed=original.count(mark)-changed.count(mark),samples_identical=digest(dest/'samples.txt')==digest(base/'samples.txt'),events_identical=digest(dest/'events.txt')==digest(base/'events.txt'),n=len(a),diff=len(errors),first=errors[:1])
    print(r,flush=True);return r
if __name__=='__main__':
    out=P/sys.argv[1];out.mkdir()
    rows=[]
    for candidate in sys.argv[2:]:
        for omit in (False,True):
            for corner in ('slow','fast'):
                rows.append(one(out,candidate,corner,omit))
                (out/'results.json').write_text(json.dumps(rows,indent=2))
    print(datetime.datetime.now(),flush=True)
