"""Keep all stimuli and clocks fixed except the suppressed aborted-start pulse at tick 1541."""
from experiment import *
for tag in tags:
    h=A/tag;old=h/'slow_none';o=h/'skip_abort';o.mkdir()
    assert int((CG/'memory.max').read_text())==2**31 and int((CG/'memory.swap.max').read_text())==0
    shutil.copytree(old/'xsim.dir',o/'xsim.dir')
    for f in ('trace.sv','host.svh'):shutil.copyfile(old/f,o/f)
    seq=(old/'host.mem').read_text().splitlines(keepends=True)
    assert seq[1541].startswith('1 1 0 0 000 0000') and seq[3218].startswith('1 1 0 0 000 0000')
    seq[1541]='1 0'+seq[1541][3:]
    (o/'host.mem').write_text(''.join(seq))
    assert sum(u!=v for u,v in zip((old/'host.mem').read_bytes(),(o/'host.mem').read_bytes()))==1
    entries=[A/'history.py',A/'inside.py',old/'probe.sdf',old/'host.mem',o/'host.mem',o/'trace.sv',old/'inputs.sha256']+[g for g in sorted((old/'xsim.dir').rglob('*')) if g.is_file()]
    (o/'inputs.sha256').write_text(''.join(digest(p)+'  '+os.path.relpath(p,o)+'\n' for p in entries))
    r=execute(o,'simulate',['xsim','test','-runall'])
    assert r.count('TRACE_END')==1 and not re.search('(?im)^fatal:|^error:|^warning:|timing violation',r)
    obs=(o/'samples.txt').read_text().splitlines()
    assert len(obs)==(7052 if 'orig' in tag else 7082)
    ms=[line for line in r.splitlines() if 'CONTROL_MISMATCH' in line]
    late=[q for q in ms if int(q.split()[1].split('=')[1])>=3218]
    assert 'START 1541' not in r and 'START 3218' in r
    print(tag,len(ms),late[:2])
    save(o/'summary.json',dict(removed_at_tick=1541,mismatch_before_3218=len(ms)-len(late),after=len(late),first_after=late[:2],final=obs[-2:],peak=int((CG/'memory.peak').read_text())))
