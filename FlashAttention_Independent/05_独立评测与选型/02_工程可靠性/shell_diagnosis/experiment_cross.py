from inside import *
tags=['guard6_orig_12','guard307_overlap_12']
import shutil,subprocess
CG=Path('/sys/fs/cgroup'+Path('/proc/self/cgroup').read_text().strip().split('::')[-1])
def run(tag,variant,trial,opts=()):
    h=A/tag
    o=h/trial
    o.mkdir()
    for f in ('host.svh','host.mem','trace.sv'):shutil.copyfile(h/f,o/f)
    assert int((CG/'memory.max').read_text())==2**31 and int((CG/'memory.swap.max').read_text())==0
    assert int((CG/'cpu.max').read_text().split()[0])<=2*int((CG/'cpu.max').read_text().split()[1])
    log=[h/'cone.v',h/'map.json',h/'inputs.sha256',h/'bench.sv',h/'host.svh',h/'host.mem',h/'trace.sv',G,A/'experiment_cross.py',A/'inside.py']
    flags=[]
    if trial.startswith('s') or trial.startswith('f') or variant in ('slow_max','fast_min'):
        sdf=h/('post_time.sdf' if variant=='slow_max' else 'post_time_fast.sdf')
        log.append(sdf)
        flags=['-sdf'+variant.split('_')[1],'/check_course/dut='+str(sdf),'-transport_int_delays','-pulse_int_r','0','-pulse_r','0']
    (o/'inputs.sha256').write_text(''.join(digest(p)+'  '+os.path.relpath(p,o)+'\n' for p in log))
    print('begin',tag,variant,trial,flush=True)
    execute(o,'net_compile',['xvlog',h/'cone.v',G])
    execute(o,'compile',['xvlog','--sv','trace.sv'])
    lib='simprims_ver' if variant!='uni' else 'unisims_ver'
    e=execute(o,'elaborate',['xelab','work.check_course','work.glbl','-L',lib,'-L','unimacro_ver','-L','secureip',*flags,'-s','test','-mt','2'])
    assert e.count('SDF backannotation was successful')==int(bool(flags))
    assert all('[XSIM 43-3431]' in l for l in e.splitlines() if l.startswith(('WARNING:','CRITICAL WARNING:')))
    r=execute(o,'simulate',['xsim','test',*opts,'-runall'])
    assert r.count('TRACE_END')==1 and not re.search('(?im)^fatal:|^error:|^warning:|timing violation',r)
    c=read(h/'map.json')
    def samples(file):return [l.lower().split() for l in file.read_text().splitlines()]
    n=N/'fixtures'/tag
    obs=samples(o/'samples.txt')
    ref=samples(n/(variant if flags else 'func')/'samples.txt')
    assert len(obs)==2*(3542 if 'orig' in tag else 3525)
    assert len(ref)>=len(obs)
    assert all(len(z)==len(c['drivers']) for z in (o/'state.txt').read_text().splitlines())
    diff=[i for i,q in enumerate(obs) if q!=ref[i][:11]]
    neg=[q for q in r.splitlines() if 'CONTROL_MISMATCH' in q]
    out=dict(tag=tag,trial=trial,variant=variant,status='TRACE_END',reference_rows=len(ref),rows=len(obs),prefix=diff[0] if diff else len(obs),diff_count=len(diff),failures=neg[:5],mismatch_count=len(neg),last_BE=obs[-2:],peak=int((CG/'memory.peak').read_text()),events=(CG/'memory.events').read_text().splitlines())
    print(out,flush=True)
    save(o/'summary.json',out)
if __name__=='__main__':
    subprocess.run(['sha256sum','--quiet','-c','libraries.sha256'],cwd=N,check=True)
    for arg in sys.argv[1:]:
        side,trial,point=arg.split(':')
        run(tags[int(point)],side,trial)
