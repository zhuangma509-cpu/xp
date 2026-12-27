"""Read-only spot check of the first original/overlap pair, limited to r1 func, slow_max and fast_min."""
from run import *
if not __debug__:raise RuntimeError('assertions required')
rows=[]
for tag in ('guard307_orig_12','guard6_overlap_12'):
    f=Frozen(tag)
    final=ENG/'physical/runs/r1'/tag/'final.dcp'
    for mode in ('func','slow_max','fast_min'):
        d=f.fixture/mode
        result=json.loads((d/'result.json').read_text())
        obs=(d/'samples.txt').read_text().splitlines()
        log=(d/'simulate.log').read_text()
        commands=(d/'commands.txt').read_text()
        rc=re.findall('# exit=(\\d+) ',commands)
        assert rc==['0']*4 and result['dcp_sha256']==sha(final.read_bytes())
        assert (d/'host.mem').read_bytes()==f.locked(f.fixture/'host.mem')
        assert (d/'bench.sv').read_bytes()==f.locked(f.fixture/'bench.sv')
        tick=None;want=got=None
        if mode=='func':
            assert obs==f.frozen_samples and result['status']=='PASS'
            assert (d/'output.mem').read_text().lower().split()==f.locked(f.fixture/'expected.mem').decode().lower().split()
            assert log.count('FINISHED')==1 and 'Fatal' not in log
        else:
            assert ('-sdfmin ' if mode=='fast_min' else '-sdfmax ') in commands
            sdf=ENG/'native/runs'/tag/'models'/('post_time_fast.sdf' if mode=='fast_min' else 'post_time.sdf')
            assert sha(sdf.read_bytes())==result['sdf_sha256']
            assert '-transport_int_delays -pulse_int_r 0 -pulse_r 0' in commands
            assert result['status']=='FAIL' and result['words']==0
            assert result['runtime_arc_coverage']=='UNPROVEN' and 'Fatal:' in log
            tick=next(i for i,r in enumerate(f.frozen_requests) if r[2:5]==['1','0','600'])
            assert len(obs)==(tick+1)*2 and obs[:-2]==f.frozen_samples[:tick*2]
            assert all(b.split()[-4:]==['1','0','0','0000'] for b in obs[-2:])
            assert all(obs[2*tick+j].split()[:8]==f.frozen_samples[2*tick+j].split()[:8] for j in range(2))
            want=f.frozen_requests[tick][-1];got='40000'
            assert f'Fatal: Boundary tick={tick} addr=600 B={got} E={got} want={want}' in log
        rows.append(dict(point=tag,mode=mode,status=result['status'],sim_exit=rc[-1],words=result['words'],
             first_bad_tick0=tick,expected=want,actual=got,end=result['end'],result_sha256=sha((d/'result.json').read_bytes()),
             raw_sha256=sha((d/'samples.txt').read_bytes())))
csvfile(HERE/sys.argv[1]/'native_pair.csv',[r for r in rows if r['mode']!='fast_min'])
csvfile(HERE/sys.argv[1]/'native_fast.csv',[r for r in rows if r['mode']=='fast_min'])
print('Checked r1 func, slow_max and fast_min for first two shell points')
