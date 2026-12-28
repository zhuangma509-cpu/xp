"""精确参考。只读数学定义，输入为 Fraction / int 或带符号的特殊值字符串。"""
from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction as F
from functools import cached_property, lru_cache

NAN = ("NaN", "-NaN")
INF = ("Inf", "-Inf")
NONFINITE = NAN + INF


def pow2(n):
    return F(2) ** n


def mag(x):
    return F(0) if x == "-0" else abs(F(x))


@dataclass(frozen=True)
class Format:
    name: str
    m: int
    bias: int
    top: int             # 最大正有限编码
    qnan: int            # 选用的 NaN，非有限保留码不参与插值
    inf: int = 0         # 0 表示无 Inf
    uz: bool = False

    def decode(self, b):
        if not 0 <= b < 256:
            raise ValueError("FP8 原码超范围")
        neg, code = divmod(b, 128)
        if not code:
            return (NAN[0] if self.uz else "-0") if neg else F(0)
        if code > self.top:
            return INF[neg] if code == self.inf else NAN[neg]
        e, m = divmod(code, 1 << self.m)
        significand = F(m, 1 << self.m) + int(e != 0)
        return (-1)**neg * significand * pow2(max(e, 1) - self.bias)

    @cached_property
    def grid(self):
        positive = [self.decode(i) for i in range(self.top + 1)]
        # 紧邻最大值的下一格，按末档 ULP 延拓。只用于分辨 RNE 后是否溢出。
        return positive + [2 * positive[-1] - positive[-2]]

    def encode(self, x, sat=True):
        """OFP8 / ONNX 数值转换，返回 (原码, 有限值按 RNE 舍入后越界)。"""
        if x in NAN:
            return self.qnan | (128 if x == "-NaN" else 0), False
        if x in INF:
            if self.uz:
                return self.qnan, False
            code = self.top if sat else self.inf or self.qnan
            return code | (128 if x == "-Inf" else 0), False
        y = mag(x)
        above = min(bisect_left(self.grid, y), self.top + 1)
        below = max(0, above - 1)
        chosen = min((below, above), key=lambda i: (abs(y - self.grid[i]), i % 2))
        overflow = chosen > self.top
        if overflow:
            chosen = self.top if sat else self.inf or self.qnan
        neg = x == "-0" or x < 0
        if neg and (chosen != 0 or not self.uz):
            chosen |= 128
        return chosen, overflow

    def category(self, b):
        x = self.decode(b)
        if x in NONFINITE:
            return x
        if x == "-0" or not x:
            return "-0" if b else "+0"
        return ("-" if b >= 128 else "+") + ("normal" if b % 128 >= 2**self.m else "sub")


E4 = Format("E4M3", 3, 7, 0x7e, 0x7f)
E5 = Format("E5M2", 2, 15, 0x7b, 0x7e, 0x7c)
UZ4 = Format("E4M3FNUZ", 3, 8, 0x7f, 0x80, uz=True)
UZ5 = Format("E5M2FNUZ", 2, 16, 0x7f, 0x80, uz=True)
FORMATS = E4, E5, UZ4, UZ5


def onnx_e4m3fn(code):
    """直接按 ONNX 逐位公式独立求值，先排除 NaN、负零。"""
    if code in (127, 255):
        return NAN[code // 128]
    if code == 128:
        return "-0"
    sign, *rest = [int(b) for b in f"{code:08b}"]
    e = sum(bit * weight for bit, weight in zip(rest, (8, 4, 2, 1)))
    m = sum(F(bit, denom) for bit, denom in zip(rest[-3:], (2, 4, 8)))
    return (-1)**sign * ((1 + m) * pow2(e - 7) if e else m / 64)


@lru_cache
def uq_table():
    """UQ8.8→E4M3，含是否不精确。遍历全部 UQ 原码并独立检查最近性。"""
    table = []
    for i in range(65536):
        x = F(i, 256)
        b, overflow = E4.encode(x)
        assert not overflow
        q = onnx_e4m3fn(b)
        table.append((b, int(q != x)))
    return tuple(table)


@lru_cache
def product(a, b):
    """不舍入。返回 ×2^18 有符号整数和 NaN 位。"""
    x, y = E4.decode(a), E4.decode(b)
    if x in NAN or y in NAN:
        return 0, 1
    v = F(0) if "-0" in (x, y) else x * y * 2**18
    assert v.denominator == 1 and abs(v) < 2**36
    return int(v), 0


def scale_decode(code):
    if not 0 <= code < 256:
        raise ValueError("UE8M0 原码超范围")
    return NAN[0] if code == 255 else pow2(code - 127)


def mx_encode(xs, fmt=E4, protect=False):
    """MX 1.1 §6.3 基线和可选避饱和策略。输出尺度字节、私有码、有限越界数。"""
    if len(xs) != 32 or fmt not in (E4, E5):
        raise ValueError("本裁判仅支持 32 项 MXFP8")
    if any(x in NONFINITE for x in xs):
        return 255, (0,) * 32, None
    a = max(map(mag, xs))
    if not a:
        exponent = 0
    else:
        # 用有理数比较，避免浮点 log2 在阶码边界误判。
        n = a.numerator.bit_length() - a.denominator.bit_length()
        n -= int(pow2(n) > a)
        exponent = n - (8 if fmt == E4 else 15)
        if protect and fmt.encode(a / pow2(exponent))[1]:
            exponent += 1
        exponent = min(127, max(-127, exponent))
    vals = [fmt.encode(x if x == "-0" else F(x) / pow2(exponent)) for x in xs]
    return exponent + 127, tuple(q for q, _ in vals), sum(b for _, b in vals)


def mx_decode(scale, codes, fmt=E4):
    """超 Float32 选择保留精确值，供诊断。"""
    if len(codes) != 32 or fmt not in (E4, E5):
        raise ValueError("本裁判仅支持 32 项 MXFP8")
    factor = scale_decode(scale)
    if factor in NAN:
        return (NAN[0],) * 32
    return tuple(x if isinstance(x, str) else x * factor for x in map(fmt.decode, codes))
