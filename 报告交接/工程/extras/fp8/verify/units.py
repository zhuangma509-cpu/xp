"""独立黑盒 RTL 验证。四态逐拍自检 + Python 从原始输出重读与合并。"""
import argparse
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
import random

from util import build, command, dump, seal, table, tools, write_gz
from oracle import E4, onnx_e4m3fn, product, uq_table

SEED = 2026122603
LATENCY = {"quant": 2, "mul": 2, "dot": 3, "qk": 5}
VALUE_MASK = 2**42 - 1
VALID = 1 << 53


class Stream:
    """一个输入沿生成一个预期采样点。只按公开时序契约队列推进。"""
    def __init__(self, mode, seed):
        self.mode = mode
        self.vector = mode in ("dot", "qk")
        self.L = LATENCY[mode]
        self.r = random.Random(seed)
        self.lut = uq_table()
        self.rows, self.hits, self.vectors = [], {}, []
        self.stats = Counter()
        self.q = [None] * self.L
        self.open = False
        self.dot = self.nan = self.inexact = 0
        self.faults = []
        self.step(reset=True)

    def model(self, a, b, first, last, tag):
        if self.mode == "quant":
            value, ix = self.lut[a]
            return VALID | (ix << 52) | value
        if self.mode == "mul":
            value, nan = product(a, b)
            return VALID | (nan << 51) | (value & VALUE_MASK)
        if first:
            self.dot = self.nan = self.inexact = self.depth = 0
            self.open = True
        assert self.open
        self.depth += 1
        assert 1 <= self.depth <= 32
        if self.mode == "qk":
            a, ia = self.lut[a]
            b, ib = self.lut[b]
            self.inexact |= ia | ib
        value, nan = product(a, b)
        self.dot += value
        self.nan |= nan
        if last:
            self.open = False
        assert abs(self.dot) < 2**41
        payload = 0 if self.nan else self.dot & VALUE_MASK
        return (VALID | (self.inexact << 52) | (self.nan << 51) |
                (last << 50) | (tag << 42) | payload)

    def step(self, a=0, b=0, tag=0, first=0, last=0, valid=0, ce=1, reset=False, name=""):
        i = len(self.rows)
        s = self.stats
        bits = ((int(not reset) << 44) | (ce << 43) | (valid << 42) | (first << 41) |
                (last << 40) | (tag << 32) | (a << 16) | b)
        if reset:
            s["reset"] += 1
            s["flushed_pending"] += sum(x is not None for x in self.q[1:])
            s["reset_on_visible"] += int(self.q[0] is not None)
            s["reset_when_disabled"] += int(not ce)
            self.q = [None] * self.L
            self.open = False
        elif ce:
            self.q.pop(0)
            if valid:
                s["accepted"] += 1
                if first:
                    self.start = i
                start = self.start if self.vector else i
                self.q.append((self.model(a, b, first, last, tag), name, i, start, bool(last)))
            else:
                self.q.append(None)
                s["bubbles"] += 1
        else:
            s["stall_cycles"] += 1
        hit = self.q[0]
        word = hit[0] if hit else 0
        self.rows.append((bits, word))
        if hit:
            if not ce:
                s["held"] += 1
                s["held_last"] += int(hit[4])
            else:
                _, label, src, start, final = hit
                self.hits[i] = (src, label)
                s["fresh"] += 1
                s["nan"] += (word >> 51) & 1
                s["inexact"] += (word >> 52) & 1
                s["max_wall_term"] = max(s["max_wall_term"], i - src + 1)
                if final:
                    s["vectors"] += 1
                    s["max_wall_vector"] = max(s["max_wall_vector"], i - start + 1)
                    self.vectors.append(dict(name=label, begin=start, last_in=src, last_out=i,
                                             clocks=i-start+1, final=f"{word:014x}"))
        else:
            s["invalid"] += 1

    def poison(self, ce, reset=False):
        # 泡和停顿时变换无效载荷，包含 NaN、负号、first/last、变化标签。
        self.step(self.r.choice((0x7f, 0xffff, 1)), self.r.randrange(65536),
                  self.r.randrange(256), 1, 1, int(not ce or reset), ce, reset)

    def gap(self):
        for _ in range(self.r.choices([0, 1, 2, 4, 11], [59, 24, 11, 5, 1])[0]):
            self.poison(self.r.randrange(2))

    def drain(self):
        for _ in range(self.L):
            self.poison(1)

    def vector_in(self, name, pairs, gaps=False, changing=False):
        assert 1 <= len(pairs) <= 32
        tag = self.r.randrange(256)
        for j, (a, b) in enumerate(pairs):
            if gaps:
                self.gap()
            self.step(a, b, (tag + (j if changing else 0)) % 256, j == 0, j+1 == len(pairs),
                      valid=1, name=name)

    def scalar_sweep(self):
        reach = {b for b, _ in self.lut}
        cov = Counter()
        # Reset-free run. Deliberate faulty stimuli are replayed separately after PASS.
        for word in range(65536):
            a, b = (word, 0) if self.mode == "quant" else divmod(word, 256)
            if self.mode == "quant":
                code, ix = self.lut[word]
                cov["inexact" if ix else "exact"] += 1
                cov["out_" + E4.category(code)] += 1
                if ix:
                    rounded = E4.grid[code]
                    neighbor = code + (1 if rounded < F(word, 256) else -1)
                    if E4.grid[neighbor]+rounded == F(word, 128):
                        cov["tie_to_lower" if rounded < F(word, 256) else "tie_to_upper"] += 1
                if word == 17:
                    self.faults.append(("inexact_only_0011_to_0010", len(self.rows), 1 << 16))
                if word == 35:
                    self.faults.append(("drop_sticky_0023_to_0022", len(self.rows), 1 << 16))
            else:
                value, nan = product(a, b)
                if nan:
                    cov["contains_nan"] += 1
                elif a in reach and b in reach:
                    cov["course_reachable"] += 1
                elif a >= 128 or b >= 128:
                    cov["finite_sign_bit_set"] += 1
                else:
                    cov["finite_other_nonnegative"] += 1
                cov["zero_no_nan"] += int(not nan and value == 0)
                cov["negative_product"] += int(value < 0)
                cov["negative_zero_operand"] += int(a == 128 or b == 128)
                if word == 0x3838:
                    self.faults.append(("wrong_exponent_38_to_40", len(self.rows), 0x78 << 16))
            self.step(a, b, valid=1)
        self.drain()
        assert self.stats["fresh"] == 65536 and self.stats["max_wall_term"] == self.L
        cov["reachable_codes"] = len(reach)
        self.sweep = dict(cov)
        # Same scalar protocols under random stalls, bubbles and reset collisions.
        for j in range(1024):
            self.gap()
            self.step(self.r.randrange(65536 if self.mode == "quant" else 256),
                      self.r.randrange(256), valid=1)
            if j % 128 == 0:
                self.poison((j // 128) % 2, reset=True)

    def directed(self):
        if self.mode == "dot":
            extreme = (0x7e, 0x7e)
            cases = {
                "max32": [extreme]*32,
                "min32": [(0xfe, 0x7e)]*32,
                "signed_zero": [(0x80, 0xfe), (0, 0xfe)]*16,
                "all_min_sub": [(1, 1)]*32,
                "large_plus_tiny_cancel": [extreme, (1, 1), (0xfe, 0x7e)] + [(0, 0)]*29,
                "alternating": [extreme, (0x7e, 0xfe)]*16,
                "nan_first": [(0xff, 0)] + [extreme]*31,
                "nan_last": [extreme]*31 + [(0, 0x7f)],
                "nan_middle": [extreme]*7 + [(0xff, 0x7f)] + [(1, 1)]*24,
                "clear_nan": [(0x38, 0x38)],
                "step_tag": [(0x38, 0x38)]*16,
            }
        else:
            extreme = (65535, 65535)
            cases = {
                "full32": [extreme]*32, "zero32": [(0, 0)]*32, "tiny32": [(1, 1)]*32,
                "mixed_outlier": [(1, 1)]*31 + [(65535, 1)],
                "inexact_first": [(17, 256)] + [(1, 1)]*31,
                "inexact_last": [(1, 1)]*31 + [(256, 17)],
                "clear_inexact": [(256, 256)],
                "step_tag": [(256, 256)]*16,
                "peak_old": [(256, 272), (256, 240)] + [(256, 0)]*30,
                "peak_new": [(256, 273), (256, 238)] + [(256, 0)]*30,
            }
        for name, pairs in cases.items():
            if name == "step_tag":
                self.faults.append(("tag_bit_inverted", len(self.rows), 1 << 32))
            if name == "all_min_sub":
                self.faults.append(("missing_ce_beat", len(self.rows), 1 << 43))
            if name == "inexact_first":
                self.faults.append(("inexact_sticky", len(self.rows), 1 << 16))
            self.vector_in(name, pairs, changing=name == "step_tag")
        # Both 8-beat PV blocks, plus same-scale 16-term run. Only the final alignment
        # and merge are external; no softmax is implemented in the PE.
        if self.mode == "dot":
            self.pv = {
                "same_peak": (F(1), [(0x38, 0x40)]*8, [(0x30, 0x44)]*8),
                "new_peak": (F(1, 2), [(0x38, 0x78)]*8, [(0x38, 1)]*8),
                "drop_old": (F(0), [(0x38, 0x78)]*8, [(0x38, 2)]*8),
                "outlier": (F(1, 2), [(1, 1)]*7 + [(0x38, 0x78)], [(1, 1)]*8),
            }
            for name, (_, left, right) in self.pv.items():
                self.vector_in(name+"_0", left)
                self.vector_in(name+"_1", right)
                self.vector_in(name+"_16", left+right)
        self.drain()
        # Hold a completed item, deliberately toggle control while stopped, then clear it.
        self.vector_in("hold_last", [extreme])
        for _ in range(self.L-1):
            self.poison(1)
        for _ in range(13):
            self.poison(0)
        self.poison(0, reset=True)
        # Cut vectors at every term, including the very last input before output appears.
        for cut in range(1, 33):
            for k in range(cut):
                a, b = (0xff, 0x38) if self.mode == "dot" else extreme
                self.step(a, b, 0xff, k == 0, k == 31, valid=1, name="interrupted")
            self.poison(cut % 2, reset=True)
            self.vector_in(f"restart_{cut}", [(1, 1)])
            self.drain()
        width = 256 if self.mode == "dot" else 65536
        for j in range(1024):
            count = [1, 8, 16, 32, self.r.randrange(1, 33)][j % 5]
            pairs = [(self.r.randrange(width), self.r.randrange(width)) for _ in range(count)]
            self.vector_in(f"rnd_{j}", pairs, gaps=(j%3 != 0), changing=(j%7 == 0))
            self.stats[f"random_{count}"] += 1

    def generate(self):
        if self.vector:
            self.directed()
        else:
            self.scalar_sweep()
        self.drain()
        assert self.stats["fresh"] + self.stats["flushed_pending"] == self.stats["accepted"]
        assert self.stats["invalid"] + self.stats["fresh"] + self.stats["held"] == len(self.rows)
        assert self.stats["held"] and self.stats["bubbles"] and self.stats["flushed_pending"]
        return "".join(f"{d:012x} {o:014x}\n" for d, o in self.rows).encode("ascii")


def check_raw(st, raw, out):
    """从 DUT 归档重新检查采样沿，另从两段真实 RTL 结果做 PV 合并检验。"""
    actual = {}
    for line in raw.splitlines():
        i, code = line.split()
        i = int(i)
        assert i not in actual and int(code, 16) == st.rows[i][1]
        actual[i] = int(code, 16)
    assert list(actual) == [i for i, (_, v) in enumerate(st.rows) if v]
    if not st.vector:
        assert [st.hits[i][0] for i in range(2, 65538)] == list(range(1, 65537))
        return
    last = {}
    for row in st.vectors:
        word = actual[row["last_out"]]
        assert row["final"] == f"{word:014x}"
        value = word & VALUE_MASK
        value -= 2**42 if value >= 2**41 else 0
        row.update(value_q18=value, nan=(word >> 51) & 1, inexact=word >> 52 & 1)
        last[row["name"]] = value
    table(out / f"{st.mode}_vectors.csv", st.vectors)
    if st.mode == "qk":
        assert 272 + 240 > 273 + 238 and last["peak_old"] < last["peak_new"]
        return
    assert last["large_plus_tiny_cancel"] == 1
    pv = []
    for name, (alpha, left, right) in st.pv.items():
        p0, p1 = last[name+"_0"], last[name+"_1"]
        assert p0+p1 == last[name+"_16"]
        real = sum((alpha if j < 8 else 1)*onnx_e4m3fn(a)*onnx_e4m3fn(b)
                   for j, (a, b) in enumerate(left+right))
        merged = F(p0*alpha + p1, 2**18)
        assert merged == real
        pv.append(dict(test=name, alpha=str(alpha), hw0_q18=p0, hw1_q18=p1,
                       hw16_q18=p0+p1, merged=str(merged), independent=str(real)))
    table(out / "pv_merge.csv", pv)


def run_one(out, work, mode, seed):
    work.mkdir()
    st = Stream(mode, seed)
    normal = st.generate()
    fn = work / "cycles.mem"
    fn.write_bytes(normal)
    write_gz(out / (mode + "_cycles.mem.gz"), normal)
    exe = build(work, "tb_units", ["-D" + mode.upper()])
    args = ["vvp", "-N", str(exe), f"+N={len(st.rows)}"]
    result = command(args, work)
    s = st.stats
    marker = f"PASS cycles={len(st.rows)} fresh={s['fresh']} held={s['held']} invalid={s['invalid']}"
    if marker not in result:
        raise AssertionError(result[:1000])
    print(mode, marker, flush=True)
    raw = (work / "actual.mem").read_bytes()
    write_gz(out / (mode+"_actual.mem.gz"), raw)
    check_raw(st, raw, out)
    logs = [f"mode={mode} seed={seed} L={st.L}\n" + result]
    for fault, at, mask in st.faults:
        # Do not edit DUT. Inject the wrong source value and leave the oracle untouched.
        d, expected = st.rows[at]
        if fault == "missing_ce_beat":
            # 错停一次使已在途输出也延后一拍，前一事务的 last 就可先行暴露。
            dest = next(i for i in range(at, len(st.rows)) if st.rows[i][1] != st.rows[i-1][1])
        else:
            dest = next(i for i, (src, _) in st.hits.items() if src == at)
        lines = normal.splitlines(keepends=True)
        lines[at] = f"{d^mask:012x} {expected:014x}\n".encode("ascii")
        negative = work / fault
        negative.mkdir()
        (negative / "cycles.mem").write_bytes(b"".join(lines))
        failure = command(args, negative, expected_failure=True)
        if f"FAIL mismatch cycle={dest} " not in failure:
            raise AssertionError(failure[:1000])
        logs.append(f"EXPECTED_FAILURE {fault} input_cycle={at} correct={d:012x} "
                    f"injected={d^mask:012x} detect_cycle={dest}\n" + failure)
        print(mode, "rejected", fault, f"at {dest}", flush=True)
    (out / (mode + ".log")).write_text("".join(logs))
    return dict(seed=seed, latency=st.L, cycles=len(st.rows), counts=dict(st.stats),
                exhaustive=getattr(st, "sweep", None), mismatches=0, rejected=len(st.faults))


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    temp = out / "work"
    temp.mkdir()
    results = {m: run_one(out, temp / m, m, SEED+j) for j, m in enumerate(LATENCY)}
    dump(out / "summary.json", dict(results=results, tools=tools()))
    seal(out, ["verify/"+n for n in ("tb_units.sv", "units.py", "util.py")] + ["spec/oracle.py"])
    print("PASS 4 DUTs + negative controls", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path)
    run(ap.parse_args().out)
