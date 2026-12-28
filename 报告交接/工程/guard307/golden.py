"""Wide 等峰版整数期望与可选数学目标。标准库，无 RTL 读回或表文件。"""
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
from functools import lru_cache
from pathlib import Path
import re
import struct

# Wide-only specialization of course_replay/expected.py, with strict input grammar.
MATRIX = re.compile(rb"(?:[0-9a-fA-F]{4}\r?\n){511}[0-9a-fA-F]{4}(?:\r?\n)?")


def read_frame(folder):
    originals = {}
    for key in "qkv":
        path = Path(folder) / (key + ".mem")
        if not path.is_file():
            raise ValueError(f"缺少普通文件 {path}")
        with path.open("rb") as f:
            text = f.read(512 * 6 + 1)
        if not MATRIX.fullmatch(text):
            raise ValueError(f"{path} 应恰有 512 行，每行 4 位十六进制原码")
        originals[key] = text
    frame = b"".join(bytes.fromhex(originals[key].decode("ascii")) for key in "qkv")
    return frame, originals


def mem(codes):
    return "".join(f"{x:04x}\n" for x in codes).encode("ascii")


def rne(num, den):
    """非负整数比值就近舍入，半格取偶。"""
    q, r = divmod(num, den)
    return q + (2 * r > den or (2 * r == den and q % 2 == 1))


@lru_cache(maxsize=1)
def coefficients():
    with localcontext() as ctx:
        ctx.prec = 112
        ctx.rounding = ROUND_HALF_EVEN
        ends = [round((65535 << 4) * (-Decimal(i) / 16).exp()) for i in range(257)]
        correction = [0] * 128
        norm = 1 - (-Decimal(1) / 16).exp()
        for i in range(1, 127):
            mid = Decimal((2 * i + 1) * 32 - 1) / 2
            target = 4096 * (1 - (-mid / 65536).exp()) / norm
            correction[i] = round(target - mid)
    return ends, correction


def weight(d):
    if d >= 1 << 20:
        return 0
    ends, correction = coefficients()
    j, r = divmod(d, 4096)
    position = r + correction[r // 32]
    return rne(4096 * ends[j] - position * (ends[j] - ends[j + 1]), 65536)


def matrices(frame):
    if len(frame) != 3072:
        raise ValueError("一帧 Q/K/V 应有 3072 字节")
    rows = list(struct.iter_unpack(">32H", frame))
    return rows[:16], rows[16:32], list(zip(*rows[32:]))


def compute(frame):
    q, k, columns = matrices(frame)
    out = []
    for query in q:
        scores = [sum(a * b for a, b in zip(query, key)) for key in k]
        local, peak = max(scores[:8]), max(scores)
        if min(scores) == peak:
            out.extend(rne(sum(col), 16) for col in columns)
            continue
        p0 = [weight(local - s) for s in scores[:8]]
        p1 = [weight(peak - s) for s in scores[8:]]
        a = rne(weight(peak - local) * 65536, 65535)
        d = sum(p1) + rne(sum(p0) * a, 65536)
        if not 65535 <= d <= 1048560:
            raise ArithmeticError("归一化分母超界")
        for col in columns:
            u0 = sum(p * w for p, w in zip(p0, col[:8]))
            u1 = sum(p * w for p, w in zip(p1, col[8:]))
            b0, b1 = rne(u0, 2048), rne(u1, 2048)
            n = 2048 * (b1 + rne(b0 * a, 65536))
            if not 0 <= n < 1 << 36:
                raise ArithmeticError("合并分子超界")
            out.append(min(65535, rne(n, d)))
    return out


@lru_cache(maxsize=4096)
def scaled(delta, digits):
    """Return floor(Decimal.exp(delta/65536) * 10**digits), for delta <= 0."""
    with localcontext() as ctx:
        ctx.prec = digits + 24
        ctx.rounding = ROUND_HALF_EVEN
        # Every legal negative exponent is > -2097152; no Decimal underflow.
        return int((Decimal(delta) / 65536).exp().scaleb(digits))


def side(scores, col, twice_boundary):
    # Compare a weighted mean against a half-code. Eliminate equal-score
    # cancellations before normalizing, even when the survivors are tiny.
    terms = {}
    for s, v in zip(scores, col):
        terms[s] = terms.get(s, 0) + 2 * v - twice_boundary
    terms = {s: a for s, a in terms.items() if a}
    if not terms:
        return 0
    peak = max(terms)
    # exp() is correctly rounded; in the scaled integer units its rounding
    # plus truncation error is < 2. Everything after scaled() is integral.
    radius = 2 * sum(abs(a) for a in terms.values())
    for digits in (80, 160, 320):
        center = sum(a * scaled(s - peak, digits) for s, a in terms.items())
        if abs(center) > radius:
            return 1 if center > 0 else -1
    raise ArithmeticError("数学半码方向未能确认，未生成数学参考码")


def ideal(frame):
    """Mathematical softmax(QK^T)V in UQ8.8 output codes. No Wide rounding."""
    q, k, columns = matrices(frame)
    out = []
    ties = 0
    for query in q:
        scores = [sum(query[d] * key[d] for d in range(32)) for key in k]
        peak = max(scores)
        weights = [scaled(s - peak, 80) for s in scores]
        for col in columns:
            # Truncated weights locate a candidate only. Validate both
            # boundaries, allowing either decision to correct that estimate.
            guess = rne(sum(x * y for x, y in zip(weights, col)), sum(weights))
            for y in (guess, guess - 1, guess + 1):
                if not 0 <= y <= 65535:
                    continue
                left, right = (side(scores, col, 2 * y + d) for d in (-1, 1))
                if (left > 0 or left == 0 and y % 2 == 0) and (
                        right < 0 or right == 0 and y % 2 == 0):
                    out.append(y)
                    ties += int(left == 0 or right == 0)
                    break
            else:
                raise ArithmeticError("数学参考码区间核验失败")
    return out, ties
