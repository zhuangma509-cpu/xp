"""Fork the 307-cycle Wide guard. Keep every arithmetic operation and change only register boundaries."""
from pathlib import Path
import concurrent.futures as cf, difflib, shutil, subprocess, sys, json, gzip, re
from verify import ROOT, P, mark, load, sha, nine, SOURCES, bench
src=P/'recheck/split'
sys.path.insert(0,str(src))
import run as adapted, oracle, reset, challenge
from model import compute
name='guard309'
here=Path.cwd()
assert here.parent==ROOT
p=src/'guard'
d=here/name
design=d/'design'
def save(f,x):f.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def output(folder):
    return b''.join(f.read_bytes() for f in sorted(folder.glob('s*/actual.u16be')))
def build():
    parent=mark(p/'design')
    assert nine(parent)=='d3d8a917cd98f2d67eed0fe5351156ad52368e0f458e009be903f0180d0de3c7'
    for test in ('teacher','full','sweep'):assert load(p/test/'pass.json')['sha256']==parent
    shutil.copytree(p/'design',design)
    patches={'div.sv':{"PIPE_END=16'ha492":"PIPE_END=16'haaaa"},
             'direct4.sv':{'reg [7:0] live;':'reg [9:0] live;', '6 stages of exact division':'8 stages of exact division',
                 'ids[0:7]':'ids[0:9]', 'live[6:0]':'live[8:0]', 'kpipe<=7':'kpipe<=9', 'live[7]':'live[9]', 'ids[7]':'ids[9]'}}
    patch=''
    for f,changes in patches.items():
        path=design/'rtl'/f
        orig=text=path.read_text()
        for a,b in changes.items():
            assert a in text,a
            text=text.replace(a,b)
        path.write_text(text)
        patch+=''.join(difflib.unified_diff(orig.splitlines(True),text.splitlines(True),'guard/rtl/'+f,name+'/rtl/'+f))
    (d/'retime.diff').write_text(patch)
    h=mark(design)
    assert {f for f in h if h[f]!=parent[f]}=={'rtl/div.sv','rtl/direct4.sv'}
    m,_=compute(backend=12)
    assert (m['first_offer'],m['first_write'],m['cycles'])==(183,194,309)
    assert m['order']==load(p/'config.json')['order']
    assert m['writes']==bench.schedule(183,m['order'])[1]
    save(d/'schedule.json',m)
    cfg=dict(name=name,parent=nine(parent),mode='wide_eq',first=m['first_offer'],cycles=m['cycles'],order=m['order'],sha256=h)
    save(d/'config.json',cfg)
    print('REGISTER_CHANGE',nine(parent),nine(h),sha(d/'retime.diff'),flush=True)
    print('OFFER_WRITE_DONE',m['first_offer'],m['first_write'],m['cycles'],m['peak'],m['bypass'])
    return cfg
def test(config,kind,jobs):
    bench.test(name,config['mode'],config['first'],kind,config['order'],jobs,here)
    if kind=='full':
        stats=load(d/'full/pass.json')
        raw=output(d/kind)
        assert len(raw)==1341*1024
        ids=[int(l.split()[0]) for f in sorted((d/kind).glob('s*/plan.txt')) for l in f.read_text().splitlines() if int(l.split()[5])==0]
        ref=(p/'teacher/actual.u16be').read_bytes()
        assert ids[:1233]==list(range(1233))
        assert raw==b''.join(ref[i*1024:(i+1)*1024] for i in ids)
        assert stats['complete']==1341 and stats['cut']==96
        for sub in sorted((d/kind).glob('s[0-9][0-9]')):
            assert (sub/'sim.log').read_text().count('WINDOW ')==len((sub/'actual.u16be').read_bytes())//1024
    if kind=='teacher':
        raw=(d/kind/'actual.u16be').read_bytes()
        assert raw==(p/kind/'actual.u16be').read_bytes() and len(raw)==1233*1024
        assert gzip.decompress((d/kind/'cold.log.gz').read_bytes()).count(b'PASS: all 512 output words match golden (309 compute cycles)')==1233
def sweep():
    x,labs=reset.directed()
    reset.R=here
    reset.directed=challenge.directed=lambda:(x,labs)
    challenge.R=here
    reset.run(name,3)
    challenge.bare(name)
    out=d/'sweep'
    assert (out/'expected.u16be').read_bytes()==(p/'sweep/expected.u16be').read_bytes()==(d/'bare/actual.u16be').read_bytes()==(p/'bare/actual.u16be').read_bytes()
    for sd in sorted(out.glob('s[0-9][0-9]')):
        old=p/'sweep'/sd.name
        assert (sd/'plan.txt').read_bytes().startswith((old/'plan.txt').read_bytes())
        assert (sd/'actual.u16be').read_bytes().startswith((old/'actual.u16be').read_bytes())
    z=load(out/'pass.json')
    assert z['aborted']==616 and z['completed']==682 and z['immediate']==616
def main():
    c=build()
    test(c,'smoke',2)
    oracle.vectors(here/'oracle.mem',bench.data('wide_eq')[0])
    assert load(here/'oracle.json')==load(src/'oracle.json')
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        jobs=[pool.submit(test,c,'full',4),pool.submit(test,c,'teacher',4),pool.submit(sweep)]
        for f in jobs:f.result()
    assert mark(design)==c['sha256'] and nine(mark(p/'design'))==c['parent']
    save(d/'same_words.json',dict(full=1341*512,teacher=1233*512,sweep_common=678*512,sweep_added=4*512,bare=66*512,
       parent=c['parent'],nine=nine(c['sha256']),teacher_hash=sha(d/'teacher/actual.u16be')))
    print('WORD_MATCH',load(d/'same_words.json'))
if __name__=='__main__':main()
