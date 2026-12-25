"""Regenerate in a copy only. Argument: frozen Phase36 root."""
from pathlib import Path
import sys,csv,numpy as np
from check4a import data,q,sha
root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root/'model/phase2'))
import golden
a=np.load(q/'qkv.npy',allow_pickle=False).astype(np.int64)
cs,_,ref=data()
with (q/'reference.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['exp','case','output_sha','mae','max_abs'])
 for e,mode in enumerate(['lut','base2']):
  for j,c in enumerate(cs):
   y=golden.attention_golden(*a[j],mode)['output']
   assert np.array_equal(y,golden.attention_scalar(*a[j],mode))
   if j<26:
    b=(root/'runs/shared'/c['case']/f'expected_e{e}.mem').read_text().split()
    assert np.array_equal(y.ravel(),[int(x,16) for x in b])
   err=np.abs(y/256-ref[j]);w.writerow([e,c['case'],sha(y),err.mean(),err.max()])
