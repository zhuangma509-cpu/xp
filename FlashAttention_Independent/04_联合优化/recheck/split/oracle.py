"""Generate raw QK halves, scores, online P/alpha/D and raw PV transactions.
The source of the Exp reference is the independent analytic integer model.
"""
from run import R,bench
import numpy as np
import hashlib,json
spec=bench.mod('spec',R.parents[1]/'numeric/model.py')
def pack(a,bits=37):
    return sum(int(v)<<(bits*i) for i,v in enumerate(a))
def vectors(dst,x,mode='wide_eq'):
    q,k,v=x.astype('int64').transpose(1,0,2,3)
    m=spec.evaluate(x,'base2',0) if mode=='base2' else spec.evaluate(x,'wide',11)
    h0=q[:,:,:16]@k[:,:,:16].swapaxes(-1,-2)
    h1=q[:,:,16:]@k[:,:,16:].swapaxes(-1,-2)
    assert np.array_equal(h0+h1,m['score'])
    assert max(h0.max(),h1.max())<=16*65535**2
    with dst.open('w') as f:
        for i in range(len(x)):
            rows=[]
            for plane in [h0,h1,m['score']]:
                for g in range(2):
                    for b in range(2):
                        for r in range(8):
                            rows.append(pack(plane[i,8*g+r,8*b:8*b+8]))
            for g in range(2):
                for b in range(2):
                    for r in range(8):
                        z=8*g+r
                        w=pack(m['p'][i,z,b*8:b*8+8],16)
                        d=int(m['d'+str(b)][i,z,0])
                        a=int(m['a'][i,z,0]) if b else 0
                        den=int(m['d'][i,z,0]) if b else 0
                        rows.append(w+(d<<128)+(a<<147)+(den<<164))
            for g in range(2):
                for s in range(4):
                    for b in range(2):
                        for r in range(8):
                            y=8+(s//2)*4+(r//4)*2+r%2 if g else r
                            col=(s%2)*2+(r//2)%2 if g else s
                            rows.append(pack(m['u'+str(b)][i,y,8*col:8*col+8]))
            assert len(rows)==256
            f.write(''.join(f'{z:074x}\n' for z in rows))
    desc={'count':len(x),'sha256':hashlib.sha256(dst.read_bytes()).hexdigest(),
        'half_min':int(min(h0.min(),h1.min())),'half_max':int(max(h0.max(),h1.max())),
        'score_min':int(m['score'].min()),'score_max':int(m['score'].max()),
        'x_sha':hashlib.sha256(x.astype('>u2').tobytes()).hexdigest()}
    dst.with_suffix('.json').write_text(json.dumps(desc,indent=2)+'\n')
    print(desc)
if __name__=='__main__':
    import sys
    if 'exact' in sys.argv:
        vectors(R/'oracle_exact.mem',bench.data('base2')[0],'base2')
    else:
        vectors(R/'oracle.mem',bench.data('wide_eq')[0])
