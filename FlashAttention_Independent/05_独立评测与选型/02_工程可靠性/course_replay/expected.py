"""从一帧教师格式 UQ8.8 原码生成指定候选的 expected.mem。仅需 Python 标准库。"""
import argparse
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
import struct


CORE = {
    "B8": "base2", "exact304": "base2", "tiny": "curve10_u10",
    "fast304": "wide_eq", "guard307": "wide_eq", "guard309": "wide_eq",
    "guard6": "wide_eq", "rapid": "wide_eq", "slim": "wide_eq",
}
DROP = {"base2": 0, "curve10_u10": 10, "wide_eq": 11}
MATRIX = re.compile(rb"(?:[0-9a-fA-F]{4}\r?\n){511}[0-9a-fA-F]{4}(?:\r?\n)?")


def read_frame(folder):
    """顺序为 Q、K、V，各自按 token 行主序，每字两个大端字节。"""
    frame = bytearray()
    for key in "qkv":
        path = folder / (key + ".mem")
        with path.open("rb") as f:
            text = f.read(512 * 6 + 1)
        if not MATRIX.fullmatch(text):
            raise ValueError(f"{path} 应恰有 512 行，每行 4 位十六进制原码")
        frame.extend(bytes.fromhex(text.decode("ascii")))
    return bytes(frame)


def rne(num, den):
    """非负整数比值就近舍入，半格取偶。"""
    q, r = divmod(num, den)
    return q + (2 * r > den or (2 * r == den and q % 2 == 1))


@lru_cache(maxsize=3)
def exp_function(mode):
    """从解析式只构造一次整数系数。d 为非负 Q16 分差，d >= 16·65536 时置零。"""
    with localcontext() as ctx:
        ctx.prec = 112
        ctx.rounding = ROUND_HALF_EVEN
        if mode == "base2":
            ln2 = Decimal(2).ln()
            log2e = round(65536 / ln2)
            tab = [round(32768 * (-j * ln2 / 256).exp()) for j in range(256)]

            def base2(d):
                if d >= 1 << 20:
                    return 0
                shift, index = divmod(rne(d * log2e, 1 << 24), 256)
                return rne(tab[index], 1 << shift)
            return base2

        gain, extra, steps, groups = {
            "curve10_u10": (32768, 0, 1024, 64),
            "wide_eq": (65535, 4, 4096, 128),
        }[mode]
        ends = [round((gain << extra) * (-Decimal(i) / 16).exp()) for i in range(257)]
        skip, span = 4096 // steps, 4096 // groups
        correction = [0] * groups
        norm = 1 - (-Decimal(1) / 16).exp()
        for i in range(1, groups - 1):
            mid = Decimal((2 * i + 1) * span - 1) / 2
            target = steps * (1 - (-mid / 65536).exp()) / norm
            correction[i] = round(target - (mid - Decimal(skip - 1) / 2) / skip)

    def interpolate(d):
        if d >= 1 << 20:
            return 0
        j, r = divmod(d, 4096)
        pos = r // skip + correction[r // span]
        return rne(steps * ends[j] - pos * (ends[j] - ends[j + 1]), steps << extra)
    return interpolate


def compute(frame, mode):
    """输入 3×16×32 个无符号大端字，返回 16×32 个 UQ8.8 原码。"""
    if len(frame) != 3072:
        raise ValueError("一帧 Q/K/V 应有 3072 字节")
    rows = list(struct.iter_unpack(">32H", frame))
    q, k, v = rows[:16], rows[16:32], rows[32:]
    columns = list(zip(*v))
    wide = mode == "wide_eq"
    exp = exp_function(mode)
    unit = 1 << DROP[mode]
    hist, scale = (65536, 1) if wide else (32768, 2)
    out = []
    for query in q:
        scores = [sum(a * b for a, b in zip(query, key)) for key in k]
        local, peak = max(scores[:8]), max(scores)
        if wide and min(scores) == peak:  # 全部 16 个分数相等才走精确均值
            out.extend(rne(sum(col), 16) for col in columns)
            continue
        p0 = [exp(local - s) for s in scores[:8]]
        p1 = [exp(peak - s) for s in scores[8:]]
        a = exp(peak - local)
        if wide:
            a = rne(a * hist, 65535)
        d = scale * sum(p1) + rne(scale * sum(p0) * a, hist)
        if not (65535 if wide else 65536) <= d <= (1048560 if wide else 1048576):
            raise ArithmeticError("归一化分母超界")
        for col in columns:
            u0 = sum(p * w for p, w in zip(p0, col[:8]))
            u1 = sum(p * w for p, w in zip(p1, col[8:]))
            b0, b1 = rne(u0, unit), rne(u1, unit)
            n = scale * unit * (b1 + rne(b0 * a, hist))
            if not 0 <= n < (1 << 36):
                raise ArithmeticError("合并分子超界")
            out.append(min(65535, rne(n, d)))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("core", choices=CORE, help="锁定候选名称，EXP_MODE 必须为 1")
    p.add_argument("input", type=Path, help="含 q.mem、k.mem、v.mem 的目录")
    p.add_argument("output", type=Path, help="要新建的 expected.mem 路径，拒绝覆盖")
    args = p.parse_args()
    mode = CORE[args.core]
    try:
        frame = read_frame(args.input)
        codes = compute(frame, mode)
        raw = struct.pack(">512H", *codes)
        text = "".join(f"{x:04x}\n" for x in codes).encode("ascii")
        with args.output.open("xb") as f:
            f.write(text)
    except (OSError, ValueError, ArithmeticError) as exc:
        p.error(str(exc))
    binding = "explicit-required" if args.core in ("B8", "tiny") else "default"
    print(f"core={args.core} EXP_MODE=1({binding}) algorithm={mode} drop={DROP[mode]} "
          f"qkv_u16be={sha256(frame).hexdigest()} output_u16be={sha256(raw).hexdigest()} "
          f"words=512 file={args.output}")


if __name__ == "__main__":
    main()
