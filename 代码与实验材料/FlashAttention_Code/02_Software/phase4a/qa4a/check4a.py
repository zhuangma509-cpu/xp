"""Python 3.10+ and NumPy. Run python qa4a/check4a.py REVIEW_ROOT"""
import numpy as np
import hashlib,csv,sys
from pathlib import Path
q=Path(__file__).resolve().parent
def load(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def need(x,msg):
 if not x:raise ValueError(msg)
def sha(a):return hashlib.sha256(a.astype('>u2').tobytes()).hexdigest()
def data():
 a=np.load(q/'qkv.npy',allow_pickle=False);cs=load(q/'cases.csv');cfg=load(q/'configs.csv')
 need(a.shape==(152,3,16,32) and a.dtype==np.uint16,'inputs')
 need(len(cs)==len({r['case'] for r in cs})==152 and len(cfg)==len({r['config'] for r in cfg})==46,'keys')
 for j,r in enumerate(cs):
  need(int(r['idx'])==j and all(sha(v)==r[n+'_sha'] for n,v in zip('qkv',a[j])),r['case'])
 x,k,v=(a.astype(np.float64)/256).transpose(1,0,2,3)
 s=x@k.swapaxes(1,2);w=np.exp(s-s.max(2,keepdims=True))
 return cs,cfg,(w/w.sum(2,keepdims=True))@v
def run(root):
 cs,cfg,y=data();d=root/'reports'
 a=np.load(d/'outputs.npy',allow_pickle=False)
 need(a.shape==(2,46,152,16,32) and a.dtype==np.uint16,'outputs shape/dtype')
 rr=load(d/'matrix4a.csv');need(len(rr)==13984,'count')
 refs={(int(r['exp']),r['case']):r for r in load(q/'reference.csv')}
 need(len(refs)==304,'baseline count')
 sig={(int(r['exp']),r['config']):r['sha_all'] for r in load(q/'signatures.csv')}
 need(len(sig)==92,'signatures')
 for e in range(2):
  for i,v in enumerate(cfg):
   need(sha(a[e,i])==sig[e,v['config']],('aggregate digest',e,v['config']))
  for j,c in enumerate(cs):
   need(sha(a[e,0,j])==refs[e,c['case']]['output_sha'],('baseline',e,j))
  need(np.array_equal(a[e,14],a[e,41]),'QKV4 and MIX444 must match')
 seen=set();ci={c['case']:i for i,c in enumerate(cs)};vi={c['config']:i for i,c in enumerate(cfg)}
 for r in rr:
  key=(int(r['exp']),vi[r['config']],ci[r['case']]);e,i,j=key
  need(key not in seen and e in (0,1) and r['status']=='PASS',key);seen.add(key)
  c=cs[j];o=a[key]
  need(r['group']==c['group'] and r['split']==c['split'] and sha(o)==r['output_sha'],key)
  delta=(o.astype(np.int64)-a[e,0,j].astype(np.int64))/256
  err=o/256.-y[j]
  for n,b in [('mae',np.abs(err).mean()),('rmse',np.sqrt((err**2).mean())),('max_abs',np.abs(err).max()),('bias',err.mean()),('delta_mae',np.abs(delta).mean())]:
   need(abs(float(r[n])-b)<1e-9,(key,n,b))
  need(int(r['changed'])==np.count_nonzero(delta),key)
  for n in ('site_sat','output_sat'):need(int(r[n])>=0,(key,n))
 print('OK 13984 rows, 304 exact references, output hashes, paired errors and MIX444 control')
 print('Review model semantics, saturation counts, RTL, synthesis and holdout workflow separately.')
if __name__=='__main__':run(Path(sys.argv[1]))
