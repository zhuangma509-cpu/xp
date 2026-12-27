"""Complete independent mux test following failed hierarchy retention and test auxiliary delay."""
from micro import *
def gextra():
    for s,c,p in [(95,90,92),(89,79,116),(108,93,101)]:
        sdf=gs.replace("95.0:126.0:126.0",f"{s}.0:126.0:126.0").replace("90.0:112.0:112.0",f"{c}.0:112.0:112.0").replace("PATHPULSE (50.0)",f"PATHPULSE ({p}.0)")
        yield f"g_all_{s}_{c}_{p}",read(g/"plain_paired_full.v"),sdf,three
cases=[*mt(),*gextra()]+[(f'a_aux{k}',sub(a0,'(124,124)',f'({k},{k})'),None,three) for k in [0,1,149,150,151,228,237,238,239]]
dump(B/'plan.json',[dict(name=k,sha256=sha(v),sdf=sha(s) if s else None,flags=f) for k,v,s,f in cases])
out=[]
for args in cases:
    while int(re.search(r'MemAvailable:\s+(\d+)',read(Path('/proc/meminfo')))[1])<8*1024*1024:time.sleep(15)
    s=one(*args)
    if s['name'].startswith('a_aux'):
        delay=int(s['name'][5:])
        observed=[x.split() for x in (B/s['name']/'sim.log').read_text().splitlines() if x.startswith('POINT ')][1:]
        defects=[(int(t),q) for _,t,q,o in observed if q!=('0010' if 2539<int(t)<min(2628,2778-delay) else '1000')]
        s.update(auxiliary_exceptions=len(defects),examples=defects[:4])
    print(s['name'],s['count'],s['wrong'],s.get('auxiliary_exceptions',s['mismatch']))
    out.append(s)
    dump(B/'summary.json',out)
