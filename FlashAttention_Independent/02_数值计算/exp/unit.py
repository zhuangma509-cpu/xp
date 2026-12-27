"""Exact integer sweep for three RTLs, high-bit probes, and coefficient ablation."""
import csv, hashlib, subprocess, tempfile, sys
from model import HOME, BASE, Path, np, coefficients, exponent

def table(path, rows):
    with path.open("x") as fp:
        t = csv.DictWriter(fp,rows[0],lineterminator="\n")
        t.writeheader()
        t.writerows(rows)

def run_tb(temp, log, name, args):
    source=temp/"frozen.v"
    source.write_text((BASE/"rtl/opt_exp_lane.v").read_text().replace("module opt_exp_lane ","module frozen_lane "))
    rtl=log.parent/"design/rtl"
    commands = [["iverilog","-g2012","-s",name,"-o",temp/"test.vvp",
                 rtl/"exp_rom_lut.v",rtl/"exp_rom_base2.v",source,rtl/"opt_exp_lane.v",rtl/"opt_sm.v",HOME/(name+".sv")],
                ["vvp","-N","test.vvp",*args]]
    with log.open("x") as fp:
        for cmd in commands:
            print(" ".join(map(str,cmd)),file=fp,flush=True)
            subprocess.run(cmd,cwd=temp,check=True,stdout=fp,stderr=subprocess.STDOUT)
    txt=log.read_text()
    assert "PASS" in txt and not any(w in txt for w in ("ERROR:","FATAL:","FAIL:"))
    print(txt.strip().split("PASS")[-1].splitlines()[0])

def main(out):
    seed=2026122602
    rng=np.random.default_rng(seed)
    probes=[(1<<j)+delta for j in range(20,37) for delta in (-1,0,1)]
    probes.extend([32*65535**2,2**37-1])
    d=np.concatenate((np.arange(1048577),probes,rng.integers(2**20,2**37,8192)))
    active=d[:1048577]
    ideal=32768*np.exp(-active/65536)
    classical=np.rint(ideal)
    mask=ideal>=32
    results=[]
    record=np.zeros((len(d),11),np.uint8)
    record[:,:5]=d.astype(">u8").view("u1").reshape(-1,8)[:,3:]
    cutpoints=set([0,1,2,3,4,63,64,65,4095,4096,4097,1048575,1048576])
    cutpoints.update(j+offset for j in (524288,726733,727008, int(65536*np.log(65536))) for offset in range(-2,3))
    points=[]
    for idx,mode in enumerate(("lut","base2","curve10","linear10","idealQ15")):
        y=exponent(d,mode) if mode!="idealQ15" else classical.astype("i8")
        v=y[:len(active)]
        if idx<3:
            record[:,5+idx*2:7+idx*2]=y.astype(">u2").view("u1").reshape(-1,2)
            assert not y[len(active):].any()
        err=v-ideal
        rel=np.abs(err[mask])/ideal[mask]
        ae=np.abs(err)
        results.append(dict(mode=mode,points=len(v),E0=v[0],min=v.min(),max=v.max(),
                            rises=(np.diff(v)>0).sum(),first_zero=(v==0).argmax(),last_nonzero=np.flatnonzero(v)[-1],
                            diff_idealQ15=(v!=classical).sum(),mae=ae.mean(),rmse=np.sqrt((err**2).mean()),
                            bias=err.mean(),p99=np.quantile(ae,.99,method="higher"),worst=ae.max(),arg=ae.argmax(),
                            max_abs_weight=ae.max()/32768,relative_points=mask.sum(),relative_mae=rel.mean(),
                            relative_max=rel.max(),relative_arg=rel.argmax()))
        assert (v[0],v.min(),v.max())==(32768,0,32768) and np.all(np.diff(v)<=0)
        for i in sorted(cutpoints | {ae.argmax(),rel.argmax()}):
            points.append(dict(mode=mode,d=i,actual=v[i],ideal=ideal[i],delta=err[i]))
    table(out/"unit.csv",results)
    table(out/"edges.csv",points)
    with tempfile.TemporaryDirectory(prefix="curve-unit-") as tmp:
        tmp=Path(tmp)
        record.tofile(tmp/"points.bin")
        (out/"unit_input.txt").write_text(f"PCG64 seed={seed} low=1048577 extra={len(d)-1048577} sha256={hashlib.sha256(record).hexdigest()}\n")
        run_tb(tmp,out/"unit.log","unit",[f"+N={len(d)}"])

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
