"""Generate the stress expectations independently and compare both Python models."""
import sys, shutil
from prepare import evaluate, np, Path, checksum

def run(out,numeric):
    source=numeric/"stress.qkv.u16be"
    assert checksum(source)=="ac367f22283d63a4c6c7fd707cb0afc7429264190c6367a186094a62b01de8ba"
    x=np.fromfile(source,">u2").reshape(-1,3,16,32)
    print("stress input",len(x),checksum(source))
    evaluate(x)["out"].astype(">u2").tofile(out/"curve10.stress.u16be")
    for tag in ("public","stress"):
        file=out/("curve10."+tag+".u16be")
        assert file.read_bytes()==(numeric/file.name).read_bytes()
        print("PASS independent",tag,file.stat().st_size//2,checksum(file))
    shutil.copyfile(source,out/"stress.qkv.u16be")

if __name__=="__main__":
    run(*[Path(v).resolve() for v in sys.argv[1:]])
