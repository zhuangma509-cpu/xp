"""Clock-enable backpressure at the softmax row interface."""
import tempfile,sys
from compare import generate_rows, ref, np, Path, evaluate, checksum
from unit import run_tb

def main(out):
    x=np.concatenate((ref.public()[0],np.fromfile(out/"stress.qkv.u16be",">u2").reshape(-1,3,16,32)))
    q,k=x[:,0],x[:,1]
    s=q@k.transpose(0,2,1)
    blocks=s.reshape(-1,2,8,2,8).transpose(0,1,3,2,4)[...,::-1]
    with tempfile.TemporaryDirectory(prefix="exp-stall-") as tmp:
        tmp=Path(tmp)
        scores=tmp/"scores.bin"
        rows=tmp/"rows.bin"
        np.ascontiguousarray(blocks,dtype=">u8").view("u1").reshape(-1,8)[:,3:].tofile(scores)
        generate_rows(rows,evaluate(x))
        print("scores",checksum(scores),"rows",checksum(rows))
        run_tb(tmp,out/"sm_stall.log","sm_stall",[f"+N={len(x)}"])

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
