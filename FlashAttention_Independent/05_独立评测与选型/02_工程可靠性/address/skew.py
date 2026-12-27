"""Intervene at one physically unrelated incoming LUT link or one selected target arc, in the full 12 ns diagnostic cone."""
from rescope import *
side58='core/addr[58]_INST_0'
def run(top,name):
    d=top/'12000';tr=d/'trace';base=d/'diag_max/FRAME'
    out=top/'perturb'/name;out.mkdir(parents=True)
    source=tr/'diag.sdf';body=source.read_text()
    shift=int(name.split('_')[-1]);strike=name.split('_')[0]
    if strike=='sibling':
        mark=next(l for l in body.splitlines() if ' '+side58+'/I5 ' in l.replace('\\',''))
    elif strike in ['S','DI']:
        l=records(body)[1][k];mark=next(s for s in l.splitlines() if f'IOPATH {strike}[0] O[3]' in s)
    else: raise ValueError(name)
    new=re.sub(r'\d+\.\d+',lambda m:'%.1f'%(float(m[0])+shift),mark)
    if strike=='sibling':
        assert body.count(mark)==1;changed=body.replace(mark,new)
    else:changed=body.replace(l,l.replace(mark,new))
    assert sum(a!=b for a,b in zip(changed.splitlines(),body.splitlines()))==1
    f=out/'one_change.sdf';f.write_text(changed)
    pred=dict(single_change=[mark,new],t58_ps=596738+(shift if strike=='sibling' else 0),expected_pending_ps=596778+(shift if strike=='S' else 0),
              direct_recovery_reference_ps=597121+(shift if strike=='S' else 0),hypothesis='Only the O[2:3] early correction follows LUT58. It may be superseded before LUT58 acts when late.')
    write(out/'prediction.json',pred);log('predict',name,pred)
    net=tr/'cone.v';bench=tr/'scope.sv'
    stamp(out,[Path(__file__),A/'rescope.py',A/'lib_address.py',A/'origins.py',source,f,net,bench,base/'events.txt',base/'samples.txt',T/'gate307/rtl/samples.txt',out/'prediction.json',SRC/'glbl.v'])
    elaborate(out,net,bench,f,'max')
    simulate(out,args=('--testplusarg','FRAME'))
    endcase(out)
    obs=rows(out/'samples.txt');bases=rows(base/'samples.txt');rtl=rows(T/'gate307/rtl/samples.txt')
    assert len(obs)==len(bases)==628
    h=history(out/'events.txt',606000);old=history(base/'events.txt',606000)
    eq=[n for n in h if n.startswith(k+'/') and n.split('/')[-1].startswith(('DI','S','CI','CYINIT')) and h[n]!=old[n]]
    refd=[]
    for u,v,w in zip(obs,bases,rtl):
        if u[:8]!=w[:8] or u[7]!='00' and u[8]!=w[8]:refd.append([u[0],u[1],u[8],w[8]])
    times=sorted({t for n in h if n.startswith(k+'/O[') for t,v in h[n] if t>=594000})
    o=[[t,vector(h,k+'/O',t,4,']')] for t in times]
    s={q:[x for x in h[q] if x[0]>=594000] for q in [side58+'_i_1/O[3]',side58+'/I5',side58+'/O']}
    diff=[[a[1],a[8],b[8]] for a,b in zip(obs,bases) if a[:9]!=b[:9]]
    r=dict(target_different_inputs=eq,related_events=s,O_seq=o,different_boundaries_vs_baseline=diff,errors_vs_RTL=refd,
           baseline_604000=next(a[:9] for a in bases if a[1]=='604000'),new_604000=next(a[:9] for a in obs if a[1]=='604000'))
    write(out/'result.json',r)
    log('observed',name,s,o,'changes',len(diff),'errors',len(refd),'unequal_inputs',eq)
if __name__=='__main__':
    for case in sys.argv[2:]:run(A/sys.argv[1],case)
