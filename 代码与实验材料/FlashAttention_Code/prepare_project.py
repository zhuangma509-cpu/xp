#!/usr/bin/env python3
"""Assemble independent runnable project trees from the submission's classified folders."""
from pathlib import Path
import argparse, hashlib, shutil, sys
ROOT=Path(__file__).resolve().parent
CATEGORIES=('01_Verilog_HDL','02_Software','03_Evidence')
EXACT={'main','phase5','phase6','phase4c'}
STAGES=('main','phase4a','phase4b','phase4c','phase5','phase6','phase36_physical','phase361_physical')

def file_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def manifest(root):
    files=[p for p in sorted(root.rglob('*')) if p.is_file() and p!=root/'manifest.sha256']
    return {p.relative_to(root).as_posix():file_hash(p) for p in files}

def verify_manifest(root):
    expected={}
    for line in (root/'manifest.sha256').read_text(encoding='utf-8').splitlines():
        if line.strip():
            h,rel=line.split('  ',1)
            if rel in expected: raise ValueError('duplicate manifest entry: '+rel)
            expected[rel]=h
    actual=manifest(root)
    if actual!=expected:
        missing=set(expected)-set(actual);extra=set(actual)-set(expected)
        changed=[p for p in expected.keys() & actual.keys() if expected[p]!=actual[p]]
        raise RuntimeError(f'manifest mismatch: missing={sorted(missing)[:5]} extra={sorted(extra)[:5]} changed={changed[:5]}')
    return len(actual)

def copy_stage(stage,out):
    n=0
    for cat in CATEGORIES:
        src=ROOT/cat/stage
        if not src.exists():continue
        for f in sorted(src.rglob('*')):
            if not f.is_file():continue
            dest=out/f.relative_to(src)
            if dest.exists(): raise FileExistsError(f'duplicate stage path: {dest}')
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
            n+=1
    if not n:raise RuntimeError('missing stage '+stage)
    return n

def prepare(stage,out):
    out=Path(out).resolve()
    if out==ROOT or ROOT in out.parents:raise ValueError('Choose an output directory outside the submitted package.')
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FileExistsError(f'Output must be new or empty: {out}')
    out.mkdir(parents=True,exist_ok=True)
    n=copy_stage(stage,out)
    if stage=='phase6':
        n+=copy_stage('main',out/'submission_candidate')
        n+=copy_stage('phase5',out/'Phase5_closeout')
    if stage in EXACT:
        count=verify_manifest(out)
        if stage=='phase6':
            verify_manifest(out/'submission_candidate'); verify_manifest(out/'Phase5_closeout')
    else:
        # Selected historical packages have their own original manifests under
        # 03_Evidence/_archive_manifests. The assembled copy gets a manifest of
        # exactly the included subset; original source files are never changed.
        rows=manifest(out)
        (out/'manifest.sha256').write_text(''.join(f'{h}  {p}\n' for p,h in rows.items()),encoding='utf-8')
        count=verify_manifest(out)
    print(f'{stage}: assembled {n} files; verified {count} manifest entries; output={out}')
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project',choices=STAGES,default='main')
    p.add_argument('--out',help='New/empty output directory outside submission folder')
    p.add_argument('--verify-only',action='store_true',help='Verify all submitted files (no assembly)')
    a=p.parse_args()
    if a.verify_only:
        print(f'Package SHA-256 PASS: {verify_manifest(ROOT)} files')
        return
    if not a.out: p.error('--out is required for assembly')
    prepare(a.project,a.out)
if __name__=='__main__':main()
