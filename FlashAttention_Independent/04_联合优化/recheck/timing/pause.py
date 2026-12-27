"""Pause only this directory's in-memory queue before the second xelab launch. Do not signal a simulator or unrelated process."""
import os,sys,signal,time,datetime
from pathlib import Path
p=Path(__file__).resolve().parent
ident=int(sys.argv[1]);proc=Path('/proc')/str(ident)
def check():
    assert (proc/'cwd').resolve()==p
    cmd=(proc/'cmdline').read_bytes().split(b'\0')
    assert cmd[3:6]==[b'probe.py',b'--out',b'rapid'] and cmd[-4:-1]==[b'--runs',b'func',b'slow-extra']
    assert not (p/'rapid/slow-extra/elaborate.log').exists()
check()
if sys.argv[2]=='hold':
    print(datetime.datetime.now(),'monitoring',ident,flush=True)
    while True:
        check()
        cf=p/'rapid/slow-extra/commands.txt'
        if cf.exists() and cf.read_text().count('# exit=0')==2:
            assert (p/'rapid/func/result.json').is_file()
            assert not (proc/'task'/str(ident)/'children').read_text().strip()
            check()
            os.kill(ident,signal.SIGSTOP)
            print(datetime.datetime.now(),'HOLDS only pending slow-extra xelab',ident,flush=True)
            break
        time.sleep(0.5)
elif sys.argv[2]=='resume':
    check()
    os.kill(ident,signal.SIGCONT)
    print(datetime.datetime.now(),'resumed',ident)
elif sys.argv[2]=='cancel':
    check()
    assert 'T (stopped)' in (proc/'status').read_text()
    os.kill(ident,signal.SIGTERM)
    os.kill(ident,signal.SIGCONT)
    print(datetime.datetime.now(),'pending task removed before xelab',ident)
else:raise ValueError(sys.argv[2])
