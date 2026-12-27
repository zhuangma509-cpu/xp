"""Compare deterministic products and raw buses from a fresh execution."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import sys, csv

def compare(one, two, dest):
    names=[]
    for rel in ("files.csv","coefficients.csv","change.diff","stress.qkv.u16be","curve10.public.u16be",
                "curve10.stress.u16be","groups.csv","bound.csv","cases.csv","ablation.csv","unit.csv",
                "unit_input.txt","edges.csv","negative/faults.csv","tails/sweep.csv","tails/rtl.csv"):
        names.append(Path(rel))
    for rel in ("design","smoke","rtl","internal","tails"):
        for item in sorted((one/rel).rglob("*")):
            if item.is_file() and (rel=="design" or item.name in ("bus.log.gz","actual.u16be","rows.bin.gz",
                  "frames.csv","plan.txt","expected.mem","rtl_output.mem","q.mem","k.mem","v.mem")):
                names.append(item.relative_to(one))
    rows=[]
    for rel in names:
        stored=(one/rel).read_bytes()
        assert stored==(two/rel).read_bytes(), str(rel)
        rows.append([str(rel),len(stored),sha256(stored).hexdigest()])
    print("PASS",len(names),"byte-identical products;",Counter(p.name for p in names if str(p).endswith((".gz",".u16be"))))
    with dest.open("x") as fp:
        report=csv.writer(fp,lineterminator="\n")
        report.writerow(["identical_path","bytes","sha256"])
        report.writerows(rows)

if __name__=="__main__":
    compare(*[Path(s).resolve() for s in sys.argv[1:]])
