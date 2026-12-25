"""Post-freeze acceptance. Python 3.10+ and NumPy. Run from any cwd."""
import sys,hashlib,csv,json
from pathlib import Path
import numpy as np
p=Path(__file__).resolve().parent
def need(ok,msg):
 if not ok: raise ValueError(msg)
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def verify():
 root=p.parent
 for line in (root/'SHA256SUMS').read_text().splitlines():
  h,name=line.split('  ',1)
  need(sha(root/name)==h,name)
 print('handoff hashes PASS')
def data():
 a=np.concatenate([np.load(p/n) for n in ['qkv.npy','fresh.npy']])
 cs=[]
 for n in ['cases.csv','fresh.csv']:
  with open(p/n,encoding='utf-8-sig') as f:cs+=list(csv.DictReader(f))
 need(a.shape==(200,3,16,32) and a.dtype==np.uint16,'data')
 need(len(set(c['case'] for c in cs))==len(cs)==200,'keys')
 need([int(c['idx']) for c in cs]==list(range(200)),'order')
 return a.astype(float)/256,cs
def att(x):
 q,k,v=x.transpose(1,0,2,3)
 s=q@k.swapaxes(1,2);m=s.max(2,keepdims=True)
 w=np.exp(s-m)
 return (w/w.sum(2,keepdims=True))@v,s==m
def models(x,fp):
 yield 'REF',x
 for i in (8,6,4,2):
  scale=2**(8-i)
  yield 'U'+str(i),np.minimum(255,np.rint(x*scale))/scale
 for name in ['E4','E5']:
  for mask in ('Q','K','V','QK','QKV'):
   y=x.copy()
   for j,z in enumerate('QKV'):
    if z in mask:y[:,j]=fp(x[:,j],name)
   yield name+'_'+mask,y
def checks(root):
 a,cs=data()
 spec=json.loads((p/'digests.json').read_text())
 for name,(dtype,shape,dig) in spec.items():
  x=np.load(root/name,allow_pickle=False)
  need(x.dtype==np.dtype(dtype) and list(x.shape)==shape,name+' dtype/shape')
  need(hashlib.sha256(x.astype(dtype).tobytes()).hexdigest()==dig,name+' data')
 print('exact arrays PASS',len(spec))
 def fp(x,n):
  f,b=(3,7) if n=='E4' else (2,15)
  u=np.arange(127 if f==3 else 124)
  e=u>>f
  grid=((e>0)*2**f+u%2**f)*2.**(np.maximum(1,e)-b-f)
  r=grid.searchsorted(x);l=np.maximum(0,r-1);mid=(grid[l]+grid[r])/2
  return grid[np.where((x>mid)|((x==mid)&(r%2==0)),r,l)]
 with open(root/'matrix.csv',encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
 tab={(r['config'],r['case']):r for r in rows}
 need(len(rows)==len(tab)==3000,'matrix keys')
 ref,t=att(a)
 for n,y in models(a,fp):
  out,new=att(y)
  for j,c in enumerate(cs):
   r=tab[n,c['case']];d=out[j]-ref[j]
   need(r['group']==c['group'] and r['split']==c['split'],str(c))
   for k,v in dict(mae=abs(d).mean(),rmse=np.sqrt((d*d).mean()),max_abs=abs(d).max(),bias=d.mean()).items():
    need(np.isclose(float(r[k]),v,atol=1e-9,rtol=1e-9),str((n,j,k,v)))
   need(int(r['changed_rows'])==np.any(t[j]!=new[j],axis=1).sum(),str((n,j,'rows')))
 print('3000 paired metrics PASS. Raw simulation logs and P&R require separate review.')
if __name__=='__main__':
 verify()
 if sys.argv[1:]!=['--inputs-only']:checks(Path(sys.argv[1]))
