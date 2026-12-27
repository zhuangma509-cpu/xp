"""On the same rejected perturbation, also remove the last output LUT's pulse record."""
import sys
choose=sys.argv.pop()
assert len(sys.argv)==1
import split
p=split.perturb
def selection(t):
    v=split.sites(t)
    last={'host_ready_INST_0'}
    pair=last|{'host_ready_INST_0_i_3'}
    assert pair<=v['rest']
    v['last']=v['core']|last
    v['pair']=v['core']|pair
    return v
p.variants=selection
p.run_probe(p.tags[1],'slow_max','slow_'+choose)
