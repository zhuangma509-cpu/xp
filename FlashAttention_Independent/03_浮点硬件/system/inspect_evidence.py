"""Read existing implementation reports, validate common endpoint/bus data, hash sources."""
import csv
import json
from pathlib import Path
import hashlib

here = Path(__file__).resolve().parent
topic = here.parent
root = topic.parents[1]
base = topic.parent / "common/baseline/fa350"
verify = root / "work/nz/fa_verify"
phys = verify / "physical/sync350/reopen"
inputs = set()


def read(p):
    inputs.add(p)
    return p.read_text()


def records(path):
    return list(csv.DictReader(read(path).splitlines()))


def row(path, **match):
    selected = [r for r in records(path) if all(r[k] == str(v) for k,v in match.items())]
    assert len(selected) == 1, match
    return selected[0]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if not __debug__:
        raise RuntimeError("never use -O")
    assert len(read(base/"synth.f").splitlines()) == 9
    for f in read(base/"synth.f").splitlines():
        inputs.add(base/f)
    xdc = lambda path: [l for l in read(path).splitlines() if l and not l.startswith("#")]
    assert xdc(base/"design.xdc") == xdc(topic/"physical/design.xdc")
    print("PASS same XDC commands", xdc(base/"design.xdc"))
    for p in (root/"大作业-FA模块.pdf",root/"大作业材料整合/FlashAttention大作业指南.pdf",
              verify/"docs/storage.md",verify/"docs/timing.md",verify/"golden/README.md",
              root/"work/nz/fa_signoff/技术验收报告.md",root/"work/nz/fa_signoff/最终决策摘要.md",
              base/"DESIGN.md", topic/"model/run.sh", here/"account.py", Path(__file__).resolve()):
        inputs.add(p)
    code=root/"大作业材料整合/code"
    for p in ("rtl/flash_attention_top.v","rtl/simple_sram_8port.v","tb/tb_flash_attention.v",
              "build/q.mem","build/k.mem","build/v.mem"):
        inputs.add(code/p)
    for k in "qkv":
        assert sha(code/f"build/{k}.mem") == sha(base/f"data/sample/{k}.mem")
    assert sha(code/"rtl/simple_sram_8port.v") == sha(base/"tb/simple_sram_8port.v")
    assert sha(code/"tb/tb_flash_attention.v") == sha(base/"tb/tb_flash_attention.v")
    print("PASS teacher stimulus and test sources unchanged")
    r=read(phys/"route_util_hier.rpt")
    for name, expected in (("flash_attention_top",[11067,8457,2385,225,9180,0,0,73]),
                           ("array",[1844,1536,204,104,3118,0,0,64]),
                           ("sm",[2669,2665,0,4,2156,0,0,0]),
                           ("math[0].unit",[638,611,0,27,705,0,0,0])):
        fields, = [[i.strip() for i in line.split("|")[1:-1]] for line in r.splitlines()
                   if line.startswith("|") and line.split("|")[1].strip()==name]
        assert list(map(int,fields[2:])) == expected
        print("PASS resources", name, *expected)
    t=read(phys/"route_timing.rpt").splitlines()
    first = next(i for i,v in enumerate(t) if "WNS(ns)" in v)
    assert list(map(float,t[first+2].split()[:8])) == [.155,0.,0.,44388.,.05,0.,0.,44388.]
    assert "Checks found: 162" in read(phys/"route_drc.rpt")
    assert "401" in next(z for z in read(phys/"methodology.rpt").splitlines() if "| XDCH-2" in z)
    for rel in ("route_status.rpt","route_check.rpt","route_util.rpt"):
        inputs.add(phys/rel)
    cost=row(verify/"audit/expanded_counts/cost.csv",cycles=350,mode="base2")
    assert [int(cost[k]) for k in ("prefix","issue","gap","tail","mac","both","peak_rsv",
                                   "peak_a","peak_b")] == [35,256,0,59,16384,192,24,9,5]
    print("PASS historical timing",t[first+2].split(),"schedule",cost)
    for block, n in (("QKV",520),("P",256),("total",768)):
        assert int(row(verify/"audit/storage/peaks.csv",cycles=350,exp=1,block=block)["live_words"]) == n
    sdf = records(root/"work/nz/fa_signoff/research/pulse/verified/pulse_exceptions.csv")
    assert {r["corner"]:int(r["cycle"]) for r in sdf} == {"slow":35,"fast":2}
    inputs.add(verify/"audit/expanded_counts/events.csv")
    print("PASS preserved historical pulse failures")
    qk = sha(topic/"model/evidence/qk_q18.i64be")
    for group, key in (("public","sha256_actual_q18_be"), ("array","actual_q18_i64be")):
        v=json.loads(read(topic/f"verify/{group}/summary.json"))
        counts = v["counts"] if group=="public" else v
        assert qk == v[key] and counts["mismatches"] == 0
    print("PASS two RTL QK checks against independent numerical archive", qk)
    hw = row(topic/"verify/scores.csv",group="all")
    sw = row(topic/"model/evidence/diagnostics.csv",case="e4_qk_base2")
    for key in ("score_mae","score_max","first_argmax_change","peak_set_change",
                "disjoint_peak","s37_overflow"):
        assert float(hw[key]) == float(sw[key]), key
    print("PASS QK score and peak diagnostics", hw["s37_overflow"],
          hw["overflow_queries"],hw["overflow_frames"])
    for name in ("fp8_quant","fp8_mul","fp8_dot","fp8_qk","fp8_qk8"):
        table="array" if name=="fp8_qk8" else "phases"
        a=row(topic/f"physical/evidence/{table}.csv",dut=name,stage="reopen")
        assert all(float(a[k]) == 0 for k in ("TNS","THS","setup_fail","hold_fail","routing_errors"))
        print(name, *(k+"="+a[k] for k in ("LUT","FF","DSP","lutram","srl","RAMB36","RAMB18",
                                            "WNS","WHS","routed","drc_warnings","xdch2")))
    print("SHA256 from project root")
    for p in sorted(inputs):
        print(sha(p), p.relative_to(root), sep="  ")


if __name__=="__main__":
    main()
