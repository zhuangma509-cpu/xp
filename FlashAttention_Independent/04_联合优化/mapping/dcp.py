"""Read only the EDIF portion of existing Vivado 2025.2 synthesis checkpoints."""
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import re, subprocess

# Weights are for the observed Series-7 memory primitives only.
LUTRAM = {'RAM32M':4,'RAM64M':4,'RAM32X1D':2,'RAM32X1S':1,'RAM64X1D':2,'RAM64X1S':1}
def read_edif(path):
    with ZipFile(path) as archive:
        packed = archive.read('flash_attention_top.edf')
    raw = subprocess.run(['zstd','-q','-dc'],input=packed,stdout=subprocess.PIPE,check=True).stdout
    text = raw.decode('utf-8')
    assert text.startswith('(edif flash_attention_top')
    refs=defaultdict(list)
    mod=None
    cell = re.compile(r'^\s*\(cell (\S+) \(celltype ')
    target = re.compile(r'\(instance (?:\(rename )?(\S+).*?\(cellref (\S+) \(libraryref (\S+?)\)')
    for line in text.splitlines():
        if '(cell ' in line:
            mod=cell.match(line)[1]
        if '(instance ' not in line: continue
        match=target.search(line)
        assert mod and match,(path,line[:180])
        inst,typ,lib=match.groups()
        assert lib in ('hdi_primitives','work')
        refs[mod].append((inst,typ,lib))
    return refs,sha256(raw).hexdigest()
def group(name):
    if name in ('qa','kv','qm','km','vm','even_bank','odd_bank','result'):return 'QKV_ROB'
    if name=='weights' or name.startswith('pbank_'):return 'P'
    if name in ('first','second','partials'):return 'partial'
    if name in ('denom','fifo','score'):return name
    return 'other'
def inspect(case,dcp,total,residual):
    refs,edf_sha=read_edif(dcp)
    mem,subs,all_cells=Counter(),Counter(),Counter()
    def visit(mod,scope):
        for inst,typ,lib in refs[mod]:
            if lib=='work':
                assert typ in refs
                visit(typ,scope+'/'+inst)
                continue
            all_cells[typ]+=1
            if typ.startswith('RAM'):
                assert typ in LUTRAM
                name=inst.split('_reg',1)[0]
                mem[scope,name,typ]+=1
            if mod.startswith(('pv_merge','pv_quant')):
                subs[mod.split('__',1)[0],typ]+=1
    visit('flash_attention_top','top')
    other = sum(n for typ,n in all_cells.items() if typ.startswith('FD'))
    assert other==total[4] and all_cells['DSP48E1']==total[7],(case,other,total)
    parts=[]
    cost=Counter()
    for (path,bank,primitive),n in sorted(mem.items()):
        value=LUTRAM[primitive]*n
        parts.append(dict(case=case,path=path,memory=bank,primitive=primitive,count=n,lutram=value,group=group(bank)))
        cost[group(bank)]+=value
    assert sum(cost.values())==total[2],(case,cost,total)
    flat=Counter()
    for (_,kind),count in subs.items(): flat[kind]+=count
    hidden=dict(lut=sum(v for k,v in flat.items() if k.startswith('LUT')),
                ff=sum(v for k,v in flat.items() if k.startswith('FD')),dsp=flat['DSP48E1'])
    row=dict(case=case,**{k:cost[k] for k in ['QKV_ROB','P','denom','partial','fifo','score','other']},
             total=total[2],ff=other,dsp=total[7],pv_lut=hidden['lut'],pv_ff=hidden['ff'],pv_dsp=hidden['dsp'],
             residual_lut=residual[1],residual_ff=residual[4],residual_dsp=residual[7],
             path=str(dcp),sha256=sha256(dcp.read_bytes()).hexdigest(),edif_sha256=edf_sha)
    pv=[dict(case=case,module=k,cell=t,count=n) for (k,t),n in sorted(subs.items())]
    return row,parts,pv
