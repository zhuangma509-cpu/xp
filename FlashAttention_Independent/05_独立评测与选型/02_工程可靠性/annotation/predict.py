"""Commit the small LUT hypothesis before running further delay, orientation and PATHPULSE variants."""
from runner import *
check()
cases=[(149,117,50),(93,93,50),(27,77,31),(16,37,65),(59,107,88),(83,52,5),(16,18,0),(80,13,29),(71,42,1)]
def hypothesis(a,b,p,sl,other,d):
    selected,unselected=(a,b) if sl else (b,a)
    return bool(other and d>0 and d<unselected and 0<d+selected-unselected<p)
def variant(src,t0,t2,pulse,reverse):
    for pin,t in [('I0',t0),('I2',t2)]:
        tri=':'.join([str(t)+'.0']*3)
        src,n=re.subn(r'\(IOPATH '+pin+r' O \([\d.:]+\) \([\d.:]+\)\)',f'(IOPATH {pin} O ({tri}) ({tri}))',src)
        assert n==2
    src=src.replace('PATHPULSE (50.0)',f'PATHPULSE ({pulse}.0)')
    v=(A/'mux.v').read_text()
    if reverse:
        v=v.replace('i0=!rise; i2=!rise;', 'i0=sl ? !rise : rise; i2=sl ? rise : !rise;')
        v=v.replace('if(sl) i2=rise; else i0=rise;', 'if(sl) i2=!rise; else i0=!rise;')
    return v,src
plan=[]
for (a,b,p) in cases:
    for rev in [False,True]:
        name=f't0_{a}_t2_{b}_p_{p}_opp_{int(rev)}'
        vals=[[d for d in range(101) if hypothesis(a,b,p,sl,1,d)] for sl in range(2)]
        plan.append(dict(name=name,t0=a,t2=b,p=p,reverse=rev,X_if_earlier_dormant=vals))
dump(B/'predictions.json',plan)
print('prediction_sha',sha(B/'predictions.json'))
for row in plan:
    name=row['name']
    bench,sample=variant((A/'mux/x_slow_max_50/sample.sdf').read_text(),row['t0'],row['t2'],row['p'],row['reverse'])
    d=B/name;d.mkdir()
    (d/'bench.v').write_text(bench)
    (d/'sample.sdf').write_text(sample)
    xrun(d)
