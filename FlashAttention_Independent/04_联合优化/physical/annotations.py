"""Cross-check the actual Vivado timing netlist with both native SDF files.
This is a textual completeness test. Dynamic use of individual arcs remains separate.
"""
from pathlib import Path
from collections import Counter
import argparse,sys,json
from xrun import HIST,HERE,stamp,digest
PARSER=HIST/'research/sdf'
sys.path.insert(0,str(PARSER))
import graph,sdf_audit as parser

def check(models,output):
    if not __debug__: raise ValueError('Use Python without -O')
    models=models.resolve()
    tag=str(models)
    circuit=graph.Graph(tag)
    files=[Path(__file__),PARSER/'graph.py',PARSER/'sdf_audit.py',models/'post_time.v']
    summary={'netlist':digest(models/'post_time.v'),'leaf_cells':len(circuit.cells),
             'internal_wires':len(circuit.wires),'models':dict(Counter(circuit.cells.values())),
             'top_clock_loads':sum(v=='clk' for v in circuit.pins.values()),
             'top_other_loads':sum(v in circuit.ports_in-{'clk'} for v in circuit.pins.values()),
             'top_outputs':len(circuit.ports_out)}
    for corner in ['slow','fast']:
        sdf=parser.File(tag,corner,'native',full=True)
        files.append(sdf.path)
        differences=circuit.compare(sdf)
        if any(differences): raise ValueError(f'{corner} netlist/SDF mismatch')
        ff=parser.register(sdf)
        kinds=Counter(circuit.cells.values())
        if ff['all_ff_cq']!=sum(n for k,n in kinds.items() if k.startswith('FD')):
            raise ValueError('FF C -> Q coverage')
        for pin in ['D','CE','R','S']:
            if ff['link'+pin]!=ff['verified'+pin]: raise ValueError('FF timing check '+pin)
        dsps={key for key,kind in circuit.cells.items() if kind=='DSP48E1' and key.startswith('core/array/')}
        if len(dsps)!=64: raise ValueError(f'DSP count for array={len(dsps)}')
        low=[(n,f'{p}[{k}]') for n in dsps for p in ('A','B') for k in range(16)]
        absent=[n+'/'+p for n,p in low if n+'/'+p not in sdf.wire]
        untested=[n+'/'+p for n,p in low if not sdf.both(n,p,'CLK')]
        fields={k:v for k,v in sdf.struct.items() if k not in ('design','corner','export')}
        fields.update(fdre=ff['fdre'],fdse=ff['fdse'],cq=ff['all_ff_cq'],ff_99ps_or_less=ff['fdre_below100'],
            array_DSPs=len(dsps),low_AB_pins=len(low),absent_low_AB=len(absent),missing_low_AB_checks=len(untested),
            netlist_mismatch=0,syntax='OPEN_EOF' if sdf.levels else 'CLOSED',runtime_coverage='UNPROVEN')
        summary[corner]=fields
        if absent or untested: raise ValueError(f'{corner} DSP A/B missing wire={len(absent)} checks={len(untested)}')
        del sdf
    (output/'annotations.json').write_text(json.dumps(summary,indent=2)+'\n')
    (output/'annotation_inputs.sha256').write_text(''.join(digest(p)+'  '+str(p.resolve())+'\n' for p in files))
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('models',type=Path)
    p.add_argument('out',type=Path)
    args=p.parse_args()
    args.out.mkdir(parents=True)
    print(json.dumps(check(args.models,args.out)))
