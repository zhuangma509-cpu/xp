import numpy as np,ml_dtypes as ml
a=np.fromfile("qk.bin",'u1').reshape(2,152,2,16,32)
q,k=a.view(ml.float8_e4m3fn).astype(float).transpose(2,0,1,3,4)
s=q@k.swapaxes(-1,-2)
for v in s:
 print('score min/max/negative/out-of-range-high/off-grid',v.min(),v.max(),(v<0).sum(),(v>=2**21).sum(),((v*65536)%1!=0).sum())
 raw=(v*2**18).astype('int64')
 x,y=raw[:,:,:8],raw[:,:,8:]
 m=x.max(-1,keepdims=True);top=np.maximum(m,y.max(-1,keepdims=True))
 ds=np.concatenate((m-x,top-y,top-m),axis=-1)
 assert np.all(ds>=0)
 for bound in [524288,1048576]:
  i=ds>>2
  r=ds&3
  out=np.minimum(i+((r==3)|((r==2)&((i&1)==1))),bound+1)
  target=np.minimum(np.rint(ds/4),bound+1)
  assert np.array_equal(out,target)
  print('threshold',bound,'checked',ds.size,'RNE changed',(r!=0).sum(),'clamped',(out>bound).sum())
