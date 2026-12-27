"""Audit each original frame by planned ID and replay all 307-cycle plans on the 309 RTL."""
from verify import P,ROOT,load,mark,sha,nine,bench,SOURCES
from pathlib import Path
import concurrent.futures as cf
import shutil,sys,hashlib,json,gzip,re
a=P/'recheck/split/guard'; b=ROOT/'g309/guard309'
def read_ids(folder):
    plan=[list(map(int,l.split())) for l in (folder/'plan.txt').read_text().splitlines()]
    return plan,[r[0] for r in plan if r[5]==0]
def concat(folder):
    return b''.join(f.read_bytes() for f in sorted(folder.glob('s*/actual.u16be')))
def prove(folder,reference,count):
    ids=[];n=0
    for sub in sorted(folder.glob('s[0-9][0-9]')):
        plan,ok=read_ids(sub)
        log=(sub/'sim.log').read_text()
        assert log.count('WINDOW ')==len(ok)
        assert log.count(f'END {len(ok)} {len(plan)-len(ok)}\n')==1
        actual=(sub/'actual.u16be').read_bytes()
        assert actual==b''.join(reference[i*1024:(i+1)*1024] for i in ok)
        ids+=ok; n+=len(ok)
    assert n==count
    return ids
def match():
    h=mark(b/'design'); parent=mark(a/'design')
    assert nine(h)=='58a01d4cb453ee47a9c64ea656c88fb5e7a1e3a5e54eaa4eac0b8b79f212cb4e'
    assert load(b/'config.json')['parent']==nine(parent)
    for c in (a,b):
        for kind in ('teacher','full','sweep','smoke'):assert load(c/kind/'pass.json')['sha256']==mark(c/'design')
    teacher=(a/'teacher/actual.u16be').read_bytes()
    assert len(teacher)==1233*1024 and teacher==(b/'teacher/actual.u16be').read_bytes()
    assert gzip.decompress((b/'teacher/cold.log.gz').read_bytes()).count(b'PASS: all 512 output words match golden (309 compute cycles)')==1233
    u=prove(a/'full',teacher,1341);v=prove(b/'full',teacher,1341)
    diff=[(i,r,s) for i,(r,s) in enumerate(zip(u,v,strict=True)) if r!=s]
    assert u[:1233]==v[:1233]==list(range(1233)) and [q[0] for q in diff]==list(range(1329,1341))
    assert concat(a/'full')[:1329*1024]==concat(b/'full')[:1329*1024]
    directed=(a/'bare/actual.u16be').read_bytes()
    assert len(directed)==66*1024 and directed==(b/'bare/actual.u16be').read_bytes()
    prove(a/'sweep',directed,678);prove(b/'sweep',directed,682)
    for sd in sorted((b/'sweep').glob('s[0-9][0-9]')):
        prev=a/'sweep'/sd.name
        assert (sd/'plan.txt').read_bytes().startswith((prev/'plan.txt').read_bytes())
        assert (sd/'actual.u16be').read_bytes().startswith((prev/'actual.u16be').read_bytes())
    print('BY_ID_OK',len(v),len(directed)//1024,diff)
    here=Path.cwd()
    dest=here/'guard309/full'
    dest.mkdir(parents=True)
    for f in ('bench.sv','probe.sv'):shutil.copyfile(b/'full'/f,dest/f)
    shutil.copyfile(b.parent/'oracle.mem',here/'oracle.mem')
    assert sha(here/'oracle.mem')==load(P/'recheck/split/oracle.json')['sha256']
    files=[b/'design'/f for f in SOURCES]+[bench.B/'tb/simple_sram_8port.v',dest/'bench.sv',dest/'probe.sv']
    bench.run(dest,['iverilog','-g2012','-s','bench','-s','probe','-o','replay.vvp',*files],dest/'compile.log')
    x,y=bench.data('wide_eq')
    def one(source):
        sub=dest/source.name
        sub.mkdir()
        shutil.copyfile(source/'plan.txt',sub/'plan.txt')
        plan,ok=read_ids(sub)
        for n,data in [('qkv',x),('expected',y)]:
            bench.mem(sub/(n+'.mem'),data[[r[0] for r in plan]])
        bench.run(sub,['vvp','-N',dest/'replay.vvp','+PLAN=plan.txt','+QKV=qkv.mem','+EXPECT=expected.mem',f'+TOTAL={len(plan)}'],sub/'sim.log')
        raw=bytes.fromhex((sub/'actual.mem').read_text())
        assert raw==(source/'actual.u16be').read_bytes()==y[ok].astype('>u2').tobytes()
        (sub/'actual.u16be').write_bytes(raw)
        (sub/'bus.log.gz').write_bytes(gzip.compress((sub/'bus.log').read_bytes(),2,mtime=0))
        for f in ['qkv.mem','expected.mem','actual.mem','bus.log']:(sub/f).unlink()
    with cf.ThreadPoolExecutor(max_workers=4) as ex:list(ex.map(one,sorted((a/'full').glob('s[0-9][0-9]'))))
    assert prove(dest,teacher,1341)==u and concat(dest)==concat(a/'full')
    assert mark(b/'design')==h
    payload=dict(nine=nine(h),parent=nine(parent),teacher_words=len(teacher)//2,full_words=len(concat(dest))//2,
      sweep_words=len(concat(b/'sweep'))//2,sweep_common_frames=678,bare_frames=66,changed_recovery_ids=diff,
      exact_plan_hash=hashlib.sha256(concat(dest)).hexdigest(),teacher_hash=sha(a/'teacher/actual.u16be'))
    (here/'same_words.json').write_text(json.dumps(payload,indent=2))
    print('MATCH_IDENTICAL_PLAN',payload)
if __name__=='__main__':match()
