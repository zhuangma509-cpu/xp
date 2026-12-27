"""Separate replay with an explicit isolated transition of the selected input before each case."""
from runner import *
check()
ref=A/'challenge'
assert sha(ref/'predictions.json')=='d35955531844323a11e3be7ca233bb6d079eec96868378e2f2b58c933cc78254'
plan=json.loads((ref/'predictions.json').read_text())
todo=[ref/r['name'] for r in plan]+[A/'mux/x_slow_max_50',A/'mux/x_fast_min_50']
for stage in todo:
    inp=(stage/'bench.v').read_text()
    assert inp.count('i1=sl;')==1
    mid='rise' if stage.name.endswith('opp_1') else '!rise'
    # Start the selected input at its final value. Then drive only this pin into the desired initial state.
    pre=f'i1=sl; #1000; i0=sl ? rise : {mid}; i2=sl ? {mid} : rise; #1000;'
    src=inp.replace('i1=sl;',pre)
    d=B/stage.name;d.mkdir()
    (d/'bench.v').write_text(src)
    shutil.copyfile(stage/'sample.sdf',d/'sample.sdf')
    xrun(d,'min' if 'fast_min' in stage.name else 'max')
