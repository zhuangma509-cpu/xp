from run import *
if not __debug__: raise RuntimeError('Required assertions disabled')
root=HERE/sys.argv[1]
root.mkdir()
for core in ('guard6','guard307'):
    for kind in ('overlap','orig'):
        f=Frozen(f'{core}_{kind}_12')
        t=Traffic(f)
        out=root/f.tag
        out.mkdir()
        print(f.tag,len(t.req),'requests',flush=True)
        put(out/'inputs.json',dict(nine=f.nine,locked=f.seen,ancillary={p:sha((HERE/p).read_bytes()) for p in ['run.py','capture.sv','collect.py']}))
        execute(out,f,t)
        f.recheck()
        for p in ('capture.txt','requests.txt'):archive(out/p)
        print(f.tag,'capture complete',flush=True)
