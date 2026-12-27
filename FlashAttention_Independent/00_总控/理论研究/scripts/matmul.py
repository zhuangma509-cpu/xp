"""思考题 4。一层 Strassen 整数比对、操作与位宽计数、受限排程下界。

从项目根运行 fpga/.venv/bin/python -B FlashAttention_Independent/00_总控/理论研究/scripts/matmul.py
默认只读校验 data/matmul_*.csv，传入 --write 才重新生成。输入仅含冻结公开集与已存轨迹。
"""
import argparse
import csv
import importlib.util
import io
from collections import Counter, defaultdict
from itertools import permutations, combinations
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
PROJ = HERE.parents[1]
TRACE = PROJ / "01_体系结构/trace"
H, MAX = 32768, 65535


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, PROJ / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rows(path):
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check_or_write(name, records, write):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=records[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    path = HERE / "data" / f"matmul_{name}.csv"
    raw = buf.getvalue().encode()
    if write:
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
    elif path.read_bytes() != raw:
        raise ValueError(f"归档与复算结果不一致 {path}")
    print(path.name, "rows", len(records))


# 四块按行编号 1..4，负号表示减。算术验证和供数枚举共用同一组系数。
FACTORS = [((1, 4), (1, 4)), ((3, 4), (1,)), ((1,), (2, -4)), ((4,), (3, -1)),
           ((1, 2), (4,)), ((3, -1), (1, 2)), ((2, -4), (3, 4))]
RESULT = [(1, 4, -5, 7), (3, 5), (2, 4), (1, -2, 3, 6)]


def blocks(x):
    return [b for half in np.split(x, 2, axis=-2) for b in np.split(half, 2, axis=-1)]


def linear(xs, ids):
    return sum(xs[i - 1] if i > 0 else -xs[-i - 1] for i in ids)


def strassen(a, b):
    assert a.dtype == b.dtype == np.int64
    aa, bb = blocks(a), blocks(b)
    products = [linear(aa, x) @ linear(bb, y) for x, y in FACTORS]
    c = [linear(products, ids) for ids in RESULT]
    return np.block([[c[0], c[1]], [c[2], c[3]]])


def operations(stage, M, K, N, count, fast):
    factor = 2 if fast else 1
    m, k, n = M // factor, K // factor, N // factor
    assert m % 8 == n % 8 == 0
    copies = len(FACTORS) if fast else 1
    pre = sum((len(x)-1)*m*k + (len(y)-1)*k*n for x, y in FACTORS) if fast else 0
    post = sum(len(z)-1 for z in RESULT)*m*n if fast else 0
    mul = count*copies*m*n*k
    dot = count*copies*m*n*(k-1)
    jobs = count*copies*(m//8)*(n//8)
    # 不剪掉输入符号位。只算全部预加与七个原始结果同时保留的单次调用空间。
    a, b = (MAX if stage == "QK" else H)*factor, MAX*factor
    signed = int(fast)
    abits, bbits = a.bit_length()+signed, b.bit_length()+signed
    ubits = (k*a*b).bit_length() + signed
    scratch = (pre*max(abits, bbits) + copies*m*n*ubits) if fast else 0
    return dict(stage=stage, algorithm="S1" if fast else "plain", calls=count, M=M, K=K, N=N,
                mul=mul, dot_add=dot, pre=count*pre, post=count*post, add=dot+count*(pre+post),
                jobs=jobs, length=k, active=jobs*k, return_rows=8*jobs, in_a=abits, in_b=bbits,
                leaf_sum=ubits, post_safe=(4*k*a*b).bit_length()+1 if fast else "",
                scratch_B_per_call=scratch//8, input_bits_per_tick=8*(abits+bbits))


def numerical():
    ref = load("matmul_public", "common/golden/reference.py")
    num = load("matmul_num", "02_数值计算/numeric/model.py")
    x, meta = ref.public()   # 逐帧核对公开输入散列
    oracle = ref.integer(x)
    for frame, desc in zip(oracle, meta, strict=True):
        assert ref.sha(frame.astype(">u2").tobytes()) == desc["base2"]
    q, k, v = np.moveaxis(x, 1, 0)
    kt = k.swapaxes(-1, -2)
    s = strassen(q, kt)
    assert np.array_equal(s, q @ kt)
    d, gap = num.diffs(s)
    p, a = num.exponent(d, "base2"), num.exponent(gap, "base2")
    p0, p1 = p[:, :, :8], p[:, :, 8:]
    v0, v1 = v[:, :8], v[:, 8:]
    u0, u1 = strassen(p0, v0), strassen(p1, v1)
    assert np.array_equal(u0, p0 @ v0) and np.array_equal(u1, p1 @ v1)
    den = 2*p1.sum(-1, keepdims=True) + num.rne(2*p0.sum(-1, keepdims=True)*a, H)

    def output(u):
        return np.minimum(MAX, num.rne(2*u, den))

    y = output(u1 + num.rne(u0*a, H))
    assert np.array_equal(y, oracle)
    # 反例只移分子舍入点，D 刻意固定。全长 GEMM 仍精确实现更改后的公式。
    altered = np.concatenate([num.rne(p0*a, H), p1], axis=-1)
    full = strassen(altered, v)
    assert np.array_equal(full, altered @ v)
    results = []
    for name, out in (("block_S1", y), ("round_P_before_V", output(full))):
        err = np.abs(out - oracle)
        i, r, c = (int(v) for v in np.unravel_index(err.argmax(), err.shape))
        results.append(dict(method=name, frames=len(x), words=err.size,
                            changed_frames=int(err.any(axis=(1, 2)).sum()), changed_words=int((err != 0).sum()),
                            max_abs=int(err.max()), frame=i, row=r, col=c, base2=oracle[i, r, c],
                            got=out[i, r, c], A=a[i, r, 0], D=den[i, r, 0], U0=u0[i, r, c],
                            U1=u1[i, r, c], combined=u1[i, r, c]+num.rne(u0[i, r, c]*a[i, r, 0], H),
                            altered_U=full[i, r, c], P0=" ".join(map(str, p0[i, r])),
                            V0=" ".join(map(str, v0[i, :, c]))))
    assert results[1]["changed_words"] > 0
    return results, x[0], oracle[0]


def history():
    archive = PROJ.parent / "work/nz/fa_verify/audit/expanded_counts/timeline.csv"
    clocks = rows(archive)
    out = []
    for design, n in (("v4", 1059), ("sync_stream_order", 350)):
        events = defaultdict(set)
        for rec in clocks:
            if rec["mode"] == "base2" and int(rec["cycles"]) == n:
                for token in rec["events"].split(","):
                    events[token].add(int(rec["t"]))
        issue = events["QK"] | events["PV"]
        gap = set(range(min(issue), max(issue)+1)) - issue
        drains, returns = gap & events["D"], gap & (events["QK_return"] | events["PV_return"])
        assert not (drains & returns)
        bus = set.union(*(events[key] for key in "qkvo"))
        vals = dict(prefix=min(issue)-1, issue=len(issue), gap=len(gap), drains_in_gap=len(drains),
                    return_in_gap=len(returns), other_gap=len(gap-drains-returns), tail=n-max(issue),
                    mac=64*len(issue), bytes=16*len(bus), both=len(issue & bus))
        check = next(r for r in rows(TRACE/"analysis/partition.csv")
                     if r["variant"] == design and r["mode"] == "base2")
        assert all(val == int(check[label]) for label, val in vals.items())
        out.append(dict(design=design, cycles=n, **vals, util_pct=f"{100*len(issue)/n:.4f}",
                        **{key:len(events[key]) for key in "qkvo"}))
    return out


def schedule(sample, target):
    data = rows(TRACE/"evidence/beats.csv")
    assert len(data) == 350 and int(data[-1]["done_after"])
    available = np.zeros(1536, np.int64)
    image = np.r_[sample.ravel(), target.ravel()]
    writes, finishes, pops = [], [], []
    for rec in data:
        t = int(rec["cycle"])
        if int(rec["finish"]):
            finishes.append(t)
        if int(rec["pop"]):
            pops.append(t)
        if int(rec["en"]):
            assert int(rec["en"]) == 255
            for lane in range(8):
                addr = int(rec[f"a{lane}"])
                assert image[addr] == ((int(rec["bus"], 16) >> (16*lane)) & MAX)
                if int(rec["write"]):
                    writes.append(addr)
                else:
                    assert not available[addr]
                    available[addr] = t + 2  # 外口读到能从内部阵列源库发射
    assert writes == list(range(1536, 2048)) and available.min()
    assert pops == [t+d for t in finishes for d in range(10, 18)]
    q, k, _ = available.reshape(3, 16, 32)
    # 固定为每个子任务按内维自然顺序连续发射，允许多源同拍读取且预加零延时。
    def release(aa, bb, left, right):
        a = np.maximum.reduce([aa[abs(i)-1].max(axis=0) for i in left])
        b = np.maximum.reduce([bb[abs(i)-1].max(axis=1) for i in right])
        return int(max(np.maximum(a, b) - np.arange(len(a))))

    classic = [release(np.split(q, 2, 0), np.split(k.T, 2, 1), (i,), (j,))
               for i in (1, 2) for j in (1, 2)]
    now = 1
    for ready, tick in zip(classic, finishes[:4], strict=True):
        now = max(now, ready) + 32
        assert now-1 == tick
    starts = [release(blocks(q), blocks(k.T), x, y) for x, y in FACTORS]
    histogram = Counter()
    examples = {}
    for order in permutations(range(7)):
        now = 1
        for i in order:
            now = max(now, starts[i]) + 16
        histogram[now-1] += 1
        examples.setdefault(now-1, "".join(str(i+1) for i in order))
    bind = next(r for r in rows(TRACE/"analysis/order.csv") if r["critical"] == "1")
    fpv = finishes[4] - 7
    offset = int(bind["ready"]) - fpv + 63 - int(bind["z"])
    assert fpv + offset == len(data)
    assert int(bind["z"]) == 35 and int(bind["ready"]) == fpv + 127 + 10 + 1 + 1 + 19
    assert starts == segment_bounds((0, 1, 4, 5, 6, 7, 2, 3))
    # 保留 QK 全前置和每拍最多交付一行。末两次发射结束至少相隔八拍。
    return [dict(product_release=" ".join(map(str, starts)), permutations=histogram[end],
                 example=examples[end], qk_finish=end, pv_plain_done_ge=end+1+offset,
                 pv_block_S1_finish_ge=end+8*28, pv_block_S1_last_pop_ge=end+8*28+17)
            for end in sorted(histogram)]


def segment_bounds(order):
    # 0..3 是 Q，4..7 是 K（尚未转置），每片是 8 行 × 16 个连续特征。
    ready = {block:4+16*i for i, block in enumerate(order)}
    qt = [ready[i] for i in range(4)]
    kt = [ready[i] for i in (4, 6, 5, 7)]
    return [max(*(qt[abs(i)-1] for i in x), *(kt[abs(i)-1] for i in y)) for x, y in FACTORS]


def softmax_bounds():
    """保留八路整块发起规则。先证明下界，再以顺序举例检查放松不等式的紧性。"""
    probe = rows(TRACE/"evidence/beats.csv")
    ticks = lambda signal: [int(x["cycle"]) for x in probe if int(x[signal])]
    assert ticks("smgo") == [88,120,152,184]
    assert ticks("sv")[7::8] == [102,134,166,198]
    assert ticks("pop")[7::8][:4] == [84,116,148,180]
    left, right = ({abs(i) for i in row} for row in RESULT[:2])
    need = {i:{abs(k)-1 for k in x} | {(4,6,5,7)[abs(k)-1] for k in y}
            for i,(x,y) in enumerate(FACTORS,1)}
    sizes = Counter(len(set.union(*(need[i] for i in triplet)))
                    for triplet in combinations(sorted(left | right),3))
    assert sizes == {6:7,7:3} and len(left | right)==5
    def relaxed(reads, jobs):
        release = segment_bounds(tuple(map(int,reads)))
        end, last = 0, {}
        for i in jobs:
            end = max(end+1,release[i-1])+15
            last[i] = end
        f00 = max(last[i] for i in left)
        f01 = max(last[i] for i in right)
        return max(end+1, f00+51, f01+36)+186, f00, f01, end
    fixed = "01456723"
    assert {i for i in left if 3 in need[i]} == {1,4,7}
    assert min(relaxed(fixed,j)[0] for j in permutations(range(1,8))) == 400
    assert relaxed(fixed,[3,5,1,4,7,2,6]) == (400,163,115,195)
    assert relaxed("01734562",[5,1,4,7,3,2,6]) == (353,115,131,163)
    print("conditional lower bounds with eight-lane block Softmax: original >=400, reordered >=353")


def reorder():
    # 单阵列、作业时长相同、只求最后完成时间，按最早可发排序即最优。
    histogram = Counter()
    examples = {}
    for order in permutations(range(8)):
        release = segment_bounds(order)
        jobs = sorted(range(7), key=release.__getitem__)
        now, starts = 1, []
        for i in jobs:
            starts.append(max(now, release[i]))
            now = starts[-1] + 16
        end = now - 1
        histogram[end] += 1
        examples.setdefault(end, ("".join(map(str, order)), "".join(str(i+1) for i in jobs),
                                  " ".join(map(str, starts))))
    return [dict(qk_finish=end, orders=histogram[end], input_order=examples[end][0],
                 job_order=examples[end][1], job_starts=examples[end][2]) for end in sorted(histogram)]


def main():
    if not __debug__:
        raise RuntimeError("请开启 Python 断言")
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    counts = [operations(*p, fast) for p in [("QK",16,32,16,1), ("PV_block",16,8,32,2),
                                               ("PV_full",16,16,32,1)] for fast in (False, True)]
    test, sample, target = numerical()
    plans, sweep = schedule(sample, target), reorder()
    softmax_bounds()
    assert sum(r["permutations"] for r in plans) == 5040
    assert sum(r["orders"] for r in sweep) == 40320
    for name, records in [("ops", counts), ("outputs", test), ("history", history()),
                          ("order", plans), ("reorder", sweep)]:
        check_or_write(name, records, args.write)
    print("PASS   QK/PV: integer identities   BASE2: 614400 words   QK orders: 5040   read orders: 40320")


if __name__ == "__main__":
    main()
