"""Adapt only the split-D read permutation, identify the fast recipe, and retain the strict gate_guard checks."""
from probe import P, g, timed, ref, xrun, sys, json, Path
import struct, datetime,runpy
src=P.parent/'impl/fast14/fast';split=P.parent/'split/fast'
gold=g.expected_bus
read=g.read_config
def config(args):
    assert args.short and not args.frozen and args.src.resolve()==src/'design'
    assert (src/'config.json').read_bytes()==(split/'config.json').read_bytes()
    info=read(args)
    for f,sha in info['sha256'].items():assert xrun.digest(split/'design'/f)==sha
    assert info['mode']=='wide_eq' and info['first']==178 and info['cycles']==304
    assert xrun.digest(src/'ooc/result.dcp')=='87be3662088594a6612a6e2b2a83368ffbfa6f3d376fd0da84b16f6ec3fae7fb'
    schedule,_=runpy.run_path(str(split.parent/'model.py'))['compute']()
    assert info['writes']==schedule['writes'] and info['writes'][0]==194 and info['order']==schedule['order']
    info['recipe']={'mode':info['mode'],'name':info['name']}
    return info
def split_bus(x,y):
    prior=list(gold(x,y))
    reads={}
    for t,w,addr,v in prior[:192]:
        assert w==0 and (addr&2047) not in reads
        reads[addr&2047]=(addr,v)
    words=struct.unpack('>1536H',x)
    seen=[]
    for n in range(192):
        if n<128:
            matrix,half=[(0,0),(1,0),(1,1),(0,1)][(n//16)%4]
            a=512*matrix+256*half+16*(n//64)+n%16
            stride=32
        else:
            a=1024+256*((n//8)%2)+32*(n%8)+8*((n-128)//16)
            stride=1
        ix=[a+j*stride for j in range(8)]
        addr,v=reads.pop(a)
        assert addr==sum(q<<(j*11) for j,q in enumerate(ix))
        assert v==sum(words[q]<<(j*16) for j,q in enumerate(ix))
        yield n+2,0,addr,v
        seen.extend(ix)
    assert not reads and sorted(seen)==list(range(1536))
    yield from prior[192:]
def reference(out,info):
    ref(out,info)
    for f in ['plan.txt','input.mem','expected.mem','sample.svh']:assert (out/f).read_bytes()==(P/'g6fast'/f).read_bytes()
    files=[Path(__file__),P/'probe.py',split.parent/'model.py',split/'config.json',src/'config.json',src/'ooc/inputs.json',src/'ooc/result.dcp',*[split/'design'/n for n in info['sha256']]]
    (out/'candidate.sha256').write_text(''.join(xrun.digest(p)+'  '+str(p.resolve())+'\n' for p in files))
if __name__=='__main__':
    g.read_config=config;g.reference=reference;g.timed=timed;g.expected_bus=split_bus
    print(datetime.datetime.now(),sys.argv,flush=True)
    try:g.main()
    finally:print(datetime.datetime.now(),flush=True)
