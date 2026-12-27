"""手工构造压力输入，不依赖公开集或随机数。帧 ID 单独编号。"""
import numpy as np
from model import L


def make():
    tests = {}
    def add(name, left, rise, right, values="both"):
        # 全局峰差值可大于 65535，Q=[65535,1] 允许任意整分差。
        g = np.array([*(rise+np.array(left)), *right], np.int64)
        assert len(g)==16 and min(g)==0 and min(left)==0
        q,k,v = np.zeros((3,16,32),np.int64)
        q[:,0], q[:,1] = L, 1
        k[:,0], k[:,1] = np.divmod(g.max()-g,L)
        if values=="both":
            v[:8,::2],v[8:,1::2]=L,L
        elif values=="full":
            v[:]=L
        elif values=="tails":
            v[g>0,::2],v[g==0,1::2]=L,L
        else:
            raise ValueError(values)
        assert np.array_equal((q @ k.T)[0],g.max()-g)
        tests[name]=np.stack([q,k,v])

    # 左块局部峰比全局峰低 T，左其余 7 个再低 T。极性交替。
    for algo, t in [('base2',88),('lut',1028)]:
        for l,r in [(t,t+1),(t+1,t)]:
            add(f'{algo}_coherent_{l}',[0]+[l]*7,l,[0]+[r]*7)
    far=2**21
    for i,(g,h) in enumerate([(90764,654867),(654867,90764),(497649,272470),(621330,136191)]):
        add(f'full_clamp_{i}',[0,g]+[far]*6,h,[0]+[far]*7,'full')
    for x in [0,1,262143,262144,262145,524287,524288,524289,
              726732,726733,726734,726817,726818,727007,727008,727009,1048575,1048576,1048577]:
        add(f'tail_{x}',[0]*8,x,[0]+[x]*7,'tails')
    add('curve_breaks',[0,1,3,4,63,64,65,127],4096,[0,4031,4032,4095,4096,4097,8191,8192])
    # 单分差近乎满量程，前后块峰交换。
    for j in [0,8]:
        q,k,v = np.full((3,16,32),L,np.int64)
        q[:,-1]=1
        k[:,-1]=L-1
        k[j,-1]=L
        v[:,::2]=0
        v[j,::2]=L
        v[j,1::2]=0
        tests[f'large_dot_plus_one_{j}']=np.stack([q,k,v])
    q,k,v=np.full((3,16,32),L,np.int64)
    v[:]=np.tile([0,1,2,3,L-1,L-2,L-3,L-4],4)
    v[:8]+=1
    tests['ties_even_odd']=np.stack([q,k,v])
    # P=1，单块部分和 B1 恰好半格，交替偶、奇。
    add('block_half_parity',[0,654867]+[far]*6,0,[far]*8)
    q,k,v=tests['block_half_parity']
    v[:]=0
    v[1,:]=np.resize([16,48,512,1536,8192,24576,16385,16401,16897,49153,2,6],32)
    tests['block_half_parity']=np.stack([q,k,v])
    x=np.stack(list(tests.values()))
    assert len({frame.tobytes() for frame in x})==len(x)
    return x,list(tests)
