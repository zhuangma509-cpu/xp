import sys,numpy as np,ml_dtypes as ml
q,k,_=np.load(sys.argv[1]).astype(float).transpose(1,0,2,3)/256
mid=(k.min(1,keepdims=True)+k.max(1,keepdims=True))/2
np.stack((np.stack((q,k),1),np.stack((q,k-mid),1))).astype(ml.float8_e4m3fn).view('u1').tofile('qk.bin')
