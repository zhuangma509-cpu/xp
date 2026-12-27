"""独立重组两个 RTL 的分数，对比原始 UQ 目标，随后核对数值实验的统计。"""
import argparse
import csv
import gzip
from pathlib import Path

import numpy as np

from util import HERE, ROOT, table
import reference


def read_array(folder):
    y = np.full((1200, 16, 16), -1, dtype=np.int64)
    for begin in range(0, 1200, 100):
        with gzip.open(folder/f"public_{begin:04d}_actual.mem.gz", "rt") as f:
            rows = list(f)
        assert len(rows) == 3200
        for i, line in enumerate(rows):
            step, payload = line.split()
            v = int(payload, 16)
            block, r = divmod(i, 8)
            frame, tile = divmod(block, 4)
            fid = begin + frame
            assert int(step) == 44 + block*32 + r
            assert v >> 315 == 1 and (v >> 307)&255 == (37*fid+tile)%256
            assert (v >> 304) & 7 == r
            c = tile % 2 * 8
            y[fid, tile//2*8+r, c:c+8] = [(v >> (38*j)) & (2**38-1) for j in range(8)]
    assert np.all(y>=0)
    return y


def measure(name, ids, y, raw):
    ids = np.asarray(ids)
    a, b = y[ids], raw[ids]
    changes = a - b
    out = dict(group=name, frames=len(ids), scores=a.size, different=int(np.count_nonzero(changes)),
               s37_overflow=int((a >= 2**37).sum()),
               overflow_queries=int((a >= 2**37).any(axis=2).sum()),
               overflow_frames=int((a >= 2**37).any(axis=(1,2)).sum()))
    mask1, mask2 = [z == z.max(axis=2, keepdims=True) for z in (a, b)]
    out.update(first_argmax_change=int((a.argmax(axis=2) != b.argmax(axis=2)).sum()),
               peak_set_change=int((mask1 != mask2).any(axis=2).sum()),
               disjoint_peak=int((~(mask1 & mask2).any(axis=2)).sum()))
    # 模拟直接扔掉第 38 位，分数跨 2^37 时峰集合是否进一步受损。
    truncated = a % (2**37)
    mask3 = truncated == truncated.max(axis=2, keepdims=True)
    out["wrap_peak_set_change"] = int((mask1 != mask3).any(axis=2).sum())
    out["wrap_disjoint_peak"] = int((~(mask1 & mask3).any(axis=2)).sum())
    for prefix, scale in (("code_q16", 1), ("score", 65536)):
        e = changes / scale
        abs_e = np.abs(e)
        out[prefix + "_mae"] = float(abs_e.mean())
        out[prefix + "_rmse"] = float(np.sqrt(np.mean(e * e)))
        out[prefix + "_bias"] = float(e.mean())
        out[prefix + "_p99"] = float(np.quantile(abs_e, .99, method="higher"))
        out[prefix + "_max"] = float(abs_e.max())
    pos = np.unravel_index(np.abs(changes).argmax(), changes.shape)
    out.update(id=int(ids[pos[0]]), row=int(pos[1]), col=int(pos[2]),
               actual_q16=int(a[pos]), original_q16=int(b[pos]))
    return out


def run(root, out):
    x, meta = reference.public()
    raw = x[:, 0] @ x[:, 1].swapaxes(1, 2)
    assert np.max(raw) < 2**37
    y = read_array(root/"array")
    assert y.max() == 2**37
    # 对照第 864 帧第 1 行，直接截位会将唯一最大值变为全零并列。
    assert y[864, 1].tolist() == [2**37] + [0]*15
    assert not np.any(y[864, 1] % 2**37)
    buf = gzip.decompress((root/"public/actual.u64le.gz").read_bytes())
    one = np.frombuffer(buf, dtype="<i8").reshape(1200,16,16,32)[..., -1]
    assert np.all((one >> 50) & 1)
    assert np.array_equal(y*4, one & (2**42-1))
    groups = {"teacher":[0], "all":list(range(1200)),
              "unique_qkv":sorted(np.unique([r["sha"] for r in meta], return_index=True)[1]),
              "unique_qk":sorted(np.unique(x[:, :2].reshape(1200,-1), axis=0, return_index=True)[1])}
    for i, row in enumerate(meta):
        groups.setdefault("suite_" + row["suite"], []).append(i)
    rows = [measure(k, ids, y, raw) for k, ids in groups.items()]
    with (ROOT/"model/evidence/diagnostics.csv").open() as f:
        models = {row["case"]:row for row in csv.DictReader(f)}
    for k in ("score_mae", "score_max", "first_argmax_change", "peak_set_change", "disjoint_peak",
              "s37_overflow"):
        assert float(models["e4_qk_base2"][k]) == rows[1][k], k
    table(out, rows)
    print("PASS scores and peak sets, independent comparison with model",out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=HERE)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        p.error("输出已存在")
    run(a.root, a.out)
