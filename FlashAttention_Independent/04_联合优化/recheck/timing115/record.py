"""Generate a portable checksum inventory, after simulations and the resource sampler exit."""
from pathlib import Path
from export import P,digest
from check import verify_entries
import csv,json
def main():
    assert __debug__ and not list(P.rglob('xsim.dir'))
    old=P.parent/'timing/all.sha256'
    assert digest(old)=='32f4f104416288c80fc5abd9397fead0cf25aa0fe78452fe7fc2998ad49eef94'
    n=verify_entries(old,old.parent)
    with (P/'resources.csv').open() as f:raw=list(csv.DictReader(f))
    latest=json.loads((P/'checks.json').read_text())
    assert not latest['qualification'] and len(latest['timing'])==2
    res=dict(previous_manifest_sha256=digest(old),previous_files_verified=n,
             first=raw[0]['time'],last=raw[-1]['time'],snapshots=len(raw),
             min_available_MiB=min(int(t['available_MiB']) for t in raw),
             min_disk_MiB=min(int(t['disk_free_MiB']) for t in raw),
             peak_xelab_sample_MiB=max(int(t['elab_rss_MiB']) for t in raw),
             host_swap_in_pages=int(raw[-1]['swap_in_pages'])-int(raw[0]['swap_in_pages']),
             host_swap_out_pages=int(raw[-1]['swap_out_pages'])-int(raw[0]['swap_out_pages']))
    print(res)
    (P/'record.json').write_text(json.dumps(res,indent=2)+'\n')
    with (P/'all.sha256').open('x') as f:
        for p in sorted(P.rglob('*')):
            if p.name=='all.sha256' or not p.is_file():continue
            assert not p.is_symlink()
            print(digest(p)+'  '+p.relative_to(P).as_posix(),file=f)
if __name__=='__main__':main()
