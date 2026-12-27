"""Freeze and audit this lab's records only. Never run while trials are in progress."""
import os, hashlib, json, sys
from pathlib import Path
root=Path(__file__).resolve().parent
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while b:=f.read(1024*1024):h.update(b)
    return h.hexdigest()
def main():
    assert __debug__
    retired={'mini_result/fixture.sha256':'mini_result/check_before_O0_fix.py','five_run/fixture.sha256':'five_run/five_before_name_fix.py'}
    count=0;ret=[];bad=[]
    for path in sorted(root.rglob('*.sha256')):
        if path.name=='all.sha256':continue
        for row in path.read_text().splitlines():
            sha,key=row.split(None,1);file=(path.parent/key).resolve()
            count+=1
            if file.is_file() and digest(file)==sha: continue
            src=path.relative_to(root).as_posix()
            if src in retired and digest(root/retired[src])==sha:
                ret.append([src,key,retired[src],sha]);continue
            bad.append([src,key,sha])
    result=dict(checks=count,old_sources_recovered=ret,unresolved=bad)
    print(json.dumps(result,indent=1))
    assert not bad and len(ret)==2
    if '--freeze' in sys.argv:
        assert not list(root.rglob('xsim.dir'))
        (root/'archive.json').write_text(json.dumps(result,indent=2)+'\n')
        with (root/'all.sha256').open('x') as f:
            for path in sorted(root.rglob('*')):
                if path.name in ('all.sha256','xelab.lock') or not path.is_file():continue
                assert not path.is_symlink()
                print(digest(path)+'  '+path.relative_to(root).as_posix(),file=f)
if __name__=='__main__':main()
