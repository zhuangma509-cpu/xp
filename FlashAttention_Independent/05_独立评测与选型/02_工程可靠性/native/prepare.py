"""Use only the second-phase development fixtures. No archived outputs as goldens."""
from common_native import *
from gate304 import g,split_bus
gold=g.expected_bus
def prepare(tag,out):
    core,kind,period=part(tag)
    spec=identity(tag)
    if core=='B8':
        info={'name':'B8','cycles':350,'first':210,'mode':'base2',
              'order':[32*g+4*r+j for g in range(2) for j in range(4) for r in range(8)]}
    else:
        conf=D[core].parent/'config.json'
        info=read(conf)
        for name,h in info['sha256'].items():assert digest(D[core]/name)==h,name
        spec['config_source']=digest(conf)
    info.setdefault('recipe',dict(mode=info.get('mode'),name=core))
    assert info['recipe']['mode']==('base2' if core in {'B8','exact304'} else 'wide_eq')
    assert info['cycles']==CYC[core] and sorted(info['order'])==list(range(64))
    w=[]
    for i in range(64):w.append(max(w[-1]+1 if w else 194,info['first']+2*info['order'].index(i)))
    assert w[-1]==CYC[core]
    info.update(spec,short=True,writes=w,period_ps=period,tag=tag)
    g.expected_bus=split_bus if core in {'guard307','guard309','exact304','fast304'} else gold
    out.mkdir()
    g.reference(out,info)
    b=out/'bench.sv';s=out/'sample.svh'
    code=b.read_text().replace('PERIOD=14000',f'PERIOD={period}')
    samp=s.read_text()
    block=samp[samp.index('        if (track)'):samp.index('        #(PERIOD-IO);')]
    assert block.count('$fdisplay(ef,"E ')==1 and block.count('if (track)')==1
    # E must print before the first fatal, including when XSim schedules this
    # always block before the passive sampler. B and clock/reset are unchanged.
    decl=samp[samp.index('    integer ef;'):samp.index('    always @(posedge clk)')]
    code=code.replace('    reg [2047:0] seen;',decl+'    reg [2047:0] seen;')
    assert code.count('        t_edge=$time;')==1
    assert code.count('        $fclose(plan);')==1
    # Finish after the E paired with the final idle B, avoiding a finish/sampler race.
    code=code.replace('        $fclose(plan);','        @(posedge clk); #1;\n        $fclose(plan);')
    b.write_text(code.replace('        t_edge=$time;',block+'        t_edge=$time;'))
    s.write_text(samp.replace(block,'').replace(decl,''))
    if kind!='bare':
        from host import prepare_shell
        prepare_shell(tag,out,info)
    files=[*sources(tag),Path(__file__),N/'common_native.py',RC/'timing/fast304.py',OLD/'physical/gate_guard.py',
           *(ROOT/'02_数值计算/audit/unequal/base2'/(k+'.mem') for k in 'qkv')]
    if kind!='bare':files+=[N/'host.py',N/'host.sv']
    (out/'identity.sha256').write_text(''.join(f'{digest(f)}  {os.path.relpath(f,out)}\n' for f in files))
    return info
if __name__=='__main__':
    for tag in sys.argv[1:]:
        d=N/'fixtures'/tag
        d.parent.mkdir(exist_ok=True)
        info=prepare(tag,d)
        print(tag,info['nine_sources'],info['writes'][0],info['cycles'])
