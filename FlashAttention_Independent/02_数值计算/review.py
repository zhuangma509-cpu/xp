"""Cross-check raw RTL logs, bus contents, independent targets and implementation reports.
Run with replay.sh. No writes to any input directory.
"""
import csv
from decimal import Decimal, localcontext
from functools import cache
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "common"
BASE = COMMON / "baseline/fa350"
sys.path.insert(0, str(COMMON / "golden"))
import reference as ref

MODES = ("lut", "base2", "curve10", "u5", "u10", "u14", "curve10_u10")
ORIGIN = (0, 512, 1024, 1536)


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def save(path, items):
    with path.open("x", newline="") as f:
        w = csv.DictWriter(f, list(items[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(items)


def sha(data):
    return sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text())


def check_sources(exp, fixed):
    sources = (BASE / "synth.f").read_text().splitlines()
    for m in MODES[2:]:
        design = (exp if m == "curve10" else fixed / m) / "design"
        changes = set()
        for name in [*sources, "design.xdc", "synth.f"]:
            if (BASE / name).read_bytes() != (design / name).read_bytes():
                changes.add(name)
        if "curve10" in m:
            changes.remove("rtl/opt_exp_lane.v")
            assert (design/"rtl/opt_exp_lane.v").read_bytes() == (exp/"design/rtl/opt_exp_lane.v").read_bytes()
        if m != "curve10":
            changes.remove("rtl/direct4.sv")
            for line in (design / "candidate.sha256").read_text().splitlines():
                digest, rel = line.split()
                assert sha((design / rel).read_bytes()) == digest, (m, rel)
        assert not changes, (m, changes)
    for line in rows(exp / "files.csv"):
        path = line["path"]
        assert sha((BASE / path).read_bytes()) == line["frozen_sha256"]
        assert sha((exp / "design" / path).read_bytes()) == line["candidate_sha256"]
    print("PASS source identity: 9 HDL files, constraints, 5 candidate trees")


# Build expected wire data using column/row permutations and the producer time of each tile.
# This does not call the simulator's checker. It also covers arbitrary base permutations and cuts.
indices = np.arange(1536).reshape(6, 8, 32)
inputs = [indices[i].T for i in (0, 2, 3, 1)]
inputs.extend([indices[4].reshape(-1, 8), indices[5].reshape(8, 4, 8).transpose(1, 0, 2).reshape(-1, 8)])
ORDER = np.vstack([*inputs, np.arange(1536, 2048).reshape(-1, 8)])
ready = 210 + 2 * np.arange(64).reshape(2, 4, 8).transpose(0, 2, 1).ravel()
writes = np.maximum.accumulate(ready - np.arange(64)) + np.arange(64)
CYCLES = np.r_[np.arange(2, 194), writes].tolist()
assert len(CYCLES) == 256 and CYCLES[192] == 210 and CYCLES[-1] == 350


@cache
def prefixes(bases):
    addr = np.array(bases)[ORDER // 512] + ORDER % 512
    return [f" {c} 0 {int(j >= 192)} {sum(int(w) << (11*k) for k,w in enumerate(group)):022x} ".encode()
            for j, (c, group) in enumerate(zip(CYCLES, addr))]


def replay_chunk(folder, summary, records, data, sm):
    plan = [list(map(int, line.split())) for line in (folder/"plan.txt").read_text().splitlines()]
    log = (folder/"sim.log").read_text()
    assert not re.search(r"FAIL:|FATAL:|ERROR:|RESET_ACCESS", log), folder
    n, a = summary["completed"], summary["aborted"]
    assert log.splitlines()[-2] == f"END {n} {a}" and "$finish" in log.splitlines()[-1], folder
    detail = [list(map(int, s.split()[1:])) for s in log.splitlines() if s.startswith("FRAME ")]
    assert len(plan) == len(records) == len(detail) == n + a
    if sm:
        assert [s for s in log.splitlines() if s.startswith("SM ")] == [
            f"SM id={p[0]} P=256 A=16 rows=32 batches=34" for p in plan]
    raw = gzip.decompress((folder / "bus.log.gz").read_bytes())
    assert sha(raw) == summary["raw_bus_sha256"] and raw.count(b"\n") == summary["bus_beats"]
    actual = (folder / "actual.u16be").read_bytes()
    assert sha(actual) == summary["readback_sha256"] and len(actual) == n*1024
    pos = output = 0
    for j, (p, r, frame) in enumerate(zip(plan, records, detail)):
        i, q, k, v, o, cut, phase, flags = p
        bases = (q, k, v, o)
        if folder.name != "protocol":
            assert bases == ORIGIN and (cut, phase, flags) == (0, 0, 0)
        assert frame[:4] == [j, i, int(r["tick"]), cut or 350] and frame[-2:] == [cut, 0]
        assert [int(r[s]) for s in ("entry","id","cycles","cut","phase","flags")] == [j,i,cut or 350,cut,phase,flags]
        assert r["bases"] == "/".join(map(str, bases))
        x, y = data[i]
        assert r["qkv_sha256"] == sha(x) and r["expected_sha256"] == sha(y)
        if not cut:
            assert frame[4:10] == [64,64,64,64,210,350] and f"BUFFER {j} 64 7 57 21 21\n" in log
            assert actual[output:output+1024] == y and r["rtl_sha256"] == sha(y), (folder, j, i)
            output += 1024
        if flags & 4 and j and plan[j-1][-1] & 4:
            assert frame[2] == detail[j-1][2] + 350
        payload = np.frombuffer(x+y, ">u2")[ORDER[:, ::-1]].tobytes().hex().encode()
        seq = str(j).encode()
        want = b"".join(seq + lead + payload[32*b:32*b+32] + b"\n"
                        for b, lead in enumerate(prefixes(bases)) if not cut or CYCLES[b] <= cut)
        assert raw.startswith(want, pos), (folder, j, i, "bus contents")
        pos += len(want)
    assert pos == len(raw) and output == len(actual)
    return [p[0] for p in plan]


def replay(folder, mode, data, quick, sm, num):
    report = read(folder / "summary.json")
    n = 8 if quick else 1200
    extra = (2 if sm else (0 if mode == "curve10" else 32)) if quick else 32
    assert report["cycles"] == 350
    if sm:
        assert report["EXP_MODE"] == int(mode != "lut") and report["mode"] == mode
        assert sha(gzip.decompress((folder / "rows.bin.gz").read_bytes())) == report["expected_rows_sha256"]
        digests = report["files"]
    else:
        inputs = read(folder / "inputs.json")
        assert inputs["EXP_MODE"] == 1 and report["status"] == "PASS"
        assert bytes.fromhex((folder / "teacher/rtl_output.mem").read_text()) == data[0][1]
        assert "PASS: all 512 output words match golden (350 compute cycles)" in (folder/"teacher/course.log").read_text()
        digests = inputs["sha256"]
    # Validate by input role so an old absolute path never supplies bytes to a new run.
    if sm:
        design = folder.parents[1]/"design" if mode=="curve10" else BASE
        sources = [BASE/"tb/simple_sram_8port.v", BASE/"tb/probe.sv", folder/"bench.sv", HERE/"exp/check_sm.sv"]
    else:
        design = folder.parent/"design"
        sources = [design/"synth.f", BASE/"SHA256SUMS", COMMON/"tools/course.sh",
                   COMMON/"tools/course_watch.sv", HERE/"sim/check.py"]
        oracle = folder.parent if mode=="curve10" else num
        sources.append(oracle/f"{mode}.public.u16be")
        if extra:
            sources.extend([oracle/"stress.qkv.u16be",oracle/f"{mode}.stress.u16be"])
    sources.extend(design / name for name in (BASE/"synth.f").read_text().splitlines())
    assert len(sources) == len(digests)
    assert {p.name:sha(p.read_bytes()) for p in sources} == {Path(p).name:k for p,k in digests.items()}, folder
    frames = rows(folder / "frames.csv")
    public, stress = [], []
    total = done = aborted = 0
    for run in report["runs"]:
        key = run["name"]
        subset = [r for r in frames if r["run"] == key]
        ids = replay_chunk(folder / key, run, subset, data, sm)
        if key == "protocol":
            done, aborted = run["completed"], run["aborted"]
            if not quick:
                assert (folder/key/"plan.txt").read_text() == (BASE/"data/stress.txt").read_text()
        elif key == "stress":
            stress.extend(ids)
        else:
            assert key.startswith("public_")
            public.extend(ids)
        total += run["bus_beats"]
    assert (done, aborted) == ((0,0) if sm else ((5,2) if quick else (122,86)))
    assert public == list(range(n)) and stress == list(range(1200,1200+extra))
    assert len(frames) == n + extra + done + aborted
    digest = sha(b"".join(data[i][1] for i in public))
    assert digest == report["public_actual_sha256"]
    print(f"PASS {mode} {'P+A' if sm else 'core'} public={n} stress={extra} protocol={done}+{aborted} beats={total}")
    return dict(mode=mode, monitor="P+A" if sm else "core", public=n, stress=extra,
                public_stress_words=(n+extra)*512, protocol_done=done, protocol_abort=aborted,
                bus_beats_with_protocol=total, mismatches=0, public_u16be_sha256=digest)


def arithmetic(num, exp, fixed, quick, out):
    x, meta = ref.public()
    stress = np.fromfile(num/"stress.qkv.u16be", ">u2").reshape(32,3,16,32).astype("i8")
    assert np.array_equal(x[0], x[520]) and np.array_equal(x[520], x[521])
    assert (num/"stress.qkv.u16be").read_bytes() == (exp/"stress.qkv.u16be").read_bytes()
    unique = np.sort(np.unique([row["sha"] for row in meta], return_index=True)[1])
    assert len(unique) == 1198
    metrics = {(r["mode"],r["dataset"],r["group"]): r for r in rows(num/"metrics.csv")}
    results = []
    for label, frames in (("public",x),("stress",stress)):
        real, target = ref.mathematical(frames)
        assert target.astype(">u2").tobytes() == (num/f"ideal_target.{label}.u16be").read_bytes()
        for m in MODES:
            raw = (num/f"{m}.{label}.u16be").read_bytes()
            y = np.frombuffer(raw,">u2").astype("i8").reshape(target.shape)
            if m in ("lut","base2"):
                assert np.array_equal(y, ref.integer(frames,m))
            if m == "curve10":
                assert raw == (exp/f"{m}.{label}.u16be").read_bytes()
            if m in MODES[3:]:
                root = "curve10" if m == "curve10_u10" else "base2"
                full = np.fromfile(num/f"{root}.{label}.u16be",">u2").reshape(y.shape)
                assert np.abs(y - full).max() <= 1
            groups = {"all":np.arange(len(frames))}
            if label == "public":
                groups.update(teacher=np.array([0]), unique=unique)
            for group, ix in groups.items():
                stats = ref.metrics(y[ix], real[ix], target[ix], ix)
                orig = metrics[(m,label,group)]
                assert all(float(orig[k]) == v for k,v in stats.items()), (m,label,group)
                results.append(dict(mode=m,dataset=label,group=group,**stats))
    save(out/"metrics.csv", results)
    # Direct 110-digit evaluation of selected real targets, independent of division and table code.
    with localcontext() as ctx:
        ctx.prec = 110
        for frame,r,c,want in ((x[938],12,2,37590),(x[552],0,0,28196),(stress[1],0,0,32745),
                               (stress[2],0,0,32511),(stress[4],0,0,65535)):
            q,k,v = frame
            s = [sum(int(a)*int(b) for a,b in zip(q[r],key)) for key in k]
            w = [(Decimal(z-max(s))/65536).exp() for z in s]
            assert round(sum(a*int(b) for a,b in zip(w,v[:,c]))/sum(w)) == want
        if not quick:
            tails = rows(exp/"tails/rtl.csv")
            seen = {}
            for item in tails:
                m = item["mode"]
                folder = exp/"tails"/item["case"]
                q,k,v,y = [np.frombuffer(bytes.fromhex((folder/f"{name}.mem").read_text()),">u2")
                           .astype("i8").reshape(16,32) for name in ("q","k","v","rtl_output")]
                d = int(item["gap"])
                s = q @ k.T
                gaps = np.full_like(s,d)
                gaps[:,int(item["peak"])] = 0
                assert np.array_equal(s.max(1,keepdims=True)-s, gaps)
                seen.setdefault((d,item["peak"]), np.stack([q,k,v]))
                assert np.array_equal(seen[d,item["peak"]], np.stack([q,k,v]))
                z = 15*(-Decimal(d)/65536).exp()
                assert round(65535*z/(1+z)) == int(item["target"])
                assert (y[:,::2] == int(item["pred"])).all() and (y[:,1::2] == 65535-int(item["pred"])).all()
                assert "PASS: all 512" in (folder/"run.log").read_text()
                if d == 433476:
                    assert int(item["target"]) == 1292 and y[0,0] == (1265 if m == "curve10" else 1294)
            assert len(tails) == 36 and len(seen) == 12
    assert "PASS lut=1056822 base2=1056822 curve10=1056822 holds=13225" in (exp/"unit.log").read_text()
    assert "PASS frames=1232 rows=39424 holds=39618 longest=15" in (exp/"sm_stall.log").read_text()
    assert {r["name"] for r in rows(exp/"negative/faults.csv") if "FATAL:" in r["reason"]} == {
        "tie_parity","top_bit","stall"}
    assert "lane=7 addr=2047" in (fixed/"negative/expected_failure.log").read_text()
    print("PASS metrics, 7 designs x 4 scopes, Decimal targets, limits, negative controls")



def unequal(mode, exp, fixed, out):
    """Independent scalar check. Extend exp/unequal.py to the four mixed-width cores."""
    from fractions import Fraction
    import subprocess

    q, k, v = np.zeros((3,16,32),dtype=np.int64)
    q[:,:2] = (65535,1)
    k[8,:2] = (6,40334)
    k[[0,*range(9,16)],1] = 68
    v[8,1::2] = v[:8,::2] = v[9:,::2] = 65535
    s = q @ k.T
    assert list(s[0]) == [68, *([0]*7), 433544, *([68]*7)]
    with localcontext() as ctx:
        ctx.prec = 110
        w = [(Decimal(int(i-s.max()))/65536).exp() for i in s[0]]
        true = [round(sum(a*int(b) for a,b in zip(w,v[:,j]))/sum(w)) for j in range(2)]
    assert true == [1292,64243]
    summary = []
    for m, drop in zip(MODES, (0,0,0,5,10,14,10)):
        # Only 3 delta values enter the online datapath: 0, 68, 433476.
        # Use independently specified Q15 codes, then do all subsequent rounding on exact fractions.
        p,a = (32733,43) if "curve10" in m else (32768,44)
        d = 2*(32768+7*a) + round(Fraction((32768+7*p)*a,16384))
        b = 1 << drop
        even = round(Fraction((32768+7*p)*65535,b))
        uv = [round(Fraction(7*a*65535,b)) + round(Fraction(even*a,32768)), 32768*65535//b]
        pred = [round(Fraction(2*t*b,d)) for t in uv]
        y = np.tile(pred,(16,16))
        design = BASE if m in MODES[:2] else (exp if m=="curve10" else fixed/m)/"design"
        folder = (HERE/"audit" if mode=="check" else out)/"unequal"/m
        if mode != "check":
            folder.mkdir(parents=True)
            for tag, mat in zip(("q","k","v","expected"), (q,k,v,y)):
                np.savetxt(folder/f"{tag}.mem", mat.ravel(), fmt="%04x")
            cmd = ["bash", COMMON/"tools/course.sh", design, folder, "lut" if m=="lut" else "base2"]
            with (folder/"run.log").open("x") as fp:
                subprocess.run(cmd, stdout=fp, stderr=subprocess.STDOUT, check=True)
            tmp = Path((folder/"run.log").read_text().splitlines()[0].removeprefix("results "))
            (folder/"rtl_output.mem").write_bytes((tmp/"build/rtl_output.mem").read_bytes())
        for tag, mat in zip(("q","k","v","expected","rtl_output"), (q,k,v,y,y)):
            assert bytes.fromhex((folder/f"{tag}.mem").read_text()) == mat.astype(">u2").tobytes()
        log = (folder/"run.log").read_text()
        assert "first=210 last=350" in log and "order=strict" in log and "PASS: all 512" in log
        if mode=="check" and m in MODES[:3]:
            assert (exp/"unequal"/m/"rtl_output.mem").read_bytes() == (folder/"rtl_output.mem").read_bytes()
        summary.append(dict(mode=m,drop=drop,P68=p,A=a,D=d,even=pred[0],odd=pred[1],
                            target_even=true[0],target_odd=true[1],error_even=pred[0]-true[0],
                            error_odd=pred[1]-true[1],words=512,rtl_mismatches=0))
    save(out/"unequal.csv",summary)
    print("PASS unequal tails: 7 teacher testbench readbacks, 3584 words, both polarities")


def physical(name, root):
    def slack(folder):
        return (folder/"route_timing.rpt").read_text().split("WNS(ns)",1)[1].splitlines()[2].split()
    lut = name == "lut"
    stage = "synth" if lut else "reopen"
    r = root / stage
    hier = (r/"route_util_hier.rpt").read_text()
    assert "Vivado v.2025.2" in hier and "xc7a35tcpg236-1" in hier
    cells = [[f.strip() for f in line.split("|")[1:-1]] for line in hier.splitlines() if line.count("|") == 11]
    top = next(row for row in cells if row[0] == "flash_attention_top")
    assert sum(row[0]=="array" and row[-1]=="64" for row in cells)==1
    sl = slack(r)
    record = dict(mode=name, stage=stage, **dict(zip("LUT logic LUTRAM SRL FF RAMB36 RAMB18 DSP".split(),top[2:])),
                  WNS=sl[0],TNS=sl[1],WHS=sl[4],THS=sl[5],WPWS=sl[8],status="synth_only",
                  routed="",DRC="",XDCH_2="",RTGT_1="",result_sha256="")
    if name != "base2_archive":
        log = (root / "console.log").read_text()
        assert f"generics=EXP_MODE={int(not lut)} sources=9" in log
        assert not re.search(r"^(ERROR|CRITICAL WARNING):", log, re.M)
        if lut:
            assert "LUT_SYNTH_ONLY_COMPLETE" in log
            return record
        for marker in ("COMPLETE reports only.", "CHECK_COMPLETE", "PRE_OR_CLR_PINS=0", "LINKED=0"):
            assert marker in log
        for line in (root/"checkpoints.sha256").read_text().splitlines():
            digest, file = line.split()
            assert sha((root/file).read_bytes()) == digest
        assert sl == (root/"p14/extended.rpt").read_text().split("WNS(ns)",1)[1].splitlines()[2].split()
    assert sl == slack(root/"physopt")
    active = (r/"active.xdc").read_text()
    for tag in ("create_clock -period 14.000 -name clk","HD.CLK_SRC BUFGCTRL_X0Y16",
                "DIRECTION == IN && NAME != clk","[all_outputs]"):
        assert tag in active
    for kind in ("input","output"):
        for end in ("min","max"):
            assert f"set_{kind}_delay -clock clk -{end} 2.000" in active
    checks = re.findall(r"checking (\w+) \((\d+)\)", (r/"route_check.rpt").read_text())
    assert len(set(checks)) == 12 and all(int(v)==0 for k,v in checks)
    status = (r/"route_status.rpt").read_text()
    n, done, failed = [int(re.search(r"# of "+key+r"\.+\s*:\s*(\d+)",status)[1])
                       for key in ("routable nets","fully routed nets","nets with routing errors")]
    assert n == done > 0 and failed == 0
    rules = (r/"route_drc.rpt").read_text()
    drc = int(re.search(r"Checks found:\s+(\d+)",rules)[1])
    assert drc == sum(map(int, re.findall(r"^\|[^|]*\|\s*Warning\s*\|[^|]*\|\s*(\d+)",rules,re.M)))
    methods = (r/"methodology.rpt").read_text()
    counts = [int(re.search(r"^\|\s*"+tag+r"\s*\|[^|]*\|[^|]*\|\s*(\d+)", methods, re.M)[1])
              for tag in ("XDCH-2","RTGT-1")]
    passed = all(float(sl[i]) >= 0 for i in (0,4,8)) and all(float(sl[i]) == 0 for i in (1,2,5,6,9,10))
    record.update(status="STA_met" if passed else "STA_failed", routed=n, DRC=drc, XDCH_2=counts[0],
                  RTGT_1=counts[1], result_sha256=sha((root/"result.dcp").read_bytes()))
    print(f"STA {name} {record['status']} WNS={sl[0]} WHS={sl[4]} DRC={drc}")
    return record


def main(mode, num, exp, fixed, out):
    quick = mode == "quick"
    check_sources(exp, fixed)
    unequal(mode,exp,fixed,out)
    arithmetic(num,exp,fixed,quick,out)
    raw = ref.public()[0].astype(">u2").tobytes() + (num/"stress.qkv.u16be").read_bytes()
    result = []
    for m in MODES:
        y = b"".join((num/f"{m}.{d}.u16be").read_bytes() for d in ("public","stress"))
        data = [(raw[3072*i:3072*i+3072], y[1024*i:1024*i+1024]) for i in range(1232)]
        if m in MODES[:3]:
            result.append(replay(exp/"internal"/m, m, data, quick, True, num))
        if m in MODES[2:] and (not quick or m in ("curve10","u10","curve10_u10")):
            folder = (exp/("smoke" if quick else "rtl")) if m == "curve10" else fixed/m/"rtl"
            result.append(replay(folder, m, data, quick, False, num))
    save(out/"rtl.csv", result)
    if mode in ("check", "full"):
        paths = {"base2_archive": HERE.parents[1]/"work/nz/fa_verify/physical/sync350",
                 "lut": exp/"lut_ooc", "curve10": exp/"ooc",
                 "u10": fixed/"u10/ooc", "curve10_u10": fixed/"curve10_u10/ooc"}
        save(out/"physical.csv", [physical(m, root) for m, root in paths.items()])


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Use python3 -B without -O")
    main(sys.argv[1], *(Path(arg).resolve() for arg in sys.argv[2:]))
