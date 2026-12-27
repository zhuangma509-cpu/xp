from experiment import *
sys.path.insert(0,str(A))
from prepare import expr
import re
def variants(tag):
    prime='dut/core/reads[7]_i_'+('3' if tag==tags[0] else '2')
    q='dut/core/returned[4]_i_1'
    return {'read':{prime},'return':{q},'both':{prime,q},'none':set(),'all':{'*'}}
def run_probe(tag,mode,trial):
    h=A/tag
    o=h/trial
    o.mkdir()
    assert int((CG/'memory.max').read_text())==2**31 and int((CG/'memory.swap.max').read_text())==0
    source='post_time.sdf' if mode=='slow_max' else 'post_time_fast.sdf'
    raw=(h/source).read_bytes()
    keep=variants(tag)[trial.split('_')[-1]]
    chunks=raw.split(b'\n(CELL ')
    gone=[]
    for i,v in enumerate(chunks[1:],1):
        k=v.split(b'(INSTANCE ',1)[1].split(b')',1)[0].decode().replace('\\','')
        if (k in keep or '*' in keep) and b'(PATHPULSE (50.0))' in v:
            gone.append(k)
            chunks[i]=v.replace(b'(PATHPULSE (50.0))',b'')
    if '*' not in keep:assert set(gone)==keep
    sdf=o/'probe.sdf'
    sdf.write_bytes(b'\n(CELL '.join(chunks))
    assert len(raw)-sdf.stat().st_size==len(gone)*len(b'(PATHPULSE (50.0))')
    for f in ('host.svh','host.mem'):shutil.copyfile(h/f,o/f)
    sv=(h/'trace.sv').read_text()
    cells=read(h/'map.json')['cells']
    toprobe=sorted(variants(tag)['read']|{'dut/core/reads[6]_i_1'}|(variants(tag)['return'] if 'overlap' in tag else set()))
    tail=['integer trans; initial trans=$fopen("changes.txt","w");']
    for k in toprobe:
        signals=[expr(k+'/'+p) for p in sorted(cells[k]['inputs'])+['O']]
        value='{'+','.join(signals)+'}'
        tail.append(f'always @({value}) $fdisplay(trans,"V %0t {k} %b",$time,{value});')
        tail.append(f'initial begin #0; $fdisplay(trans,"B %0t {k} %b",$time,{value}); end')
    sv=sv.replace('endmodule','\n'.join(tail)+'\nendmodule')
    (o/'trace.sv').write_text(sv)
    log=[h/'cone.v',h/'map.json',h/'inputs.sha256',h/'bench.sv',o/'host.svh',o/'host.mem',o/'trace.sv',G,A/'experiment.py',A/'inside.py',A/'perturb.py',h/source,sdf]
    (o/'inputs.sha256').write_text(''.join(digest(p)+'  '+os.path.relpath(p,o)+'\n' for p in log))
    flags=['-sdf'+mode.split('_')[1],'/check_course/dut='+str(sdf),'-transport_int_delays','-pulse_int_r','0','-pulse_r','0']
    print('begin',tag,mode,trial,len(gone),flush=True)
    execute(o,'net_compile',['xvlog',h/'cone.v',G])
    execute(o,'compile',['xvlog','--sv','trace.sv'])
    e=execute(o,'elaborate',['xelab','work.check_course','work.glbl','-L','simprims_ver','-L','unimacro_ver','-L','secureip',*flags,'-s','test','-mt','2'])
    assert e.count('SDF backannotation was successful')==1
    assert all('[XSIM 43-3431]' in l for l in e.splitlines() if l.startswith(('WARNING:','CRITICAL WARNING:')))
    r=execute(o,'simulate',['xsim','test','-runall'])
    assert r.count('TRACE_END')==1 and not re.search('(?im)^fatal:|^error:|^warning:|timing violation',r)
    neg=[q for q in r.splitlines() if 'CONTROL_MISMATCH' in q]
    orig=h/mode
    orig_eq=digest(orig/'state.txt')==digest(o/'state.txt')
    assert gone or orig_eq
    obs=(o/'samples.txt').read_text().splitlines()
    assert len(obs)==(7052 if 'orig' in tag else 7082)
    m=read(h/'map.json');en,wr=[m['drivers'].index(m['heads'][n]) for n in ('en','wr')]
    states=(o/'state.txt').read_text().splitlines()[6437::2]
    count=Counter(v[en]+v[wr] for v in states)
    out=dict(tag=tag,mode=mode,trial=trial,deleted=gone,controls=obs[-2:],readcounts=count,mismatches=neg[:4],matches_unchanged=orig_eq,peak=int((CG/'memory.peak').read_text()),events=(CG/'memory.events').read_text().splitlines())
    save(o/'summary.json',out)
    print('end',tag,trial,neg[:1],count,'same',orig_eq,flush=True)
if __name__=='__main__':
    subprocess.run(['sha256sum','--quiet','-c','libraries.sha256'],cwd=N,check=True)
    for pair in sys.argv[1:]:
        i,var=pair.split(':')
        run_probe(tags[int(i)],'slow_max','slow_'+var)
