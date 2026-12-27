"""Injected faults on temporary copies. Require the original scoreboard to reject them."""
import subprocess, tempfile, sys
from model import HOME, BASE, Path, exponent, np, coefficients
from unit import table, run_tb

def test(out):
    dest=out/"negative"
    dest.mkdir()
    src=out/"design/rtl/opt_exp_lane.v"
    txt=src.read_text()
    c,k,*_=coefficients()
    d=np.arange(2**20)
    j=d//4096
    f=(d%4096)//4+k[(d%4096)//64]
    prod=(c[j]-c[j+1])*f
    ids=d[(prod%1024==512)&(c[j]%2==1)]
    assert ids.size>0
    cases={
      "tie_parity":("(c3[0]^p3[10])","p3[10]",int(ids[0])),
      "top_bit":("(|d[36:20])","(|d[35:20])",2**36),
      "stall":("if (ce) begin","if (1'b1) begin",0),
    }
    records=[]
    for name,(before,after,gap) in cases.items():
        assert txt.count(before)==1
        path=dest/name
        rtl=path/"design/rtl"
        rtl.mkdir(parents=True)
        for rel in ("exp_rom_lut.v","exp_rom_base2.v","opt_sm.v"):
            (rtl/rel).write_bytes((BASE/"rtl"/rel).read_bytes())
        (rtl/src.name).write_text(txt.replace(before,after))
        points=np.array([gap,100000,300000,1048576,0,65535,1000000,0,9],np.int64)
        with tempfile.TemporaryDirectory(prefix="curve-fault-") as tmp:
            tmp=Path(tmp)
            with (tmp/"points.bin").open("wb") as f:
                for value in points:
                    f.write(int(value).to_bytes(5,"big"))
                    for mode in ("lut","base2","curve10"):
                        f.write(int(exponent(value,mode)).to_bytes(2,"big"))
            try:
                run_tb(tmp,path/"unit.log","unit",[f"+N={len(points)}"])
            except subprocess.CalledProcessError as exc:
                assert exc.cmd[0]=="vvp"
            else:
                raise RuntimeError("fault escaped: "+name)
        fail=next(s for s in (path/"unit.log").read_text().splitlines() if s.startswith("FATAL:"))
        assert ("stall cycle=" in fail if name=="stall" else f"index=0 d={gap} " in fail), fail
        records.append(dict(name=name,before=before,after=after,first_gap=gap,reason=fail))
        # Keep the exact one-line mutation in the table, avoid retaining synthetic RTL as a design.
        for file in rtl.iterdir():file.unlink()
        rtl.rmdir()
        rtl.parent.rmdir()
    table(dest/"faults.csv",records)
    print("PASS rejected",len(records),"deliberately modified lanes")

if __name__=="__main__":
    test(Path(sys.argv[1]).resolve())
