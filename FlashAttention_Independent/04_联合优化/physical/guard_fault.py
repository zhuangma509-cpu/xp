"""Keep cone predictions separate from independent full-netlist comparison."""
from pathlib import Path
import json,sys,argparse
from xrun import stamp,HERE
import trace_compare,cone,inspect_delays,diagnose

def predict(root,mode,rtl,out):
    trial=root/mode
    expected=rtl/'rtl/samples.txt'
    actual=trial/'samples.txt'
    cfg=json.loads((rtl/'config.json').read_text())
    end=553000+(cfg['cycles']+1)*14000
    a=trace_compare.read(actual,end)
    b=trace_compare.read(expected,end)
    assert len(a)==len(b)
    n=0
    for aa,bb in zip(a,b):
        if aa!=bb: break
        n+=1
    data=dict(design=cfg['recipe']['name'],mode=mode,source='CONTROL_ADDRESS_CONE_ONLY',
              observed_boundaries=len(a),matching_prefix=n)
    t=None
    if n!=len(a):
        raw=actual.read_text().splitlines()[n].split()
        t=int(raw[1])
        bits=raw[9].lower()[::-1]
        assert len(bits)==88
        data.update(first_different=a[n],expected=b[n],t_ps=t,edge_ps=t+2000*(raw[0]=='B'),
                    unknown_positions=[j for j,s in enumerate(bits) if s in 'xz'])
        data.update(first_fault_cycle=1+(data['edge_ps']-553000)//14000)
    history=[]
    from inspect_delays import tracks
    snap,changes=tracks(trial/'events.txt')
    for pin,events in changes.items():
        for time,x,y in events:
            if time>(t if t else end): break
            if x in ('0','1') and y in ('x','z'):
                history.append([time,pin,x,y])
    data.update(first_unknown_changes=sorted(history)[:8])
    dest=out/mode
    dest.mkdir(parents=True)
    (dest/'prediction.json').write_text(json.dumps(data,indent=2)+'\n')
    stamp(dest,[Path(__file__),HERE/'trace_compare.py',HERE/'inspect_delays.py',root/'inputs.sha256',
                rtl/'config.json',expected,actual,trial/'events.txt'])
    print(data,flush=True)

def bind(root,mode,full,out):
    dest=out/mode
    dest.mkdir(parents=True)
    trial=root/mode
    gate=full/mode
    cfg=json.loads((full/'config.json').read_text())
    assert cfg['recipe']['name']=='guard6' and cfg['recipe']['mode']=='wide_eq'
    result=json.loads((gate/'result.json').read_text())
    assert result['mode']==mode
    cmp=cone.compare(trial,gate)
    cmp.update(status=result['status'],error=result.get('error'))
    (dest/'compare.json').write_text(json.dumps(cmp,indent=2)+'\n')
    files=[Path(__file__),HERE/'cone.py',root/'inputs.sha256',trial/'samples.txt',gate/'samples.txt',gate/'result.json',full/'config.json']
    stamp(dest,files)
    print(cmp,flush=True)
    (dest/'failure').mkdir()
    diagnose.inspect(full,dest/'failure',mode)
    inspect_delays.audit(root,mode,gate,dest/'dynamic')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('trace',type=Path)
    p.add_argument('mode',choices=['slow-extra','fast-extra'])
    p.add_argument('out',type=Path)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--rtl',type=Path)
    g.add_argument('--full',type=Path)
    a=p.parse_args()
    if a.rtl: predict(a.trace.resolve(),a.mode,a.rtl.resolve(),a.out.resolve())
    else: bind(a.trace.resolve(),a.mode,a.full.resolve(),a.out.resolve())
