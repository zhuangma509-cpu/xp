#!/usr/bin/env python3
"""Compare regenerated Phase4C software values with the archived reference, and stored RTL arrays with exact references."""
from pathlib import Path
import argparse, csv, json, math
import numpy as np

def load(p):
    if p.suffix=='.csv':
        with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    return json.loads(p.read_text(encoding='utf-8-sig'))

def compare(a,b,where):
    if isinstance(a,bool) or isinstance(b,bool):
        if a is not b:raise ValueError(where)
    elif isinstance(a,dict) and isinstance(b,dict):
        if a.keys()!=b.keys():raise ValueError(where+' keys')
        for k in a:compare(a[k],b[k],where+'/'+str(k))
    elif isinstance(a,list) and isinstance(b,list):
        if len(a)!=len(b):raise ValueError(where+' count')
        for i,(x,y) in enumerate(zip(a,b)):compare(x,y,where+'/'+str(i))
    elif isinstance(a,(float,int)) and isinstance(b,(float,int)):
        if isinstance(a,int) and isinstance(b,int):
            if a!=b:raise ValueError(where)
        elif not math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-9):raise ValueError(f'{where}: {a} != {b}')
    elif isinstance(a,str) and isinstance(b,str):
        if a==b:return
        try: x,y=float(a),float(b)
        except ValueError:raise ValueError(f'{where}: {a} != {b}') from None
        if not math.isclose(x,y,rel_tol=1e-9,abs_tol=1e-9):raise ValueError(f'{where}: {a} != {b}')
    elif a!=b:raise ValueError(where)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('project',type=Path,help='Restored Phase4C directory after matrix4c.py run')
    a=p.parse_args(); project=a.project.resolve()
    archived=Path(__file__).resolve().parents[1]/'03_Evidence'/'phase4c'
    expected=json.loads((archived/'reports/reverify_expected.json').read_text())['results_sha256']
    for rel in expected:
        compare(load(archived/rel),load(project/rel),rel)
    print(f'PASS: {len(expected)} regenerated CSV/JSON files, all fields consistent (rel_tol=abs_tol=1e-9).')
    for actual,reference,index,n in [
      ('runs/icarus/all200_stream/actual_mid_codes.npy','inputs/baseline4b/results/mid.npy',None,102400),
      ('runs/icarus/joint_all200/actual_tile_scores.npy','inputs/baseline4b/results/model.npy',1,51200)]:
        x=np.load(archived/actual,allow_pickle=False)
        y=np.load(archived/reference,allow_pickle=False)
        if index is not None:y=y[index]
        if x.size!=n or not np.array_equal(x,y):raise ValueError(actual)
        print(f'PASS: {n} archived RTL words match original array exactly ({Path(actual).name}).')
if __name__=='__main__':main()
