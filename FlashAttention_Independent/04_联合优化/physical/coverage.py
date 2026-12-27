"""Terminal SDF structure, paired-corner coverage and observable pin checks.
No file is rewritten. In-memory closure checks only bracket balance and record identity.
"""
from pathlib import Path
from collections import Counter,defaultdict
from annotations import graph,parser,PARSER
from xrun import stamp,digest
import argparse,re,json,hashlib

def h(keys):
    return hashlib.sha256(('\n'.join(map(str,sorted(keys)))+'\n').encode()).hexdigest()

def one(g,root,side):
    f=parser.File(str(root),side,'native',True)
    assert not any(g.compare(f))
    text=f.path.read_text(encoding='ascii')
    balanced=text+')\n'*len(f.levels)
    counts,opens,n,bounds=parser.split(balanced)
    assert not opens and counts==f.cnt and bounds==f.bounds
    blocks=text.split('\n(CELL ')[1:]
    extract=lambda block:block.split('(INSTANCE ',1)[1].split(')',1)[0].replace('\\','')
    assert extract(blocks[-1])=='' and '(CELLTYPE "flash_attention_top")' in blocks[-1]
    last=extract(blocks[-2])
    assert last and blocks[-2].count('(')+1==blocks[-2].count(')')
    lastwire=list(f.wire)[-1]
    assert g.wires[lastwire]==f.wire[lastwire][0]
    arcs={(n,p) for n,p,_ in f.arc}
    outs={n+'/'+bit for n,p,a in f.arc for bit in parser.expand(a)}
    checked={(n,p) for n,p,*_ in f.check}
    # Verify every non-tied data/control pin, every internal connection, every observed output.
    stats=Counter()
    per_model=defaultdict(Counter)
    missing=defaultdict(list)
    for sink,source in g.pins.items():
        if '/' in source and source not in outs: missing['source_no_output_arc'].append([source,sink])
        if '/' not in sink:
            stats['top_output_bits']+=1
            continue
        if source.startswith("1'b"): stats['tied']+=1; continue
        if source=='floating': stats['floating']+=1; continue
        cell,pin=sink.rsplit('/',1)
        model=g.cells[cell]
        kind='clock' if source=='clk' else 'internal' if '/' in source else 'top'
        stats[kind]+=1
        a=(cell,pin) in arcs
        pair=(cell,pin) in checked
        per_model[model]['nonconstant']+=1
        per_model[model]['iopath']+=int(a)
        per_model[model]['timingcheck']+=int(pair)
        if not a and not pair: missing['no_pin_arc_or_check'].append([source,sink])
        # FF controls, SRL, distributed RAM writes and DSP inputs are all tested by class.
        need=(model.startswith('FD') and pin!='C') or (model.startswith('SRL') and pin in ('CE','D'))
        need|=model.startswith('RAM') and (pin in ('WE','I') or pin.startswith(('WADR','ADR')))
        need|=model=='DSP48E1' and pin!='CLK'
        if need or pair:
            per_model[model]['checked_both_edges']+=int(f.both(cell,pin,'C' if model.startswith('FD') else 'CLK'))
            if not f.both(cell,pin,'C' if model.startswith('FD') else 'CLK'):
                missing['setuphold_both'].append([source,sink])
    width=[]
    period=[]
    for block in blocks[:-1]:
        key=extract(block)
        for rec,edge,clk in re.findall(r'\((WIDTH|PERIOD) \((pos|neg)edge (\S+)\) ',block):
            (width if rec=='WIDTH' else period).append((key,edge,clk))
    assert len(width)==f.cnt['WIDTH'] and len(period)==f.cnt['PERIOD']
    assert len(set(width))==len(width) and len(set(period))==len(period)
    assert {(k,'pos',p) for k,e,p in width}==set(period)
    assert len(width)==2*len(period)
    stat=dict(native_sha256=f.sha,open_blocks=f.struct['open_blocks'],in_memory_extra_closures=len(f.levels),
              balanced_keyword_changes=0,last_leaf=last,last_model=f.cell[last],last_arc=[a[1:] for a in f.arc if a[0]==last],
              last_checks=[a[1:] for a in f.check if a[0]==last],last_wire=[g.wires[lastwire],lastwire],
              wires=len(f.wire),leaves=len(g.cells),sources=dict(stats),pin_tallies=dict(per_model),
              width_period_cells=dict(Counter(f.cell[k] for k,e,p in period)),width=len(width),period=len(period),
              setuphold=f.cnt['SETUPHOLD'],issues={k:dict(count=len(v),first=v[:4]) for k,v in missing.items()},
              shape_hash=dict(cell=h(f.cell.items()),wire=h((s,d) for d,(s,t) in f.wire.items()),arc=h(f.arc),
                              setuphold=h(f.check),width=h(width),period=h(period)))
    print(side,stat['issues'],stat['sources'],stat['width_period_cells'],flush=True)
    return f.path,stat

def main(root,out):
    root=root.resolve()
    out.mkdir(parents=True)
    g=graph.Graph(str(root))
    a,slow=one(g,root,'slow')
    b,fast=one(g,root,'fast')
    data=dict(slow=slow,fast=fast,same_corner_keys=slow['shape_hash']==fast['shape_hash'])
    (out/'coverage.json').write_text(json.dumps(data,indent=2)+'\n')
    stamp(out,[Path(__file__),PARSER/'graph.py',PARSER/'sdf_audit.py',root/'post_time.v',a,b])
    print('same keys',data['same_corner_keys'],flush=True)
    if slow['issues'] or fast['issues'] or not data['same_corner_keys']: raise SystemExit(1)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('models',type=Path)
    p.add_argument('out',type=Path)
    args=p.parse_args()
    main(args.models,args.out)
