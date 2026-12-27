"""Factor pulse omission vs explicit limits. Retain all original cells, arcs, topology, syntax and fixture stimuli."""
from rescope import *
mark='(PATHPULSE (50.0))'; zero='(PATHPULSE (0.0))'
def mutate(source,roots,variant):
    head,cells=records(source)
    keys=[n for n,c in cells.items() if mark in c];assert len(keys)==739
    last=keys[-1]; assert set(roots)<=set(keys)
    prev={keys[keys.index(n)-1] for n in roots}
    assert not prev & set(roots)
    if variant=='explicit': overrides={n:zero for n in roots}
    elif variant=='zero_one':overrides={next(iter(roots)):zero}
    elif variant=='omit_all':overrides={n:'' for n in keys}
    elif variant=='only_source':overrides={n:'' for n in keys if n not in roots}
    elif variant=='only_first':overrides={n:'' for n in keys if n!=keys[0]}
    elif variant=='only_last':overrides={n:'' for n in keys if n!=last}
    elif variant=='zero_prior':overrides={**{n:zero for n in prev},**{n:'' for n in roots}}
    elif variant=='zero_last':overrides={last:zero}
    else: raise ValueError(variant)
    body='\n(CELL '.join([head]+[c.replace(mark,overrides.get(n,mark)) for n,c in cells.items()])
    assert source.replace(mark,'')==body.replace(mark,'').replace(zero,'')
    return body,overrides
def one(top,mode,variant):
    d=top/'11500';tr=d/'trace';side,field=mode.split('_')
    raw=tr/src_sdf(side)
    r=read(top/'analysis'/f'11500_{mode}_BASE.json')
    original=raw.read_text()
    body,edits=mutate(original,r['roots'],variant)
    out=top/'controls'/('11500_'+mode+'_'+variant);out.mkdir()
    f=out/'selective.sdf';f.write_text(body)
    # Baseline per-cell model: affected sites converge to known logic for absent or zero limit.
    pred=sorted({i for name,v in r['roots'].items() if name not in edits for i in v['addr_bits']})
    log('per-cell prediction',out.name,pred)
    write(out/'prediction.json',dict(local_prediction=pred,edits=edits))
    net=tr/'cone.v';bench=tr/'scope.sv'
    stamp(out,[Path(__file__),A/'lib_address.py',A/'origins.py',A/'rescope.py',top/'analysis'/f'11500_{mode}_BASE.json',
               raw,f,net,bench,SRC/'glbl.v',fixture/'rtl/samples.txt',out/'prediction.json'])
    elaborate(out,net,bench,f,field)
    simulate(out)
    endcase(out)
    obs=rows(out/'samples.txt');base=rows(fixture/'rtl/samples.txt')
    B,E=next((a,b) for a,b in zip(obs,obs[1:]) if a[7]=='ff')
    actual=[i for i,b in enumerate(E[-1][::-1]) if b=='x']
    assert B[-1]==E[-1]
    end=int(E[1]);hh=history(out/'events.txt',end);old=history(d/mode/'BASE/events.txt',end)
    delta=sorted(n for n in old if old[n]!=hh[n])
    diff=[x[:9] for x,y in zip(obs,base) if x[:8]!=y[:8] or x[7]!='00' and x[8]!=y[8]]
    rr=dict(predicted=pred,actual=actual,following_local=pred==actual,
            first_B=B,first_E=E,first_boundary_errors=len(diff),observed_boundaries=len(obs),first_difference=diff[:1],
            changed_pin_sequences=len(delta),changed_pin_examples=delta[:12])
    write(out/'result.json',rr);log('actual',out.name,actual,len(delta),len(diff))
if __name__=='__main__':
    for case in sys.argv[2:]:one(A/sys.argv[1],*case.split(':'))
