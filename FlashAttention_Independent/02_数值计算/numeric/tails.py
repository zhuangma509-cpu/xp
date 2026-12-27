"""只读核对指数专题的教师台长尾输入与输出。"""
import sys
import numpy as np
from model import HERE,evaluate
from targets import target
from run import csv_out,sha


def mem(path):
    return np.frombuffer(bytes.fromhex(path.read_text()),'>u2').astype(np.int64).reshape(16,32)


def check():
    root=HERE.parent/'exp/results/tails'
    rows=[]
    signatures={}
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        mode,d,peak=folder.name.split('_')
        x=np.stack([mem(folder/(v+'.mem')) for v in 'qkv'])[None]
        raw,t=target(x,'row','exp_tails',[])
        z=evaluate(x,pmode=mode)
        y=mem(folder/'rtl_output.mem')
        np.testing.assert_array_equal(z['out'][0],y)
        digest=sha(x.astype('>u2').tobytes())
        assert digest==signatures.setdefault((d,peak),digest)
        rows.append(dict(mode=mode,gap=d,peak=peak,sha256=digest,words=y.size,mismatches=0,
                         target_real00=raw[0,0,0]*256,target00=t[0,0,0],rtl00=y[0,0],
                         maximum=np.abs(t-y).max(),output_sha256=sha(y.astype('>u2').tobytes())))
    assert len(rows)==36 and len(set(signatures.values()))==12
    csv_out(HERE/sys.argv[1],rows)
    print('PASS 12 long-tail inputs, 36 RTL readbacks, 18432 words')


if __name__=='__main__':
    check()
