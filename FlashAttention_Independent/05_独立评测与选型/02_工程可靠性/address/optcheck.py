"""Read documented local xelab choices, re-elaborate only microfixtures, compare exact stable points and pin streams."""
from lib_address import *
def rows_for(probe,text):
    keys={'pair':('POINT ','OBS ','RESET '),'first':('OBS ','POINT ','RESET ','FIRST '),'chains':('SUM ','CHAIN ')}[probe]
    return [x for x in text.splitlines() if x.startswith(keys)]
def one(folder,probe,name,flags):
    base,net={'pair':(A/'pair_sweep','pair'),'first':(A/'order87','sample'),'chains':(A/'chains2/slow_max','fixture')}[probe]
    v=base/(net+'.v');sdf=base/(net+'.sdf')
    ref=(base/'sim.log').read_text()
    d=folder/(probe+'_'+name);d.mkdir()
    stamp(d,[Path(__file__),A/'lib_address.py',v,sdf,base/'commands.txt',base/'sim.log',SRC/'glbl.v',A/'boot/xelab-help.txt'])
    log('begin',d.name)
    elaborate(d,v,None,sdf,'max',opts=flags+TRANSPORT+EXTRA)
    sim=simulate(d);endcase(d)
    a=rows_for(probe,ref);b=rows_for(probe,sim)
    pa=a[0].split()[0]
    stable=(('SUM ',) if probe=='chains' else ('POINT ','RESET ','FIRST '))
    same=lambda z:[q for q in z if q.startswith(stable)]
    u,w=same(a),same(b)
    assert len(u)==len(w)
    cnt=sum(x!=y for x,y in zip(sorted(u),sorted(w)))
    if probe=='pair':
        z=[l.split() for l in w if l.startswith('POINT ')][1:]
        actual=dict(grouped_fail=sum(q[2]!='1000' for q in z),flat_fail=sum(q[3]!='1000' for q in z))
    if probe=='first':
        z=[l.split() for l in w if l.startswith('POINT ')]
        actual=dict(raw=next(x for x in w if x.startswith('FIRST ')),bad=sum(q[2]!='0000' for q in z))
    if probe=='chains':
        z=[q for q in w if q.startswith('SUM shared ')]
        actual=dict(shared_X=[q for q in z if 'x' in q.split()[-1]])
    r=dict(probe=probe,extra_flags=flags,stable_lines=len(w),changed_rows=cnt,same_all_in_order=a==b,same_all_unordered=sorted(a)==sorted(b),measured=actual)
    log('observed',d.name,r);write(d/'result.json',r)
    return r
if __name__=='__main__':
    help=(A/'boot/xelab-help.txt').read_text()
    assert '--O0 ' in help and '--debug arg' in help and 'all: all the above' in help
    result=[];folder=A/sys.argv[1];folder.mkdir()
    for probe in sys.argv[2:]:
        for name,opts in [('off',['--O0']),('debug',['--debug','all'])]:
            result.append(one(folder,probe,name,opts));write(folder/'summary.json',result)
