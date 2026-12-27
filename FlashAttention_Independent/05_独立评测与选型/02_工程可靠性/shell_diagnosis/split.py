"""Separate completion control and other pulse records. No changes to preceding trial scripts."""
import perturb
from perturb import A,read,tags
import sys
base=perturb.variants
def sites(tag):
    orig=base(tag)
    info=read(A/tag/'map.json')
    blocks=(A/tag/'post_time.sdf').read_text().split('\n(CELL ')[1:]
    pulsed={k.split('(INSTANCE ',1)[1].split(')',1)[0].replace('\\','') for k in blocks if '(PATHPULSE (50.0))' in k}
    internal=pulsed.intersection(set(info['cones']['busy'])|set(info['cones']['done']))
    external=pulsed-internal
    counters={k for k in internal if k.startswith(('dut/core/reads[','dut/core/returned['))}
    assert counters<=internal and internal.isdisjoint(external)
    return {**orig,'core':internal,'rest':external,'counters':counters}
perturb.variants=sites
for a in sys.argv[1:]:
    i,key=a.split(':')
    perturb.run_probe(tags[int(i)],'slow_max','slow_'+key)
