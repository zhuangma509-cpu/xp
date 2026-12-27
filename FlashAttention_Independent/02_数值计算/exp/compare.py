"""Observe every P, A and denominator before the shared wave on three full cores."""
from concurrent.futures import ThreadPoolExecutor
import json, gzip, sys
from prepare import ref, BASE, HOME, Path, evaluate, checksum, np, csv
from unit import table
sys.path[:0]=[str(HOME.parent/"sim"),str(BASE)]
from check import run, check_chunk
from check_bus import BASE as ADDRESSES, check_trace

def generate_rows(path, model):
    with path.open("xb") as stream:
        for f in range(len(model["out"])):
            for group in (0,1):
                for block in (0,1):
                    for r in range(8*group,8*group+8):
                        row=(f,r)
                        stream.write(model["p"+str(block)][row][::-1].astype(">u2").tobytes())
                        def put(tag,n):
                            stream.write(int(model[tag][row][0]).to_bytes(n,"big"))
                        if block: put("a",2)
                        else: stream.write(bytes(2))
                        put("d"+str(block),3)
                        put("m0",5)
                        put("m" if block else "m0",5)

def verify(out,mode,jobs,quick):
    dst=out/"internal"/mode
    dst.mkdir(parents=True)
    base=out/"design" if mode=="curve10" else BASE
    param=int(mode!="lut")
    x=np.concatenate((ref.public()[0],np.fromfile(out/"stress.qkv.u16be",">u2").reshape(-1,3,16,32)))
    model=evaluate(x,mode)
    y=model["out"]
    tmp=dst/"rows.bin"
    generate_rows(tmp,model)
    assert tmp.stat().st_size==len(x)*32*31
    rowsha=checksum(tmp)
    bench=dst/"bench.sv"
    txt=(BASE/"tb/bench.sv").read_text()
    assert txt.count(".EXP_MODE(1)")==1
    bench.write_text(txt.replace(".EXP_MODE(1)",f".EXP_MODE({param})"))
    files=[base/s for s in (base/"synth.f").read_text().splitlines()]
    files.extend([BASE/"tb/simple_sram_8port.v",bench,BASE/"tb/probe.sv",HOME/"check_sm.sv"])
    sim=dst/"sim"
    run(dst,"compile.log",["iverilog","-g2012","-s","bench","-s","probe","-s","check_sm","-o",sim,*files])
    data=[(a.astype(">u2").tobytes(),b.astype(">u2").tobytes()) for a,b in zip(x,y)]
    n=8 if quick else 1200
    plans=[(f"public_{i:02d}", [(j,*ADDRESSES,0,0,0) for j in range(i*n//jobs,(i+1)*n//jobs)]) for i in range(jobs)]
    plans.append(("stress",[(j,*ADDRESSES,0,0,0) for j in range(1200,1202 if quick else len(x))]))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        result=list(pool.map(lambda job:check_chunk(job,dst,data,sim,check_trace), plans))
    records=[r for g,_ in result for r in g]
    table(dst/"frames.csv",records)
    for name,plan in plans:
        lines=(dst/name/"sim.log").read_text().splitlines()
        assert [s for s in lines if s.startswith("SM ")]==[
            f"SM id={r[0]} P=256 A=16 rows=32 batches=34" for r in plan]
    actual=b"".join((dst/name/"actual.u16be").read_bytes() for name,_ in plans)
    assert actual==b"".join(data[r[0]][1] for _,plan in plans for r in plan)
    frames=len(records)
    summary=dict(mode=mode,EXP_MODE=param,public=n,stress=frames-n,words=frames*512,cycles=350,
                 checked_P=frames*256,checked_alpha=frames*16,checked_peak_sum=frames*32,mismatches=0,
                 public_actual_sha256=ref.sha(actual[:n*1024]),stress_actual_sha256=ref.sha(actual[n*1024:]),
                 expected_rows_sha256=rowsha,files={str(s):checksum(s) for s in files},runs=[v for _,v in result])
    (dst/"summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n")
    (dst/"rows.bin.gz").write_bytes(gzip.compress(tmp.read_bytes(),mtime=0))
    tmp.unlink()
    sim.unlink()
    print("PASS",mode,frames,"frames",frames*256,"P",frames*16,"A",frames*512,"words",flush=True)

if __name__=="__main__":
    for m in ("lut","base2","curve10"):
        verify(Path(sys.argv[1]).resolve(),m,int(sys.argv[2]),"--quick" in sys.argv)
