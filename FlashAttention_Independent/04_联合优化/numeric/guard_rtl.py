"""Independent cold runs of guard versions. No parameter overrides. No d2/u references."""
import sys, json, gzip
from pathlib import Path
from model import HERE, ROOT, np, ref, evaluate, integer
from build import BASE
from unit import run,csvfile
from internal import mem


def sample(total):
    x=np.zeros((3,16,32),np.int64)
    assert 0<=total<=16*65535
    for k,u in enumerate((total//2,total-total//2)):
        a,b=divmod(u,8)
        x[2,8*k:8*k+8]=a
        x[2,8*k:8*k+b]+=1
    assert np.all(x[2].sum(axis=0)==total)
    return x


def check(raw,state,i,y,first,cycles):
    assert raw.splitlines().count(f"PASS: all 512 output words match golden ({cycles} compute cycles)")==1
    marker=f"COURSE cycles={cycles} first={first} last={cycles} read_beats=192 write_beats=64 read_words=1536 write_words=512 order=strict"
    assert raw.splitlines().count(marker)==1
    seen=set()
    nc=0
    guards=[]
    for line in raw.splitlines():
        if not line.startswith("GUARD "): continue
        mark,lane,den,guard,tie,floor,got=[int(w,16) for w in line.split()[1:]]
        h,part=divmod(mark,8)
        assert part<2 and lane<4 and h<64
        r,c=8*(h//32)+h%8,8*((h>>3)&3)+4*part+lane
        assert (r,c) not in seen
        seen.add((r,c))
        n=int(state["n"][i,r,c])
        d=int(state["d"][i,r,0])
        assert den==d and got==y[i,r,c] and n<65536*d
        q,rem=divmod(n,d)
        actual=guard if guard<(1<<21) else guard-(1<<22)
        assert actual==2*rem-d and q==floor
        assert tie==(den==1048560 and -8192<=actual<=8191)
        guards.append(actual)
        nc+=tie
    assert len(seen)==512
    return nc,min(guards),max(guards)


def main(root):
    cases=np.fromfile(root/"witness/qkv.u16be",">u2").reshape(-1,3,16,32)
    public=ref.public()[0]
    labels=["teacher","public147","max","negative9","positive9","even_tie","odd_tie","below_tie","above_tie"]
    x=np.stack([public[0],public[147],public[2],cases[0],cases[7],
                sample(1046504),sample(1046552),sample(1046503),sample(1046553)]).astype(np.int64)
    base=evaluate(x,"wide",11)
    y=integer(x,"wideeq",11)
    _,t=ref.mathematical(x)
    assert y[3,0,0]-t[3,0,0]==-9 and y[4,0,0]-t[4,0,0]==9
    assert np.array_equal(y[5:],t[5:])
    for i in (1,5,6):
        assert np.count_nonzero(base["out"][i]!=t[i])==512 and np.array_equal(y[i],t[i])
    out=root/"equal"/"joint"
    out.mkdir()
    x.astype(">u2").tofile(out/"cases.u16be")
    rows=[]
    for name,stages,first,cycles in [("guard6",6,197,323),("guard4",4,195,321),("guard",8,199,325),("slim",6,197,337)]:
        d=HERE.parent/"results"/name/"design"
        cfg=json.loads((d.parent/"config.json").read_text())
        assert (cfg["first"],cfg["cycles"],cfg["recipe"]["mode"])==(first,cycles,"wide_eq")
        assert all(ref.sha((d/key).read_bytes())==v for key,v in cfg["sha256"].items())
        folder=out/name
        folder.mkdir()
        files=[d/f for f in (d/"synth.f").read_text().splitlines()]
        files.extend([BASE/"tb/simple_sram_8port.v",BASE/"tb/tb_flash_attention.v",ROOT/"common/tools/course_watch.sv",HERE/"guard_mon.sv"])
        (folder/"sources.sha256").write_text("".join(ref.sha(path.read_bytes())+"  "+str(path.relative_to(ROOT))+"\n" for path in files))
        run(folder,[["iverilog","-g2012",f"-DSTAGES={stages}","-s","tb_flash_attention","-s","course_watch",
              "-s","guard_mon","-o","sim",*files]],folder/"compile.log",False)
        for i,label in enumerate(labels):
            case=folder/label
            build=case/"build"
            build.mkdir(parents=True)
            for tag,data in zip(("q","k","v","expected"),(*x[i],y[i])):
                (build/f"{tag}.mem").write_text(mem(data))
            txt=run(case,[["vvp","-N",folder/"sim"]],case/"sim.log",False)
            ties,minimum,maximum=check(txt,base,i,y,first,cycles)
            got=bytes.fromhex((build/"rtl_output.mem").read_text())
            assert got==y[i].astype(">u2").tobytes()
            (case/"actual.u16be").write_bytes(got)
            (case/"sim.log.gz").write_bytes(gzip.compress(txt.encode(),mtime=0))
            (case/"sim.log").unlink()
            for f in build.iterdir(): f.unlink()
            build.rmdir()
            rows.append(dict(core=name,case=label,cycles=cycles,first=first,comparisons=512,mismatches=0,
                 ties=ties,min_guard=minimum,max_guard=maximum,old_00=base["out"][i,0,0],got_00=y[i,0,0],
                 target_00=t[i,0,0],changed=int((base["out"][i]!=y[i]).sum()),sha256=ref.sha(got)))
        (folder/"sim").unlink()
        print("PASS",name,"default mode",len(labels),"cases",cycles,"cycles",flush=True)
    csvfile(out/"summary.csv",rows)


if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
