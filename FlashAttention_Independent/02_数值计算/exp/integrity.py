"""Offline audit of the retained logs, real ROMs, inputs and links. No RTL rebuild."""
import sys, hashlib, gzip, csv, json, re, os
from pathlib import Path
import numpy as np
from prepare import HOME, BASE, COMMON, coefficients, ref, evaluate, checksum
from physical import probe

def verify(out):
    status=probe(out/"ooc")
    assert status["setup_met"] and status["hold_met"]
    for entry in csv.DictReader((out/"files.csv").open()):
        rel=entry["path"]
        assert checksum(BASE/rel)==entry["frozen_sha256"]
        assert checksum(out/"design"/rel)==entry["candidate_sha256"]
    for mode,tab in zip(("lut","base2"),coefficients()[2:4]):
        source=(out/"design/rtl"/f"exp_rom_{mode}.v").read_text()
        pairs=re.findall(r"8'd(\d+): data = 16'd(\d+);",source)
        assert [(int(i),int(v)) for i,v in pairs]==list(enumerate(tab))
    lut=out/"lut_ooc"
    assert "LUT_SYNTH_ONLY_COMPLETE" in (lut/"console.log").read_text()
    assert "generics=EXP_MODE=0 sources=9" in (lut/"console.log").read_text()
    for rel in [*(BASE/"synth.f").read_text().splitlines(),"design.xdc","synth.f"]:
        assert checksum(BASE/rel)==checksum(lut/"design"/rel)
    for line in (out/"unequal/rebuilt.sha256").read_text().splitlines():
        sha,name=line.split()
        assert checksum(out/name)==sha
    x=np.concatenate((ref.public()[0],np.fromfile(out/"stress.qkv.u16be",">u2").reshape(-1,3,16,32)))
    for mode in ("lut","base2","curve10"):
        root=out/"internal"/mode
        status=json.loads((root/"summary.json").read_text())
        y=evaluate(x,mode)["out"].astype(">u2")
        assert status["public_actual_sha256"]==ref.sha(y[:1200].tobytes())
        assert status["stress_actual_sha256"]==ref.sha(y[1200:].tobytes())
        assert status["expected_rows_sha256"]==ref.sha(gzip.decompress((root/"rows.bin.gz").read_bytes()))
        for entry in status["runs"]:
            path=root/entry["name"]
            assert checksum(path/"actual.u16be")==entry["readback_sha256"]
            assert ref.sha(gzip.decompress((path/"bus.log.gz").read_bytes()))==entry["raw_bus_sha256"]
        assert (status["checked_P"],status["checked_alpha"],status["words"],status["mismatches"])==(315392,19712,630784,0)
    with (out/"rebuilt.csv").open() as f:
        lines=list(csv.DictReader(f))
        assert all(checksum(out/line["identical_path"])==line["sha256"] for line in lines)
    print("PASS ROMs=512, primary inputs, RTL readbacks, P/A records, OOC coverage, deterministic products",len(lines))
    links=re.findall(r"\]\(([^)]+)\)",(HOME/"analysis.md").read_text())
    missing=[link for link in links if not (HOME/link).exists()]
    assert not missing, missing
    print("PASS local report links",len(links))

def seal(out):
    sources=[p for p in HOME.iterdir() if p.is_file() and p.name!="SHA256SUMS"]
    inputs=[HOME.parent/f for f in ("numeric/model.py","numeric/pressure.py","sim/check.py")]
    inputs.extend([COMMON/"golden/reference.py",COMMON/"tools/course.sh",COMMON/"tools/course_watch.sv",
                   BASE/"SHA256SUMS",BASE/"data/qkv.u16be.gz",BASE/"tb/bench.sv",BASE/"tb/probe.sv"])
    with (HOME/"SHA256SUMS").open("x") as f:
        for p in sorted([*sources,*inputs,*(p for p in out.rglob("*") if p.is_file())]):
            print(checksum(p)," "+os.path.relpath(p,HOME),file=f)

if __name__=="__main__":
    out=HOME/"results"
    verify(out)
    if "--seal" in sys.argv:
        seal(out)
