"""Rebuild the fixed input set and experiment table in a COPY. Python 3.10+, numpy 2.3.5."""
import csv,hashlib,json,sys
from pathlib import Path
import numpy as np
root=Path(sys.argv[1]).resolve()
out=Path(__file__).resolve().parent
def write(name,rows):
 with (out/name).open('w',newline='',encoding='utf8') as f:
  w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
def sha(a):return hashlib.sha256(a.astype('>u2').tobytes()).hexdigest()
def readmem(p):return np.array([int(x,16) for x in p.read_text().split()],dtype=np.int64).reshape(16,32)
inputs=[];cases=[]
def add(name,group,split,a):
 assert a.shape==(3,16,32) and a.min()>=0 and a.max()<65536
 inputs.append(a.astype(np.uint16))
 cases.append(dict(idx=len(cases),case=name,group=group,split=split,q_sha=sha(a[0]),k_sha=sha(a[1]),v_sha=sha(a[2])))
for r in csv.DictReader((root/'qa36/vectors.csv').open()):
 name=r['case'];a=np.stack([readmem(root/'runs/shared'/name/(n+'.mem')) for n in 'qkv'])
 add(name,'legacy','legacy',a)
 for n in 'qkv':assert r[n+'_sha']==cases[-1][n+'_sha']
for g,group in enumerate(('small','medium','wide','near','block','rare')):
 for i in range(20):
  rng=np.random.Generator(np.random.PCG64(np.random.SeedSequence([20261222,g,i])))
  a=rng.integers(0,[257,1025,65536,1025,513,769][g],size=(3,16,32))
  if g==3:a[1]=rng.integers(16,1008,(1,32))+rng.integers(-3,4,(16,32))
  if g==4:
   a[1,8:]=np.clip(a[1,:8]+rng.integers(-1,2,(8,32))+(i%5-2),0,65535)
  if g==5:a[i%3,rng.integers(16),rng.integers(32)]=65535
  add('new_'+group+'_%02d'%i,group,'dev' if i<12 else 'holdout',a)
for i,name in enumerate(['k_lsb','tie_even','tie_odd','delta8','delta16','sat_edge']):
 a=np.zeros((3,16,32),np.int64);q,k,v=a
 if i==0:q[:]=65535;k[8:]=1;v[8:]=256
 if i in (1,2):v[:]=2*i-2;v[8:]+=1
 if i in (3,4):q[:,0]=256;k[8:,0]=(8 if i==3 else 16)*256;v[:8]=65535
 if i==5:q[:]=k[:]=65535;v[:]=np.arange(65504,65536)
 add('edge_'+name,'edge','edge',a)
write('cases.csv',cases);np.save(out/'qkv.npy',np.stack(inputs),allow_pickle=False)
matrix=[]
def config(label,op,ib=8,fb=8,rule='rne'):
 matrix.append(dict(config=label,site=op,int_bits=ib,frac_bits=fb,rounding=rule))
config('REF','REF')
for op in ['Q','K','V','QKV']:
 for f in (6,4,2,0):config(op+str(f),op,8,f)
for i in (2,4,6):config('RANGE'+str(i),'QKV',i,8-i)
for op,i,fracs in [('S',21,[12,8,4]),('P',1,[12,10,7]),('A',1,[12,10,7]),('U',12,[19,15,11]),('D',5,[12,8,4])]:
 for f in fracs:config(op+str(f),op,i,f)
for op,i,f in [('QKV',8,4),('S',21,8),('P',1,7),('A',1,7)]:config('TR_'+op,op,i,f,'floor')
for x in ('660','228','444'):
 config('MIX'+x,'MIX',8,x)
for op,i,f in [('U',11,23),('U',10,23),('D',4,16),('D',3,16)]:config('GUARD_'+op+str(i),op,i,f)
write('configs.csv',matrix)
files=json.loads((root/'manifests/V4-RH.json').read_text())['rtl_sources']+['model/phase2/golden.py','rtl/phase2/rom_lut.hex','rtl/phase2/rom_base2.hex','official/code/rtl/simple_sram_8port.v','official/code/tb/tb_flash_attention.v','manifests/V4-RH.json']
(out/'v4rh.sha256').write_text(''.join(hashlib.sha256((root/p).read_bytes()).hexdigest()+'  '+p+'\n' for p in files))
print(len(cases),len(matrix),len(cases)*len(matrix)*2)
