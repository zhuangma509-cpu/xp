"""Keep the failed scalar replay, add explicit initial transitions in a separate diagnostic."""
from runner import *
check()
old=A/'scalar/x_scalar_series'
for engine in ('iv','x'):
    for limit in (50,0):
        d=B/f'{engine}_{limit}';d.mkdir()
        v=(old/'bench.v').read_text()
        # Lane 2: toggle S1 (O1) and CI (O0), each settled 1ns apart. Lanes 1/3: toggle CI, which affects both outputs.
        v=v.replace('ci=0; di=0; s=2; #2300;', 'ci=0; di=0; s=2; #1000; s[1]=0; #1000; ci=1; #1000; s[1]=1; #1000; ci=0; #2300;')
        v=v.replace('ci=0; di=1; s=3; #2300;', 'ci=0; di=1; s=3; #1000; ci=1; #1000; ci=0; #2300;')
        v=v.replace('PATHPULSE$=50','PATHPULSE$='+str(limit))
        (d/'bench.v').write_text(v)
        for p in ('three.txt','five.txt'):shutil.copyfile(old/p,d/p)
        if engine=='x':xrun(d,lib=False,annotate=False)
        else:
            r={'compile':call(d,'compile','iverilog','-g2012','-gspecify','-Tmax','-s','check','-o','runner','bench.v')}
            if not r['compile']:
                r['sim']=call(d,'sim','vvp','-N','runner')
                (d/'runner').unlink()
            dump(d/'return.json',r)
        print(d.name,'FAIL_INIT', (d/'sim.log').read_text().count('FAIL_INIT'))
