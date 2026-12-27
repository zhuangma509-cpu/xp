"""A/B within the de-pulsed completion diagnostic; accept no negative log as a pass."""
from pathlib import Path
import sys
labels=sys.argv[1:]
sys.argv=sys.argv[:1]
import split
p=split.perturb
def selection(t):
    v=split.sites(t)
    for q,k in [('ready','host_ready_INST_0_i_3'),('pending','pending_i_2')]:
        assert k in v['rest']
        v[q]=v['core']|{k}
    return v
p.variants=selection
for label in labels:p.run_probe(p.tags[1],'slow_max','slow_'+label)
