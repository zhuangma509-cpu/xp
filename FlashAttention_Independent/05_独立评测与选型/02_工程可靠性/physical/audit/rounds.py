"""Release the idle dispatcher heap between rounds without touching a running build."""
import datetime,hashlib,json,os,subprocess,time,sys
from pathlib import Path
A=Path(__file__).resolve().parent
P=A.parent
os.chdir(P)
unit='fa05-physics.service'
cap=P/'max_parallel'
owner=A/'rounds.zero'
assert owner.read_text()=='0\n'
def sha(f):
    with f.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def emit(step,**kwargs):
    d=dict(time=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),step=step,**kwargs)
    with (A/'rounds.jsonl').open('a') as f:f.write(json.dumps(d,ensure_ascii=False)+'\n')
    print(d['time'],step,flush=True)
def freeze():
    manifest=P/'freeze.sha256'
    digest=sha(manifest)
    assert digest=='d3842042589a91855e36d2360e9e586855606732478928c1975a2e94fdd39947'
    for row in manifest.read_text().splitlines():
        h,f=row.split('  ')
        assert sha(P/f)==h
    return digest
def show():
    o=subprocess.run(['systemctl','--user','show',unit,'-p','ActiveState','-p','MainPID','-p','ControlGroup'],text=True,stdout=subprocess.PIPE)
    return dict(r.split('=',1) for r in o.stdout.splitlines() if '=' in r)
def detail():
    info=show()
    assert info['ActiveState']=='active'
    pid=int(info['MainPID'])
    assert pid>1
    live=(Path('/sys/fs/cgroup'+info['ControlGroup'])/'cgroup.procs').read_text().split()
    assert live==[str(pid)],live
    assert b'run_matrix.py' in Path(f'/proc/{pid}/cmdline').read_bytes()
    rss=next(l for l in Path(f'/proc/{pid}/status').read_text().splitlines() if l.startswith('VmRSS:'))
    return dict(pid=pid,rss_kib=int(rss.split()[1]),members=live)
def terminal(r):
    allfiles={}
    for j in plan[:15*r]:
        d=P/'runs'/j['id']
        record=json.loads((d/'done.json').read_text())
        assert record['id']==j['id']
        cmd=json.loads((d/'command.json').read_text())
        assert cmd['cmd']==j['cmd']
        allfiles[j['id']]={f:sha(d/f) for f in ('command.json','done.json','inputs.sha256','route.dcp','final.dcp') if (d/f).exists()}
        for file,key in [('route.dcp','route_sha256'),('final.dcp','final_sha256')]:
            assert allfiles[j['id']].get(file)==record.get(key)
    assert not any((P/'runs'/j['id']).exists() for j in plan[15*r:])
    return allfiles
def status():return json.loads((P/'status.json').read_text())
def empty(r):
    s=status()
    return not s['active'] and s['limit']==0 and s['pending']==45-15*r and all((P/'runs'/j['id']/'done.json').exists() for j in plan[:r*15])
def relaunch(oldpid):
    for i in range(10):
        info=show()
        if info.get('ActiveState')=='active' and int(info['MainPID'])!=oldpid:return
        if info.get('ActiveState') in ('inactive','failed',None):
            p=subprocess.run(['./launch.sh'])
            if p.returncode==0:return
        time.sleep(2)
    raise RuntimeError('dispatcher restart unavailable')
def cycle(r):
    last=P/'runs'/plan[15*r-1]['id']
    while not (last/'pid.json').is_file():time.sleep(5)
    if any((P/'runs'/j['id']).exists() for j in plan[15*r:]):
        emit('boundary_passed',round=r);return
    if cap.exists():
        emit('external_cap_left_in_place',round=r);return
    oldpid=None
    try:
        os.link(owner,cap)
        emit('admission_paused',round=r,final_started=plan[15*r-1]['id'],freeze=freeze(),status=status())
        while not empty(r):
            if not cap.samefile(owner) or cap.read_text()!='0\n':raise RuntimeError('operator override')
            if any((P/'runs'/j['id']).exists() for j in plan[15*r:]):return
            time.sleep(5)
        # Two idle samples, no child process, exact terminal records for all preceding jobs.
        time.sleep(5)
        assert empty(r) and cap.samefile(owner)
        before=terminal(r)
        state=detail()
        oldpid=state['pid']
        assert empty(r) and cap.samefile(owner) and cap.read_text()=='0\n'
        emit('idle_verified',round=r,**state,freeze=freeze(),status=status(),files=before)
        subprocess.run(['systemctl','--user','stop',unit],check=True)
        emit('idle_stopped',round=r,pid=oldpid)
        relaunch(oldpid)
        for _ in range(30):
            time.sleep(2)
            try:
                after=detail()
                if empty(r) and after['pid']!=oldpid and (P/'status.json').stat().st_mtime>cap.stat().st_ctime:break
            except (AssertionError,KeyError,FileNotFoundError):pass
        else:raise RuntimeError('idle restart did not validate')
        chk=terminal(r)
        assert before==chk
        emit('restarted_identical',round=r,**after,freeze=freeze(),status=status(),same_hashes=len(chk))
    finally:
        if cap.exists() and cap.samefile(owner) and cap.read_text()=='0\n':
            cap.unlink()
            emit('admission_restored',round=r,upper_limit=3)
        if oldpid and show().get('ActiveState') in ('inactive','failed',None):relaunch(oldpid)
assert __debug__
plan=json.loads((P/'plan.json').read_text())['jobs']
assert len(plan)==45
emit('observer_start',freeze=freeze(),script=sha(Path(__file__)))
for rnd in (1,2):cycle(rnd)
emit('observer_complete')
