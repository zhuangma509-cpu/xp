"""Generate a stand-alone nine-source tree and reviewable arithmetic tables."""
import sys, csv, hashlib, shutil, difflib
from model import HOME, BASE, COMMON, coefficients, evaluate, exponent, np, Path
sys.path.insert(0, str(COMMON / "golden"))
import reference as ref

def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def prepare(out):
    out.mkdir(exist_ok=True,parents=True)
    dest=out/'design'
    dest.mkdir()
    c,k,lut,b2,a=coefficients()
    assert all(np.array_equal(x,y) for x,y in zip(coefficients(),coefficients(160)))
    slope = c[:-1]-c[1:]
    r = np.arange(4096)
    f = r//4 + k[r>>6]
    assert np.all(np.diff(f)>=0) and (f[0],f[-1])==(0,1023)
    assert slope.min()>=0 and slope.max()<2048 and 0<=k.min()<=k.max()<16
    assert a==94548 and c[0]==32768 and c[-1]==0
    with (out/"coefficients.csv").open("x") as fp:
        tab=csv.writer(fp,lineterminator="\n")
        tab.writerow(["index","C","C_minus_next","K","LUT","BASE2"])
        for i in range(256):
            tab.writerow([i,c[i],slope[i],k[i] if i<64 else "",lut[i],b2[i]])
        tab.writerow([256,c[-1],"","","",""])
    seg="\n".join(f"         8'd{i}: segment = {{16'd{c[i]},11'd{slope[i]}}};"
                  for i in range(256) if c[i]!=0)
    corr="\n".join(f"         6'd{i}: correction = 4'd{k[i]};" for i in range(64))
    suffix=(HOME/"curve10.v.in").read_text().replace("@SEGMENT@",seg).replace("@CORRECTION@",corr)
    sources=(BASE/"synth.f").read_text().splitlines()+["synth.f","design.xdc"]
    sources+=["vivado/"+s for s in ("files.tcl","ooc.tcl","post.tcl","cascade.tcl","preset.tcl","dsp_direct.tcl")]
    for rel in sources:
        target=dest/rel
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(BASE/rel,target)
    lane=dest/"rtl/opt_exp_lane.v"
    head=lane.read_text().split(" end else begin: b2")[0]
    assert head.endswith("   end\n") and "b2" not in head
    lane.write_text(head.replace("No precision change.", "E=1 selects curve10.")+suffix)
    post=dest/"vivado/post.tcl"
    tcl=post.read_text()
    post.write_text(tcl[:tcl.index("    write_verilog")] +
                    tcl[tcl.index("    write_xdc"):].replace("SIM_EXPORT_COMPLETE","REPORTS_ONLY_NO_GATE_EXPORT"))
    with (out/'change.diff').open('x') as fp, (out/'files.csv').open('x') as hashes:
        tab=csv.writer(hashes,lineterminator="\n")
        tab.writerow(["path","frozen_sha256","candidate_sha256"])
        for rel in sources:
            before,after=BASE/rel,dest/rel
            tab.writerow([rel,checksum(before),checksum(after)])
            fp.writelines(difflib.unified_diff(before.read_text().splitlines(True),after.read_text().splitlines(True),
                                               "frozen/"+rel,"curve10/"+rel))
    x,meta=ref.public()
    for mode in ("lut","base2","curve10"):
        values=evaluate(x,mode)["out"]
        if mode!="curve10":
            np.testing.assert_array_equal(values,ref.integer(x,mode))
        else:
            file=out/"curve10.public.u16be"
            values.astype(">u2").tofile(file)
            print("curve10.public words",values.size,"sha256",checksum(file))
        sample=out/("sample_"+mode)
        sample.mkdir()
        for tag,data in zip(("q","k","v","expected"),(*x[0],values[0])):
            np.savetxt(sample/(tag+".mem"),data.reshape(-1),fmt="%04x")
    print("PASS two decimal precisions, full LUT and BASE2 integer models, candidate generated")

if __name__=="__main__":
    prepare(Path(sys.argv[1]).resolve())
