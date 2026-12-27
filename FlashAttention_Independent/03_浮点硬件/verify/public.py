"""按原始 Q、K 串行次序逐点比较全部公开 QK 局部路径，包括每个前缀。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
import tempfile

import numpy as np

from util import ROOT, HERE, build, command, dump, seal, sha, table, tools, write_gz
import oracle as ref
import reference


def simulation(exe, part):
    offset, x, work = part
    work.mkdir()
    (work / "qk.u16be").write_bytes(x[:, :2].astype(">u2").tobytes())
    s = command(["vvp", "-N", str(exe), f"+N={len(x)}", f"+OFFSET={offset}"], work)
    assert f"PASS public offset={offset} frames={len(x)} valid_samples={len(x)*8192}\n" in s
    return s


def compare_packed(actual, offset, qk, inexact):
    """无负课程输入，每列采用有符号 int64，前缀和和标志按数学定义重新计算。"""
    q, k = qk[:, 0, :, None, :], qk[:, 1, None, :, :]
    sums = np.cumsum(q * k, axis=3, dtype=np.int64)
    flag = np.logical_or.accumulate(inexact[:, 0, :, None, :] | inexact[:, 1, None, :, :], axis=3)
    tags = ((offset + np.arange(len(actual)))[:, None, None, None] * 37
            + np.arange(256).reshape(1, 16, 16, 1)) & 255
    last = (np.arange(32) == 31).astype(np.int64)
    expected = sums + (tags << 42) + (last << 50) + (flag.astype(np.int64) << 52)
    diff = expected != actual
    if diff.any():
        i, r, c, d = np.argwhere(diff)[0]
        raise AssertionError(f"FAIL packed id={offset+i} row={r} col={c} term={d} "
                             f"expected={expected[i,r,c,d]:016x} actual={actual[i,r,c,d]:016x}")
    return sums[..., -1], flag[..., -1]


def run(out, frames, jobs, replay):
    x, meta = reference.public()
    lut = np.asarray(ref.uq_table(), dtype=np.int64)
    codes = lut[x, 0]
    # 独立逐位字典，所有可达 E4 值乘 512 后都是整数。
    code_values = [ref.onnx_e4m3fn(i) * 512 for i in range(127)]
    assert all(v.denominator == 1 for v in code_values)
    v = np.asarray(code_values, dtype=np.int64)[codes[:, :2]]
    inexact = lut[x[:, :2], 1]
    independently = v[:, 0] @ v[:, 1].swapaxes(1, 2)
    model = ROOT / "model/evidence"
    qkv_bytes, score_bytes = codes.astype(np.uint8).tobytes(), independently.astype(">i8").tobytes()
    assert (model / "qkv.u8").read_bytes() == qkv_bytes, "与数值模型量化不一致"
    assert (model / "qk_q18.i64be").read_bytes() == score_bytes, "与数值模型点积不一致"
    print("PASS model QKV E4M3 and 1200 QK matrices", sha(qkv_bytes), sha(score_bytes), flush=True)
    x = x[:frames]
    inputs = x[:, :2].astype(">u2").tobytes()
    out.mkdir(parents=True, exist_ok=False)
    write_gz(out / "qk.u16be.gz", inputs)
    rows, logs = [], []
    with tempfile.TemporaryDirectory(prefix="fp8-qk-") as tmp:
        work = Path(tmp)
        # 逐分片连续计算，冷启动、收尾另计。归档按帧号串行排列。
        parts = [(f, x[f:f+50], work / str(f)) for f in range(0, len(x), 50)]
        if replay is None:
            exe = build(work, "tb_public")
            with ThreadPoolExecutor(max_workers=jobs) as pool:
                for s in pool.map(lambda p: simulation(exe, p), parts):
                    print(s.splitlines()[0], flush=True)
                    logs.append(s)
        else:
            with gzip.open(replay / "qk.u16be.gz", "rb") as f:
                assert f.read() == inputs
            with gzip.open(replay / "actual.u64le.gz", "rb") as f:
                for _, sample, path in parts:
                    path.mkdir()
                    (path / "actual.u64le").write_bytes(f.read(len(sample) * 65536))
                assert not f.read(1)
            logs.append("RECHECK archived samples without executing RTL\n")
        actual_scores = []
        with gzip.GzipFile(out / "actual.u64le.gz", "wb", compresslevel=6, mtime=0) as archive:
            for start, sample, path in parts:
                b = (path / "actual.u64le").read_bytes()
                assert len(b) == 65536 * len(sample)
                archive.write(b)
                actual = np.frombuffer(b, dtype="<i8").reshape(len(sample), 16, 16, 32)
                ix = slice(start, start + len(sample))
                scores, flags = compare_packed(actual, start, v[ix], inexact[ix])
                assert np.array_equal(scores, independently[ix])
                actual_scores.append((actual[..., -1] & ((1 << 42)-1)).astype(">i8").tobytes())
                for j, (raw, score, flag) in enumerate(zip(actual, scores, flags)):
                    fid = start + j
                    rows.append(dict(id=fid, suite=meta[fid]["suite"], input_qkv=meta[fid]["sha"],
                                     sha256_outputs=sha(raw.tobytes()), prefixes=8192, dots=256,
                                     sticky_inexact=int(flag.sum()), max_q18=int(score.max()),
                                     zero_scores=int((score == 0).sum()), mismatches=0))
    assert b"".join(actual_scores) == score_bytes[:frames*2048]
    (out / "run.log").write_text("".join(logs))
    table(out / "frames.csv", rows)
    counts = dict(frames=len(rows), unique_qkv=len({r["input_qkv"] for r in rows}),
                  unique_qk=len({sha(frame[:2].astype(">u2").tobytes()) for frame in x}),
                  dots=256*frames, prefixes=8192*frames,
                  sticky_inexact=sum(r["sticky_inexact"] for r in rows), mismatches=0)
    summary = dict(counts=counts, jobs=jobs, simulator="archived" if replay else "Icarus",
                   sha256_qk_inputs=sha(inputs), sha256_actual_q18_be=sha(b"".join(actual_scores)),
                   software_full_qkv_u8=sha(qkv_bytes), software_full_q18_be=sha(score_bytes),
                   tools=tools())
    dump(out / "summary.json", summary)
    seal(out, ["verify/" + n for n in ("tb_public.sv", "public.py", "util.py")] +
         ["spec/oracle.py", "../common/golden/reference.py", "../common/baseline/fa350/data/qkv.u16be.gz",
          "../common/baseline/fa350/data/vectors.csv", "model/evidence/qk_q18.i64be", "model/evidence/qkv.u8"])
    print("PASS bit-exact all QK prefixes", counts, out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--frames", type=int, default=1200)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--replay", type=Path, help="只复核归档，跳过编译与仿真")
    args = ap.parse_args()
    if not (1 <= args.frames <= 1200 and args.jobs >= 1):
        ap.error("输入帧数 1..1200，进程数至少 1")
    run(args.out, args.frames, args.jobs, args.replay)
