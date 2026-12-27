"""Check a *candidate* with sync350 schedule and its own big-endian u16 expected outputs.

This is a new runner. Frozen bench, probe, check_bus, teacher SRAM/TB and public inputs
are verified and reused unchanged. No invocation or modification of the release run.py.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess as sp
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
COMMON = HERE.parents[1] / "common"
BASE = COMMON / "baseline/fa350"
TOOLS = COMMON / "tools"


def require(test, msg):
    if not test:
        raise RuntimeError(str(msg))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def run(folder, log, cmd, cwd=None, seconds=300):
    cmd = list(map(str, cmd))
    cwd = cwd or folder
    with (folder / "commands.log").open("a") as f:
        print("cd", shlex.quote(str(cwd)), "&&", shlex.join(cmd), file=f)
    with (folder / log).open("w") as f:
        p = sp.run(cmd, cwd=cwd, stdout=f, stderr=sp.STDOUT, timeout=seconds)
    lines = (folder / log).read_text(errors="replace")
    require(not p.returncode and not re.search(r"(?im)\b(?:fatal|error|fail):", lines),
            f"see {folder/log}, rc={p.returncode}\n{lines[-850:]}")
    return lines


def write_mem(raw):
    # One four-digit hex code per line, LF required for bench's fixed fseek offsets.
    return np.frombuffer(raw.hex().encode(), "S4").astype("S5").tobytes().replace(b"\0", b"\n")


def course(dest, design, data):
    folder = dest / "teacher"
    folder.mkdir()
    x, y = data[0]
    for idx, name in enumerate(("q", "k", "v", "expected")):
        raw = (x + y)[idx*1024:(idx+1)*1024]
        (folder / f"{name}.mem").write_bytes(write_mem(raw))
    log = run(folder, "course.log", ["bash", TOOLS/"course.sh", design, folder, "base2"])
    work = Path(log.splitlines()[0].removeprefix("results "))
    require("PASS: all 512 output words match golden (350 compute cycles)" in log, folder)
    require("COURSE cycles=350 first=210 last=350 read_beats=192 write_beats=64 "
            "read_words=1536 write_words=512 order=strict" in log, folder)
    for src in ("compile.log", "sim.log", "build/rtl_output.mem"):
        shutil.copyfile(work / src, folder / Path(src).name)
    require(bytes.fromhex((folder / "rtl_output.mem").read_text()) == y, "teacher readback")


def check_chunk(job, dest, data, sim, check_trace):
    name, plan = job
    folder = dest / name
    folder.mkdir()
    (folder / "plan.txt").write_text("".join(" ".join(map(str, row)) + "\n" for row in plan))
    for field, filename in enumerate(("qkv.mem", "expected.mem")):
        raw = b"".join(data[p[0]][field] for p in plan)
        (folder / filename).write_bytes(write_mem(raw))
    log = run(folder, "sim.log", ["vvp", "-N", sim, "+PLAN=plan.txt", "+QKV=qkv.mem",
                                 "+EXPECT=expected.mem", f"+TOTAL={len(plan)}"],
              seconds=max(180, len(plan)*4))
    aborts = sum(bool(p[5]) for p in plan)
    n = len(plan) - aborts
    require(re.findall("^END .+$", log, re.M) == [f"END {n} {aborts}"] and "RESET_ACCESS" not in log, folder)
    frames = [list(map(int, s.split()[1:])) for s in log.splitlines() if s.startswith("FRAME ")]
    state = [list(map(int, s.split()[1:])) for s in log.splitlines() if s.startswith("BUFFER ")]
    require(len(frames) == len(plan) and len(state) == n, folder)
    traces = [[] for p in plan]
    with (folder / "bus.log").open() as f:
        for s in f:
            seq, c, reset, wr, addr, payload = s.split()
            require(reset == "0" and 0 <= int(seq) < len(plan), s)
            traces[int(seq)].append((int(c), int(wr), int(addr, 16), int(payload, 16)))
    got = bytes.fromhex((folder / "actual.mem").read_text())
    require(len(got) == n*1024, "readback count")
    rows, done, adjacent = [], 0, 0
    for j, (idx, q, k, v, o, cut, phase, flags) in enumerate(plan):
        x, y = data[idx]
        check_trace(traces[j], x, y, (q,k,v,o), cut)
        seq, ident, tick, cyc, nq, nk, nv, nw, first, last, stop, stale = frames[j]
        require((seq,ident,cyc,stop,stale) == (j,idx,cut or 350,cut,0), frames[j])
        if not cut:
            require((nq,nk,nv,nw,first,last) == (64,64,64,64,210,350), frames[j])
            require(state[done] == [j,64,7,57,21,21], state[done])
            require(got[1024*done:1024*(done+1)] == y, f"readback id={idx}")
            done += 1
        if flags & 4 and j and plan[j-1][-1] & 4:
            require(tick == frames[j-1][2] + 350, "non-adjacent start")
            adjacent += 1
        rows.append(dict(run=name, entry=seq, id=idx, tick=tick, cycles=cyc, reads=nq+nk+nv,
                         writes=nw, first=first, last=last, cut=cut, phase=phase, flags=flags,
                         bases=f"{q}/{k}/{v}/{o}", qkv_sha256=sha(x), expected_sha256=sha(y),
                         rtl_sha256=sha(got[1024*(done-1):1024*done]) if not cut else "aborted"))
    # Keep raw bus log losslessly, keep readback in binary, regenerate .mem on replay.
    bus = (folder / "bus.log").read_bytes()
    (folder / "bus.log.gz").write_bytes(gzip.compress(bus, compresslevel=2, mtime=0))
    (folder / "actual.u16be").write_bytes(got)
    for f in ("qkv.mem", "expected.mem", "actual.mem", "bus.log"):
        (folder / f).unlink()
    info = dict(name=name, completed=n, aborted=aborts, adjacent=adjacent,
                bus_beats=sum(map(len,traces)), raw_bus_sha256=sha(bus), readback_sha256=sha(got))
    print("PASS", name, f"complete={n} aborts={aborts} adjacent={adjacent}", flush=True)
    return rows, info


def execute(args, dest):
    require(__debug__, "remove -O")
    design = args.design.resolve()
    require(design != BASE.resolve(), "use run.py for the frozen baseline, check.py for candidates")
    run(dest, "frozen.log", [sys.executable, "-B", TOOLS/"verify.py"])
    sys.path[:0] = [str(COMMON/"golden"), str(BASE)]
    import reference
    from check_bus import BASE as addresses, check_trace
    public = reference.public()[0].astype(">u2").tobytes()
    expected = args.expected.read_bytes()
    require(len(expected) == 1200*1024, "expected must be 1200x16x32 >u2")
    count = args.count if args.count is not None else 1200-args.start
    require(0 <= args.start < 1200 and 1 <= count <= 1200-args.start and args.jobs > 0, "bad range/jobs")
    sources = (design / "synth.f").read_text().splitlines()
    require(sources and len(set(sources))==len(sources) and
            all(not Path(s).is_absolute() and ".." not in Path(s).parts for s in sources), "synth.f")
    files = [design/"synth.f", *(design/s for s in sources), BASE/"SHA256SUMS", TOOLS/"course.sh",
             TOOLS/"course_watch.sv", Path(__file__).resolve(), args.expected.resolve()]
    extra = 0
    if args.stress:
        files.extend(p.resolve() for p in args.stress)
        xx, yy = (p.read_bytes() for p in args.stress)
        extra = len(yy)//1024
        require(extra and len(xx) == extra*3072 and len(yy) == extra*1024, "stress shape")
        public += xx
        expected += yy
    data = [(public[i*3072:(i+1)*3072], expected[i*1024:(i+1)*1024]) for i in range(1200+extra)]
    def hashes():
        return {str(f):sha(f.read_bytes()) for f in files}
    fingerprints = hashes()
    save(dest/"inputs.json", dict(kind="candidate", command=shlex.join([sys.executable,"-B",*sys.argv]),
          cwd=os.getcwd(), python=sys.version, numpy=np.__version__, EXP_MODE=1, sha256=fingerprints))
    for tool in ("iverilog","vvp"):
        run(dest, tool+".log", [tool,"-V"])
    course(dest, design, data)
    ids = range(args.start, args.start+count)
    jobs = min(count, args.jobs)
    plans = []
    for j in range(jobs):
        plans.append((f"public_{j:02d}", [(i,*addresses,0,0,0) for i in ids[j*count//jobs:(j+1)*count//jobs]]))
    if args.protocol == "full":
        plans.append(("protocol", [tuple(map(int,s.split())) for s in
                                   (BASE/"data/stress.txt").read_text().splitlines()]))
    elif args.protocol == "short":
        plans.append(("protocol", [(583,*addresses,127,0,0),(560,*addresses,0,0,0),
                   (583,*addresses,349,1,0),(560,*addresses,0,0,0),(7,1024,1536,0,512,0,0,3),
                   (2,*addresses,0,0,4),(0,*addresses,0,0,4)]))
    if extra:
        plans.append(("stress", [(1200+j,*addresses,0,0,0) for j in range(extra)]))
    with tempfile.TemporaryDirectory(prefix="candidate-") as work:
        sim = Path(work)/"sim"
        run(dest, "compile.log", ["iverilog","-g2012","-s","bench","-s","probe","-o",sim,
              "-f","synth.f", BASE/"tb/simple_sram_8port.v", BASE/"tb/bench.sv", BASE/"tb/probe.sv"], design)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            outputs = list(pool.map(lambda job:check_chunk(job,dest,data,sim,check_trace), plans))
    rows = [r for group,_ in outputs for r in group]
    info = [r for _,r in outputs]
    with (dest/"frames.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    actual = b"".join((dest/name/"actual.u16be").read_bytes() for name,_ in plans[:jobs])
    require(actual == b"".join(data[i][1] for i in ids), "public readback")
    require(hashes() == fingerprints, "inputs changed during simulation")
    save(dest/"summary.json", dict(kind="candidate", status="PASS", teacher_id=0, public_start=args.start,
        public_count=count, public_words=count*512, public_actual_sha256=sha(actual),
        extra_count=extra, protocol=args.protocol, first=210, last=350, cycles=350,
        reads=192, writes=64, mismatch=0, runs=info))
    print(f"PASS candidate EXP_MODE=1 teacher=0 public={count} extra={extra} words={count*512} "
          f"mismatch=0 cycles=350 protocol={args.protocol}",flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("design","expected","out"):
        p.add_argument(arg,type=Path)
    p.add_argument("--start",type=int,default=0)
    p.add_argument("--count",type=int)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--protocol",choices=("none","short","full"),default="full")
    p.add_argument("--stress",type=Path,nargs=2,metavar=("QKV","EXPECTED"))
    args = p.parse_args()
    dest = args.out.resolve()
    dest.mkdir(exist_ok=True,parents=True)
    require(not any(dest.iterdir()),"use an empty directory")
    try:
        execute(args,dest)
    except BaseException:
        import traceback
        (dest/"failure.log").write_text(traceback.format_exc())
        raise
