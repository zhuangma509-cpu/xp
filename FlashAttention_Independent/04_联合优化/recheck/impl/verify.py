"""Isolated reconstruction with the archived recipe; TMP stays out of control/tmp."""
from pathlib import Path
import os, sys, hashlib, json, csv, tempfile, types, gzip, re
import audit, assemble, bench, ooc, rebuild, period
from ooc import P, SOURCES, mark, sha
ROOT=Path(__file__).resolve().parent
def localtmp(*,dir):
    assert dir == P/'control/tmp'
    return tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
def load(p):return json.loads(p.read_text())
def nine(h):
    return hashlib.sha256(b''.join(bytes.fromhex(h[k]) for k in SOURCES)).hexdigest()
def restore(key,kind='smoke',jobs=2):
    here=Path.cwd()
    assert here.parent==ROOT
    assemble.tempfile=types.SimpleNamespace(TemporaryDirectory=localtmp)
    a=P/'results'/key; d=here/key/'design'
    tab=next(r for r in csv.DictReader((P/'00_交接/03_实验与任务状态.csv').read_text().splitlines()) if r['任务名称']=='整核 '+key)
    cfg=load(a/'config.json')
    m=mark(a/'design')
    assert m==cfg['sha256']==load(a/'full/pass.json')['sha256'] and nine(m)==tab['九源SHA256']
    print('ARCHIVE',key,nine(m),flush=True)
    if (a/'ooc/inputs.json').is_file():
        prev=load(a/'ooc/inputs.json')
        assert m==prev['sha256'] and prev['EXP_MODE']==1
        assert all(sha(a/'design/vivado'/f)==v for f,v in prev['tcl'].items())
        if key=='ecoPlain':
            h=sha(a/'ooc/route.dcp');print('ARCHIVED_ROUTE',h)
            assert h=='1ed7509c065b1c57a78b12a854dee2bd3bb6480cc1194862de1d1f71a0b7d67f'
        else:
            assert sha(a/'ooc/result.dcp')==tab['最终DCP_SHA256']
    rebuild.restore(here,key,set())
    assert mark(d)==m and load(here/key/'config.json')==cfg
    bench.test(key,cfg['recipe']['mode'],cfg['first'],kind,cfg['order'],jobs,root=here)
    if kind=='teacher':
        old=b''.join(p.read_bytes() for p in sorted((a/'full').glob('s*/actual.u16be')))[:1233*1024]
        b=here/key/'teacher'
        assert len(old)==1233*1024 and (b/'actual.u16be').read_bytes()==old
        t=gzip.decompress((b/'cold.log.gz').read_bytes()).decode()
        assert t.count('PASS: all 512 output words match golden')==1233
        assert t.count('order=strict')==1233
        print('TEACHER_EQ_ENHANCED',key,sha(b/'actual.u16be'),len(old)//2)
    return d
if __name__=='__main__':
    key,task=sys.argv[1:3]
    d=restore(key,'teacher' if task=='teacher' else 'smoke',int(sys.argv[3]) if len(sys.argv)>3 else 2)
    if task=='teacher':sys.exit(0)
    if task=='14':
        assert ooc.run(key,root=Path.cwd())
        out=d.parent/'ooc'
    elif task=='12':
        period.T=Path.cwd()
        period.build(key,12)
        out=d.parent/'fresh12/ooc'
    else: raise ValueError(task)
    period.check(out/'p14/active.xdc',out/'p14/checks.rpt',int(task))
    x=audit.timing(out/'reopen/route_timing.rpt')
    assert x==audit.timing(out/'p14/extended.rpt')
    print('REOPEN',key,task,sha(out/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
