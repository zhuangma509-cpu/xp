"""Search the full one-peak/equal-tails family. Reproduce selected cases on all RTLs."""
import sys, shutil, tempfile, subprocess
from prepare import np, Path, BASE, COMMON, ref, evaluate, exponent
from unit import table
from model import rne

def one_peak(d, peak):
    x=np.zeros((3,16,32),dtype=np.int64)
    q,k,v=x
    q[:,:2]=[65535,1]
    k[peak,:2]=divmod(int(d),65535)
    v[:,::2]=65535
    v[peak,::2]=0
    v[peak,1::2]=65535
    return x

def original_tb(path,mode,x,y,root):
    design=root/"design" if mode=="curve10" else BASE
    preset="lut" if mode=="lut" else "base2"
    path.mkdir()
    for tag,matrix in zip(("q","k","v","expected"),(*x,y)):
        np.savetxt(path/(tag+".mem"),matrix.ravel(),fmt="%04x")
    with tempfile.TemporaryDirectory(prefix="tail-check-") as scratch:
        import os
        command=["bash",COMMON/"tools/course.sh",design,path,preset]
        (path/"command.txt").write_text(" ".join(str(a) for a in command)+"\n")
        with (path/"run.log").open("x") as f:
            subprocess.run(command,check=True,env={**os.environ,"TMPDIR":scratch},stdout=f,stderr=subprocess.STDOUT)
        log=(path/"run.log").read_text()
        work=Path(log.splitlines()[0].removeprefix("results "))
        assert work.parent==Path(scratch)
        assert "PASS: all 512 output words match golden (350 compute cycles)" in log
        assert "first=210 last=350 read_beats=192 write_beats=64" in log
        rtl=work/"build/rtl_output.mem"
        assert bytes.fromhex(rtl.read_text())==y.astype(">u2").tobytes()
        shutil.copyfile(rtl,path/"rtl_output.mem")

def main(out):
    dest=out/"tails"
    dest.mkdir()
    d=np.arange(1048577)
    w=np.exp(-d/65536)
    ideal=65535*(15*w)/(1+15*w)
    # No half-code boundaries are close enough to need resolution on this sweep.
    near=np.min(abs((ideal%1)-.5))
    assert near>1e-8
    target=np.rint(ideal).astype(np.int64)
    rows=[]
    modes=("lut","base2","curve10","linear10")
    chosen=[]
    for mode in modes:
        z=exponent(d,mode)
        err=rne(65535*15*z,32768+15*z)-target
        rows.append(dict(mode=mode,points=len(d),minimum=err.min(),minimum_d=err.argmin(),
                         maximum=err.max(),maximum_d=err.argmax(),max_abs=np.max(abs(err)),
                         max_abs_count=(abs(err)==np.max(abs(err))).sum(),min_math_margin=near))
        if mode=="curve10":
            chosen=[int(err.argmin()),int(err.argmax())]
    table(dest/"sweep.csv",rows)
    cases=[(gap+offset,peak) for gap in chosen for offset in (-1,0,1) for peak in (0,8)]
    x=np.array([one_peak(*case) for case in cases])
    real,target=ref.mathematical(x)
    check=[]
    for mode in modes[:3]:
        output=evaluate(x,mode)
        for i,(gap,peak) in enumerate(cases):
            pred=output["out"][i]
            folder=dest/f"{mode}_{gap}_peak{peak}"
            original_tb(folder,mode,x[i],pred,out)
            a=output["a"][i,0,0]
            code=int(exponent(gap,mode))
            assert (a==32768 if peak==0 else a==code)
            assert pred[0,0]==rne(65535*15*code,32768+15*code)
            check.append(dict(mode=mode,gap=gap,peak=peak,weight_ideal=32768*w[gap],weight=code,
                        alpha=a,denominator=output["d"][i,0,0],numerator=output["u"][i,0,0],
                        raw_target=256*real[i,0,0],target=target[i,0,0],pred=pred[0,0],
                        error=pred[0,0]-target[i,0,0],opposite=pred[0,1]-target[i,0,1],
                        case=folder.name,status="PASS"))
    table(dest/"rtl.csv",check)
    print("PASS",len(check),"teacher runs,",len(cases),"frames, gap extrema",chosen)

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
