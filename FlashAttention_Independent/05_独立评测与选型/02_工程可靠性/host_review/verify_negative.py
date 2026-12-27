"""Deliberate damage to a copy of a sample in memory only. Neither stimuli nor golden words change."""
import contextlib
from verify import *

def altered(path,mode,*,tick,change):
    @contextlib.contextmanager
    def context():
        with gzip.open(path,mode) as g:
            def lines():
                for i,line in enumerate(g):
                    if i==tick:
                        q=line.split()
                        if change=='B_only':q[5]=f'{int(q[5],16)^1:05x}'
                        elif change=='B_and_E_read_data':q[5]=q[10]=f'{int(q[5],16)^1:05x}'
                        elif change=='done':q[14]='000'
                        elif change=='grant':q[5]=q[10]=f'{int(q[5],16)^65536:05x}'
                        elif change=='write_data':q[8]=q[13]=f'{int(q[8],16)^1:032x}'
                        elif change=='drop_tick':continue
                        else:raise KeyError(change)
                        line=' '.join(q)+'\n'
                    yield line
            yield lines()
    return context()

if not __debug__:raise RuntimeError('assertions required')
rows=[]
for kind in ('orig','overlap'):
    f=Frozen('guard307_'+kind+'_12')
    t=3218+f.c-1
    x=t+int(not f.stream)
    assert f.frozen_requests[x][2:5]==['1','0','600']
    out=HERE/sys.argv[1]/f.tag
    for change,j,msg in [('B_only',x,'B/E'),('B_and_E_read_data',x,'host data'),('done',t,'post status'),
                         ('grant',x,'grant'),('write_data',t,'core O'),('drop_tick',x,'')]:
        try:
            audit(out,f,lambda p,m:altered(p,m,tick=j,change=change))
        except AssertionError as err:
            line=str(err).splitlines()[0]
            assert msg in line and f'i={j} ' in line,line
            rows.append(dict(point=f.tag,altered=change,tick=j,detected=line))
        else:raise AssertionError('not rejected '+change)
csvfile(HERE/sys.argv[2]/'negative.csv',rows)
print('PASS rejected',len(rows),'in-memory damaged samples')
