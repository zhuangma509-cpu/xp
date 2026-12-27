"""Extract by original ordinal, preserve headers, names, pin arcs and top-cell placement."""
from runner import *
import sys
check()
for p in ['lane.v','probes.vh','checks.v']:
    shutil.copyfile(A/p,B/p)
targets=['active_i_1','active_reg','core/math[3].history/addend_reg[2]','core/math[3].history/c[3]_i_3','valid_reg[9]','valid[9]_i_1']
heads=['head_reg[1]','head_reg[2]']
select=['active_i_1/O active_reg/D','core/math[3].history/addend_reg[2]/Q core/math[3].history/c[3]_i_3/I0','valid_reg[9]/Q valid[9]_i_1/I5']
delta=[1111,2222,3333]
def locate(path):
    raw=path.read_text()
    parts=raw.split('(CELL \n')
    header=parts[0]
    assert header.endswith('(TIMESCALE 1ps)\n')
    cells={}
    for b in parts[1:-1]:
        n=re.search(r'\(INSTANCE (\S*)\)',b).group(1).replace(chr(92),'')
        if n in targets+heads:
            assert n not in cells
            cells[n]='(CELL \n'+b
    assert set(cells)==set(targets+heads)
    last='(CELL \n'+parts[-1]
    prefix=last[:last.index('      (INTERCONNECT')]
    wires=last[len(prefix):].splitlines(keepends=True)
    assert len(wires)==74626 and wires.pop()==')\n'
    three=[wires[i] for i in (0,len(wires)//2,-1)]
    for l,x in zip(three,select):
        assert '(INTERCONNECT '+x+' ' in l.replace(chr(92),'')
    return header,cells,prefix,three
def shift(t,n):
    return re.sub(r'\d+\.\d+',lambda m:f'{float(m.group(0))+n:.1f}',t)
slow=locate(M/'post_time.sdf')
fast=locate(M/'post_time_fast.sdf')
def prepare(corner,style):
    header,orig,prefix,wires=(fast if corner.startswith('fast') else slow)
    cells=orig.copy()
    src=(B/'lane.v').read_text()
    if 'probe' in style:src=src.replace('// optional passive probes',(B/'probes.vh').read_text())
    if 'checks' in style:
        if 'swap' in style:
            a,b=heads
            r=''.join([q for q in cells[b].splitlines(keepends=True) if '(WIDTH ' in q or '(PERIOD ' in q])
            assert len(r.splitlines())==3
            cells[b]=cells[b].replace(r,'')
            assert cells[a].endswith('    )\n)\n')
            cells[a]=cells[a][:-8]+r+'    )\n)\n'
        if 'adjust' in style:
            for key in heads:
                cells[key]=''.join(re.sub(r'\([0-9:.]+\)\)$','(700.0:700.0:700.0))',l) if '(WIDTH ' in l else l for l in cells[key].splitlines(keepends=True))
        return (B/'checks.v').read_text(),header+''.join(cells[n] for n in heads)+')\n'
    if 'shift' in style:
        wires=[shift(wires[i],delta[i] if 'solo' not in style or str(i) in style else 0) for i in range(3)]
    if 'arc' in style:
        for idx,key in [(0,targets[1]),(1,targets[3]),(2,targets[5])]:
            pin=['C Q','I0 O','I5 O'][idx]
            cells[key]=''.join(shift(l,[151,263,379][idx]) if '(IOPATH '+pin+' ' in l else l for l in cells[key].splitlines(keepends=True))
    if 'badcell' in style:
        cells[targets[1]]=cells[targets[1]].replace('(INSTANCE active_reg)','(INSTANCE no_such_instance)')
    if 'badwire' in style:
        wires=wires.copy()
        wires[-1]=wires[-1].replace(r'valid\[9\]_i_1/I5','no_such_instance/I5')
    if 'badpin' in style:
        wires=wires.copy()
        wires[-1]=wires[-1].replace('/I5','/no_such_pin')
    if 'cut' in style:
        wires=wires.copy()
        wires[-1]=wires[-1][:40]
    sdf=header+''.join(cells[n] for n in cells if n in targets)+prefix+''.join(wires)
    if 'cut' not in style:sdf+=')\n'
    if 'open' not in style and 'cut' not in style:sdf+=')\n)\n)\n'
    return src,sdf
for case in sys.argv[1:]:
    corner,style=case.split('-',1)
    assert corner in ('slow_max','slow_min','fast_min','fast_max')
    d=B/case;d.mkdir()
    src,sdf=prepare(corner,style)
    (d/'sample.sdf').write_text(sdf)
    (d/'bench.v').write_text(src)
    args=[]
    if 'bypass' in style:args.append('-nosdfinterconnectdelays')
    if 'quiet' in style:args.append('-notimingchecks')
    if 'xform' in style:args.append('-transform_timing_checkers')
    xrun(d,corner.split('_')[1],extra=args,annotate='none' not in style)
