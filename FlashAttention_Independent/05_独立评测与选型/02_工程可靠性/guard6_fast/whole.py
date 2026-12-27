"""Re-run the historical failing Fast MIN condition, adding read-only hierarchical monitors."""
from pathlib import Path
import sys,os,re,collections,json,shutil
P=Path(__file__).resolve().parent
OLD=P.parents[2]/'04_联合优化'
sys.path.insert(0,str(OLD/'physical'))
import gate_guard as g, xrun
import graph
src=OLD/'results/guard6/design'
models=OLD/'results/guard6/probe'
base=OLD/'physical/gate_g6_fast-paired'
probe=OLD/'physical/paired_monitor/bench.sv'
mode='fast-paired'
class Setup:
    frozen=False
    short=True
    src=src
def prepare(root):
    root.mkdir()
    cfg=json.loads((base/'config.json').read_text())
    info=g.read_config(Setup())
    assert all(cfg[k]==v for k,v in info.items())
    assert cfg['dcp']==xrun.digest(src.parent/'ooc/result.dcp')==(models/'input.sha256').read_text().split()[0]
    assert cfg['model_dir']==str(models)
    for a in (base/mode/'inputs.sha256').read_text().splitlines():
        h,p=a.split('  ')
        assert xrun.digest(base/mode/p)==h,p
    core=(base/'bench.sv').read_text()
    bench=probe.read_text()
    assert bench.startswith(core.split('endmodule')[0]) and core.count('endmodule')==bench.count('endmodule')==1
    for f in ('config.json','input.mem','plan.txt','sample.svh','expected.mem','expected_bus.txt','annotations.json'):
        shutil.copyfile(base/f,root/f)
    net=graph.Graph(str(models)); taps={}
    def esc(s):return s if re.fullmatch('[a-zA-Z_$][a-zA-Z0-9_$]*',s) else chr(92)+s+' '
    additions=['`ifndef RTL','integer tout; initial tout=$fopen("nodes.txt","w");']
    def at(c):return 539000+14000*c
    for cell,kind in net.cells.items():
        if not (cell.startswith('core/math[2].unit/') or cell.startswith('core/math[2].history/') or re.fullmatch(r'core/packdata_reg\[(9[6-9]|10[0-9]|11[01])\]',cell)):continue
        if kind=='CARRY4':fields='CI CYINIT DI S CI_in CYINIT_in DI_in S_in CO_fb O CO'
        elif kind=='FDRE':fields='C CE R D Q'
        elif kind=='SRL16E':fields='CLK CE D Q'
        elif kind.startswith('LUT'):fields=' '.join('I'+str(i) for i in range(int(kind[-1])))+' O'
        else:continue
        idx=str(len(taps))
        pins=fields.split()
        taps[idx]=dict(cell=cell,kind=kind,pins=pins)
        path='dut.'+'.'.join(esc(k) for k in cell.split('/'))+'.'
        params=','.join(path+n for n in pins)
        fmt=' %b'*len(pins)
        first,end=(165,323) if kind=='CARRY4' else (248,262)
        if 'packdata_reg[' in cell:first,end=248,274
        transition=','.join(path+n for n in pins if n not in ('C','CLK'))
        additions.append(f'always @({transition}) if($time>={at(first)} && $time<={at(end)}) $fdisplay(tout,"E %0t {idx}{fmt}",$time,{params});')
        additions.append(f'always @(posedge clk) if($time>={at(first)} && $time<={at(end)}) $fdisplay(tout,"Q %0t {idx}{fmt}",$time,{params});')
    additions.append('`endif')
    assert sum(t['kind']=='CARRY4' for t in taps.values())==117
    print('probes',collections.Counter(t['kind'] for t in taps.values()))
    (root/'nodes.json').write_text(json.dumps(taps,indent=1))
    (root/'bench.sv').write_text(bench.replace('endmodule','\n'.join(additions)+'\nendmodule'))
    files=[Path(__file__),P/'env.sh',P/'start.sh',P/'launch.sh',Path(g.__file__),Path(xrun.__file__),Path(graph.__file__),base/'bench.sv',base/mode/'result.json',base/mode/'inputs.sha256',base/'expected.mem',base/'expected_bus.txt',probe,root/'nodes.json',root/'bench.sv',src.parent/'ooc/result.dcp',src/'design.xdc',src/'synth.f',models/'input.sha256',xrun.SRC/'unisims/CARRY4.v']
    for suffix in ['rlx','sdbl','sdbx']:
        files.append(xrun.SRC.parents[1]/'xsim/verilog/simprims_ver'/('simprims_ver.'+suffix))
    xrun.stamp(root,files)
def main():
    r=P/sys.argv[1]
    prepare(r)
    a=g.run_mode(r,src,models,'rtl',4)
    assert a['status']=='PASS'
    b=g.run_mode(r,src,models,mode,4)
    (r/'summary.json').write_text(json.dumps([a,b],indent=1)+'\n')
    old=json.loads((base/mode/'result.json').read_text())
    same={f:xrun.digest(r/mode/f)==xrun.digest(base/mode/f) for f in ('input.mem','plan.txt','sample.svh','samples.txt','output.mem','bus.txt')}
    ok=(b['status']=='FAIL' and b.get('error')==old['error'] and all(same.values()))
    print('same',same,'reproduced',ok)
    (r/'reproduction.json').write_text(json.dumps(dict(qualification=False,reproduced=ok,matching=same),indent=2)+'\n')
    assert ok
if __name__=='__main__':main()
