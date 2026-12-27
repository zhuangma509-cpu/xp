"""Local address diagnosis. Read-only imports from the verified Phase 2 reader and runner."""
from pathlib import Path
import os,sys,shutil,datetime,hashlib,re,json,collections,csv,itertools
A=Path(__file__).resolve().parent
N=A.parent/'native'
P=A.parents[2]; H=P/'04_联合优化/physical'; T=H.parent/'recheck/timing'
tag='guard307_bare_11p5'; native=N/'runs'/tag; fixture=N/'fixtures'/tag
sys.path[:0]=[str(H),str(T)]
from xrun import LIBS,TRANSPORT,EXTRA,SRC,stamp,digest,run,trim
from annotations import graph,PARSER
graph.PORT=re.compile(r'\.([^(\s]+)\s*\(((?:[^()]|\(null\))*)\)')
import cone,trace_all
assert __debug__ and sys.dont_write_bytecode and Path.cwd()==A
def read(path): return json.loads(path.read_text())
def write(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def log(*args):print(datetime.datetime.now().isoformat(timespec='seconds'),*args,flush=True)
def src_sdf(side): return 'post_time'+('_fast' if side=='fast' else '')+'.sdf'
def timed(out,name,args):
    return run(out,name,['/usr/bin/time','-v','-o',name+'.usage',*args])
def elaborate(out,net,bench,sdf,field,opts=None,top='check_course'):
    assert out.resolve().is_relative_to(A)
    timed(out,'net',['xvlog',net,SRC/'glbl.v'])
    if bench is not None:timed(out,'bench',['xvlog','--sv',bench])
    opts=TRANSPORT+EXTRA if opts is None else opts
    body=timed(out,'elab',['xelab','work.'+top,'work.glbl',*LIBS,'-sdf'+field,f'/{top}/dut={sdf}',*opts,'-s','test','-mt','2'])
    assert body.count('SDF backannotation was successful')==1
    assert all('43-3431' in l for l in body.splitlines() if l.startswith(('CRITICAL WARNING:','WARNING:')))
    assert 'Compiling module simprims_ver.' in body
def simulate(out,name='sim',args=(),marker='CONE_END'):
    body=timed(out,name,['xsim','test',*args,'-runall'])
    assert body.count(marker)==1 and not re.search(r'Fatal:|Timing violation|^CRITICAL WARNING:|^ERROR:',body,re.M)
    return body
def checkhash(f):
    for line in f.read_text().splitlines():
        sha,name=line.split('  ',1)
        assert digest(f.parent/name)==sha,(name,sha)
def clk(period):return 168000+period//2
def endcase(out):
    assert out.resolve().is_relative_to(A)
    trim(out)
def rows(path):return [l.lower().split() for l in path.read_text().splitlines()]
