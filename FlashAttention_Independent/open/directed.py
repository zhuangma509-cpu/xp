"""Eight analytic development examples extracted from rtl/data.py."""
import model as joint_model
from source import sha

def check(flag, reason):
    if not flag:
        raise ValueError(reason)

def directed():
    import numpy as np
    a=np.zeros((8,3,16,32),dtype=np.int64)
    a[0,2,:8,:]=256
    for j,(d,h,f,z) in enumerate(((478114,101,594920,65426),(528783,233,561152,65371)),1):
        peak=max(d+h,f)
        a[j,0,:,0]=65535
        a[j,0,:,31]=1
        for r,g in enumerate([d]+[d+h]*7+[0]+[f]*7):
            a[j,1,r,0],a[j,1,r,31]=divmod(peak-g,65535)
        a[j,2,8]=z
    a[3]=65535
    a[4,0,:,0]=1
    a[4,1,:,0]=2
    a[4,1,3,0]=1
    a[4,2]=2*np.arange(32)
    a[4,2,3,::2]+=8
    a[4,2,4,1::2]+=8
    a[5,2,0]=16*np.arange(32)+8
    z=np.arange(512).reshape(16,32)
    a[6,0,:,:16]=(z[:,:16]*421+971)%65536
    a[6,0,:,16:]=a[6,0,:,:16]
    a[6,1,:,:16]=(z[:,:16]*3313+613)%65536
    a[6,1,:,16:]=65535-a[6,1,:,:16]
    a[6,2]=(z*227+89)%65536
    a[7,:2]=65535
    a[7,0,:,31]=1
    a[7,1,14,31]-=1
    a[7,2]=(z*367+61)%65536
    state=joint_model.evaluate(a,'wide',11)
    check((state['d'][[4,7]]==1048559).all(),'one below tie')
    check((state['d'][[0,3,5,6]]==1048560).all(),'full tie')
    check((state['score'][3]==32*65535**2).all(),'full scale')
    w=joint_model.integer(a,'wide_eq',11)
    check(all((w[i]==v).all() for i,v in enumerate((128,65013,65130,65535))),'published witness')
    return a.astype('>u2').tobytes()

