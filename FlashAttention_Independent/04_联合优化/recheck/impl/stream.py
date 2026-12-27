"""Isolated shell-only function check. No Vivado and no write to source trees."""
from pathlib import Path
from shell import pairs, stream, save, integration
from split import stage_candidate
from verify import P, SOURCES, mark, load, sha, nine
import shutil, json, sys

def run(key,cycles):
    d=stage_candidate(key,cycles)
    design=d/'design'
    mode=load(d/'config.json')['mode']
    assert mode in ('base2','wide_eq')
    src=integration/('basevl' if mode=='base2' else 'impl')
    reference=pairs.check_list(integration/'impl','inputs.sha256')
    assert sha(src/'shell.sv')==reference['shell.sv']
    shutil.copyfile(src/'shell.sv',design/'shell.sv')
    stream(design,src,key,cycles,14,mode)
    assert sha(design/'stream14.sv')==sha(P/'signoff/stream.sv')
    save(design,SOURCES+['synth.f','design.xdc','shell.sv','stream14.sv','stream.bin'],'inputs.sha256')
    assert mark(design)==load(d/'config.json')['sha256']
    return dict(key=key,mode=mode,cycles=cycles,frame_II=2048+cycles,frames=5,words=2560,ns=14,nine=nine(mark(design)),
       host=sha(design/'shell.sv'),stream_sha=sha(design/'stream.bin'),log=str((design/'stream14.log').relative_to(P)))
if __name__=='__main__':
    rows=[run(*key) for key in [('fast',304),('guard',307),('exact',304)]]
    Path('summary.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False))
