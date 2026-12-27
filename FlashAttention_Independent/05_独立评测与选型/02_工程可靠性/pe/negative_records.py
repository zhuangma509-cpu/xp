"""Development-only corruptions of a successful simulation log and raw file."""
import gzip, tempfile
import run as R

base=R.HERE/'dev'
name='fast304'
good=(base/name/'vvp.log').read_text()
params=R.config(name,R.check_sources()[name])
R.check_log(good,R.DEV,params)


def reject(what,fn,*args):
    try:
        fn(*args)
    except ValueError as e:
        print('reject',what,str(e)[:100])
        return
    raise RuntimeError(('unexpected pass',what))


for case,log in {
    'changed_id':good.replace('FRAME 200 ','FRAME 201 '),
    'no_first':good.split('\n',1)[1],
    'duplicate_pass':good.replace('PASS PE','PASS PE frames=16\nPASS PE'),
    'extra_warning':'WARNING: stale\n'+good,
    'missing_word':good.replace(' W=512',' W=511',1),
}.items():
    reject(case,R.check_log,log,R.DEV,params)
vectors=bytes.fromhex((base/'wide_eq'/'x.mem').read_text())
with gzip.open(base/name/'mac.raw.gz','rt') as f:
    records=[s for s in f if s.split()[1]=='0']
with tempfile.TemporaryDirectory(dir=R.HERE) as tmp:
    file=R.Path(tmp)/'test.gz'
    for case in ('unchanged','bad_identity','missing_cycle','unknown_product','duplicate_final_write','reorder_last_lanes'):
        lines=records.copy()
        if case=='bad_identity':
            lines[0]=lines[0].replace('M 0 1 ','M 200 1 ')
        if case=='missing_cycle':
            lines.pop(17)
        if case=='unknown_product':
            parts=lines[18].split()
            parts[-2]=parts[-2][:-1]+'x'
            lines[18]=' '.join(parts)+'\n'
        idx=next(i for i,s in enumerate(lines) if s.startswith('W 0 304 '))
        if case=='duplicate_final_write':
            lines.insert(idx,lines[idx])
        if case=='reorder_last_lanes':
            parts=lines[idx].split()
            a=int(parts[3],16)
            parts[3]=format((a>>22<<22)+((a&2047)<<11)+((a>>11)&2047),'022x')
            lines[idx]=' '.join(parts)+'\n'
        with gzip.open(file,'wt') as f:
            f.writelines(lines)
        args=(file,[0],vectors,19,16,1,304)
        if case=='unchanged':
            print('positive',R.audit(*args)['mac'])
        else:
            reject(case,R.audit,*args)
