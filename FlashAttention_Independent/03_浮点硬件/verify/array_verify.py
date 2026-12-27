"""黑盒 8×8 UQ→E4M3→QK 子阵列。每个 CE 的有效、行号、标签、八列 38 位均严格比对。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import random
import tempfile

import numpy as np

from util import ROOT, command, dump, seal, sha, table, tools, write_gz
from oracle import onnx_e4m3fn, uq_table
import reference

SEED = 2026122608
MASK = 2**38 - 1


def lanes(a):
    return sum(int(x) << (16*j) for j, x in enumerate(a))


def q16_lookup():
    # 纯数学定义。乘积使用 int64，证明无须舍入到 Q16。
    values = [onnx_e4m3fn(code)*256 for code in range(127)]
    lut = [values[code] for code, _ in uq_table()]
    assert all(x.denominator == 1 for x in lut)
    return np.asarray(lut, dtype=np.int64)


class Plan:
    """事件队列以 ce=1 且非复位的沿编号，由末项输入安排未来 8 个期望行。"""
    def __init__(self, lut):
        self.lut = lut
        self.enabled = 0
        self.pending, self.coordinates = {}, {}
        self.rows = []
        self.counts = Counter()
        self.last = 0
        self.rng = random.Random(SEED)
        self.step(reset=True)

    def step(self, *, ce=1, valid=0, first=0, last=0, tag=0, a=0, b=0, reset=False):
        d = ((int(not reset)<<268) | (ce<<267) | (valid<<266) | (first<<265) |
             (last<<264) | (tag<<256) | (a<<128) | b)
        s = self.counts
        if reset:
            s["resets"] += 1
            s["reset_when_disabled"] += int(not ce)
            s["reset_on_visible"] += int(self.last != 0)
            s["flushed_rows"] += len(self.pending)
            self.pending.clear()
            self.last = 0
        elif ce:
            s["accepted" if valid else "bubbles"] += 1
            self.enabled += 1
            self.last, coord = self.pending.pop(self.enabled, (0, None))
            if coord is not None:
                self.coordinates[len(self.rows)] = coord
                s["fresh_rows"] += 1
                s["fresh_in_bubbles"] += int(not valid)
        else:
            s["stalls"] += 1
            s["held_rows"] += int(self.last != 0)
        self.rows.append((d, self.last))

    def poison(self, ce=1, reset=False):
        self.step(ce=ce, valid=int(not ce or reset), first=1, last=1,
                  a=self.rng.getrandbits(128), b=self.rng.getrandbits(128),
                  tag=self.rng.randrange(256), reset=reset)

    def tile(self, frame, idx, block_q, block_k, cut=32, gaps=False):
        q, k = (frame[m, s*8:s*8+8] for m, s in enumerate((block_q, block_k)))
        for j in range(cut):
            if gaps:
                for _ in range(self.rng.choices((0, 1, 2, 5), (56, 26, 13, 5))[0]):
                    self.poison(self.rng.randrange(2))
            # 末项取真实标签，其余拍均故意变化，查误采第一项 / 中间标签。
            tag = (idx*37 + block_q*2 + block_k + j-31) % 256
            self.step(a=lanes(q[:, j]), b=lanes(k[:, j]), valid=1,
                      tag=tag, first=int(j == 0), last=int(j == 31))
        if cut == 32:
            scores = self.lut[q] @ self.lut[k].T
            assert np.all((0 <= scores) & (scores <= MASK))
            for r in range(8):
                out_word = (1<<315) | (tag<<307) | (r<<304)
                out_word |= sum(int(v) << (38*j) for j, v in enumerate(scores[r]))
                when = self.enabled + 12 + r
                assert when not in self.pending
                self.pending[when] = (out_word, (idx, block_q*8+r, block_k*8))
            self.counts["all_tiles_issued"] += 1
        else:
            self.counts["partial_tiles"] += 1

    def flush(self):
        # Extra quiet cycles catch a spurious copy of a completed row.
        for _ in range(23):
            self.poison()
        assert not self.pending
        assert self.counts["fresh_rows"] + self.counts["flushed_rows"] == self.counts["all_tiles_issued"]*8

    def continuous(self, x, start):
        for fid, frame in enumerate(x, start):
            for qb, kb in ((0, 0), (0, 1), (1, 0), (1, 1)):
                self.tile(frame, fid, qb, kb)
        self.flush()
        assert list(self.coordinates)[:8] == list(range(44, 52))
        assert max(self.coordinates) == 147 + (len(x)-1)*128

    def pressure(self, x):
        # 0, 1, 2 include teacher/all-zero/full. Hold a row over a long stall.
        self.tile(x[0], 0, 0, 0)
        for _ in range(12):
            self.poison()
        assert self.last
        for _ in range(17):
            self.poison(0)
        self.poison(0, reset=True)
        for cut in range(1, 53):
            # Cut just after each possible input, in-flight delay, and each partial row.
            self.tile(x[2], 2, 1, 1, min(cut, 32))
            for _ in range(max(0, cut-32)):
                self.poison()
            self.poison(cut % 2, reset=True)
            self.tile(x[cut % 3], cut % 3, cut % 2, (cut // 2) % 2)
            self.flush()
        for j in range(96):
            fid = self.rng.randrange(len(x))
            self.tile(x[fid], fid, j % 2, (j // 2) % 2, gaps=True)
        self.flush()
        assert self.counts["flushed_rows"] and self.counts["held_rows"]

    def encoded(self):
        return "".join(f"{d:068x} {w:079x}\n" for d,w in self.rows).encode("ascii")


def run_plan(exe, path, plan, pressure=False, replay=None):
    path.mkdir()
    cycles = plan.encoded()
    args = ["vvp", "-N", str(exe), f"+N={len(plan.rows)}"]
    marker = (f"PASS cycles={len(plan.rows)} fresh_rows={plan.counts['fresh_rows']} "
              f"held_rows={plan.counts['held_rows']}")
    if replay is None:
        (path/"cycles.mem").write_bytes(cycles)
        log = command(args, path)
        assert marker in log
        data = (path/"actual.mem").read_bytes()
    else:
        stimuli, data = replay
        assert stimuli == cycles
        log = "RECHECK " + marker + "\n"
    rows, actual = [], {}
    for line in data.splitlines():
        key, word = line.split()
        i, val = int(key), int(word, 16)
        assert i not in actual and val == plan.rows[i][1]
        actual[i] = val
        if i in plan.coordinates:
            rows.append((plan.coordinates[i], [(val >> (38*k)) & MASK for k in range(8)]))
    assert list(actual) == [i for i, (_, word) in enumerate(plan.rows) if word]
    assert len(rows) == len(plan.coordinates)
    if pressure and replay is None:
        for name, at, mask in (("tag", 32, 1<<256), ("swap_lane0_lane1", 1, None)):
            lines = cycles.splitlines(keepends=True)
            original, expected = plan.rows[at]
            if mask is None:
                diff = ((original >> 128) ^ (original >> 144)) & 0xffff
                assert diff
                mask = (diff << 128) | (diff << 144)
            bad = original ^ mask
            lines[at] = f"{bad:068x} {expected:079x}\n".encode("ascii")
            (path/"cycles.mem").write_bytes(b"".join(lines))
            failure = command(args, path, expected_failure=True)
            assert "FAIL mismatch cycle=44 " in failure, failure[:1000]
            log += f"EXPECTED_FAILURE {name} input_cycle={at} xor={mask:068x}\n" + failure
    return log, data, cycles, rows


def run(out, n, jobs, replay_dir):
    import gzip
    out.mkdir(parents=True, exist_ok=False)
    lut = q16_lookup()
    x, meta = reference.public()
    selected = x[:n]
    q18 = (lut[selected[:,0]] @ lut[selected[:,1]].swapaxes(1, 2)) * 4
    target = q18.astype(">i8").tobytes()
    assert target == (ROOT / "model/evidence/qk_q18.i64be").read_bytes()[:len(target)]
    actual = np.full((n, 16, 16), -1, dtype=np.int64)
    all_logs, parts, counts = [], [], Counter()
    with tempfile.TemporaryDirectory(prefix="fp8-array-") as tmp:
        work = Path(tmp)
        exe = work / "qk8"
        if replay_dir is None:
            s = command(["iverilog","-g2012","-Wall","-s","tb_array","-o",str(exe),
                         "-f","rtl/array.f","verify/tb_array.sv"], ROOT)
            if s:
                raise RuntimeError("检查阵列编译警告\n" + s[:1000])

        def one(start):
            plan = Plan(lut)
            label = "pressure" if start < 0 else f"public_{start:04d}"
            if start < 0:
                plan.pressure(x)
            else:
                plan.continuous(selected[start:start+100], start)
            replay = None
            if replay_dir is not None:
                replay = [gzip.decompress((replay_dir/f"{label}_{field}.mem.gz").read_bytes())
                          for field in ("cycles","actual")]
            text, raw, stim, rows = run_plan(exe, work/label, plan, start<0, replay)
            write_gz(out/f"{label}_cycles.mem.gz", stim)
            write_gz(out/f"{label}_actual.mem.gz", raw)
            return start, label, plan.counts, len(plan.rows), text, rows

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for start, label, stats, cycles, log, rows in pool.map(one, [-1, *range(0,n,100)]):
                all_logs.append(label+"\n"+log)
                print(label, log.splitlines()[0], flush=True)
                if start < 0:
                    stress = dict(cycles=cycles, counts=dict(stats))
                else:
                    counts.update(stats)
                    for (fid, r, c), vals in rows:
                        assert (actual[fid,r,c:c+8] == -1).all()
                        actual[fid,r,c:c+8] = vals
                parts.append(dict(name=label, cycles=cycles, rows=len(rows),
                                  held=stats["held_rows"], mismatches=0))
    assert np.all(actual>=0) and np.array_equal(actual*4,q18)
    assert counts["fresh_rows"] == n * 32
    (out/"run.log").write_text("".join(all_logs))
    table(out/"runs.csv", parts)
    table(out/"frames.csv", [dict(id=i, suite=meta[i]["suite"], qkv_sha256=meta[i]["sha"],
                                 sha256_actual_q16=sha(y.astype(">i8").tobytes()),
                                 scores=y.size, maximum=int(y.max()), mismatches=0)
                               for i,y in enumerate(actual)])
    dump(out/"summary.json", dict(seed=SEED, frames=n, jobs=jobs,
        counts=dict(counts), stress=stress, score_words=actual.size,
        actual_q18_i64be=sha((actual*4).astype(">i8").tobytes()),
        simulator="archived" if replay_dir else "Icarus", mismatches=0, tools=tools()))
    sources = ["rtl/array.f", *(ROOT/"rtl/array.f").read_text().split(),
               "verify/array_verify.py","verify/tb_array.sv","verify/util.py","spec/oracle.py",
               "../common/golden/reference.py", "../common/baseline/fa350/data/qkv.u16be.gz",
               "../common/baseline/fa350/data/vectors.csv", "model/evidence/qk_q18.i64be"]
    seal(out, sources)
    print("PASS QK8 pressure + original public scores", actual.size, sha(target))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--frames", type=int, default=1200)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--replay", type=Path)
    args = ap.parse_args()
    if not (1<=args.frames<=1200 and args.jobs>=1):
        ap.error("帧数 1..1200，进程数至少 1")
    run(args.out, args.frames, args.jobs, args.replay)
