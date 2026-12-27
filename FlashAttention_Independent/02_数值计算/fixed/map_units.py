"""Yosys xc7 module-level comparisons; no timing, packing or full-device claims."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import argparse
import json
import csv
import shlex
import subprocess


def map_unit(root, t, mod):
    src = root/f"u{t}"/"design/rtl/direct4.sv"
    folder = root/f"u{t}"/"map"/mod
    folder.mkdir(parents=True)
    script = (f'read_verilog -sv -DSYNTHESIS "{src}"; chparam -set DROP {t} {mod}; '
              f'synth_xilinx -top {mod} -family xc7 -noclkbuf -noiopad; tee -o stat.json stat -json')
    cmd = ["yosys","-Q","-T","-p",script]
    (folder/"command.txt").write_text(shlex.join(cmd)+"\n")
    with (folder/"map.log").open("w") as f:
        subprocess.run(cmd,cwd=folder,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=240)
    doc=json.loads((folder/"stat.json").read_text())
    cells = doc["design"]["num_cells_by_type"]
    return dict(mode=f"u{t}",mod=mod,tool=doc["creator"],DROP=t,
                lut=sum(cells.get(f"LUT{n}",0) for n in range(1,7)),ff=sum(v for k,v in cells.items() if k.startswith("FD")),
                dsp=cells.get("DSP48E1",0),carry4=cells.get("CARRY4",0),src_sha256=sha256(src.read_bytes()).hexdigest())


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    args=p.parse_args()
    root=args.root.resolve()
    jobs=[(t,m) for t in (5,10,14) for m in ("pv_quant","pv_merge")]
    with ThreadPoolExecutor(2) as pool:
        rows=list(pool.map(lambda pair:map_unit(root,*pair),jobs))
    with (root/"unit_map.csv").open("x",newline="") as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print((root/"unit_map.csv").read_text())
