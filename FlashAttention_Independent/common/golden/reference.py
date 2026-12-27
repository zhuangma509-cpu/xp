"""sync350 数值入口。输入为 (帧,3,16,32) UQ8.8 原码，输出为 (帧,16,32)。
整数规格复用冻结包，数学目标独立于块序和 RTL。用 -B 运行。
"""
import argparse
import csv
import gzip
import hashlib
import importlib.util
from decimal import Decimal, localcontext
from pathlib import Path

import numpy as np

COMMON = Path(__file__).resolve().parents[1]
BASE = COMMON / "baseline/fa350"
ARCHIVE = COMMON.parents[1] / "work/nz/fa_verify/golden"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _load_integer():
    # 通过绝对路径导入，避免项目内多个同名 integer.py 互相覆盖。
    source = BASE / "integer.py"
    if sha(source.read_bytes()) != "d46db0a7cbd04046e18a235cbcb76d4c5a8a35b11cf88c3f5bff65c63c41ae42":
        raise ValueError("冻结整数模型已改变")
    spec = importlib.util.spec_from_file_location("fa350_integer", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_spec = _load_integer()


def codes(x, shape=(3, 16, 32)):
    x = np.asarray(x)
    if (x.ndim != 1 + len(shape) or x.shape[1:] != shape or not x.size
            or x.dtype.kind not in "iu" or x.min() < 0 or x.max() > 65535):
        raise ValueError(f"需要无符号 UQ8.8 整数原码 (n,{shape})，实得 {x.shape}, {x.dtype}")
    return x.astype(np.int64, copy=False)


def public():
    raw = gzip.decompress((BASE / "data/qkv.u16be.gz").read_bytes())
    with (BASE / "data/vectors.csv").open(newline="") as f:
        meta = list(csv.DictReader(f))
    if len(meta) != 1200 or len(raw) != 3072 * len(meta):
        raise ValueError("数据集大小错误")
    for i, row in enumerate(meta):
        if int(row["id"]) != i or sha(raw[3072*i:3072*(i+1)]) != row["sha"]:
            raise ValueError(f"输入身份错误 id={i}")
    return codes(np.frombuffer(raw, ">u2").reshape(-1, 3, 16, 32)), meta


def integer(x, mode="base2"):
    if mode not in ("base2", "lut") or not __debug__:
        raise ValueError("使用 base2 或 lut 模式，禁用 python -O")
    return _spec.evaluate(codes(x), mode)["out"]


def _resolve(gaps, v, floor, digits):
    # 改写自本人历史独立模型 work/nz/fa_verify/golden/ideal.py 的 near_half。
    # 同分组先消去严格相抵的系数，以剩余最小差值重定标，保留微小尾项的方向。
    terms = {}
    for gap, val in zip(gaps, v):
        d = int(gap)
        terms[d] = terms.get(d, 0) + 2 * int(val) - 2 * floor - 1
    terms = {d: c for d, c in terms.items() if c}
    if not terms:
        return floor + floor % 2
    shift = min(terms)
    with localcontext() as ctx:
        ctx.prec = digits
        sign = sum(c * (Decimal(shift - d) / 65536).exp() for d, c in terms.items())
        if abs(sign) < Decimal(10) ** (12 - digits):
            raise ArithmeticError("边界符号未收敛，需要继续提高精度")
        return floor + int(sign > 0)


def mathematical(x):
    """返回未舍入实值 Float64 和独立 RNE 目标码。QK 精确做差后才转为浮点。"""
    q, k, v = codes(x).transpose(1, 0, 2, 3)
    s = q @ k.swapaxes(1, 2)
    gaps = s.max(axis=2, keepdims=True) - s
    w = np.exp(-gaps / 65536.0)
    y = (w @ v) / w.sum(axis=2, keepdims=True)
    target = np.rint(y).astype(np.int64)
    for i, r, c in np.argwhere(np.abs(y - np.floor(y) - 0.5) <= 1e-8):
        args = gaps[i, r], v[i, :, c], int(y[i, r, c])
        a, b = _resolve(*args, 80), _resolve(*args, 112)
        if a != b:
            raise ArithmeticError(f"需手工复核半整数 {(i, r, c)}")
        target[i, r, c] = a
    return y / 256.0, target


def metrics(out, real, target, ids=None):
    """统一实值与目标码误差，ids 用于将子集极值映回源帧。"""
    out, target = (codes(z, (16, 32)) for z in (out, target))
    real = np.asarray(real, dtype=np.float64)
    if real.shape != out.shape or target.shape != out.shape or not np.isfinite(real).all():
        raise ValueError("结果形状不一致或参考含非有限数")
    ids = np.arange(len(out)) if ids is None else np.asarray(ids)
    if ids.shape != (len(out),):
        raise ValueError("缺少对应的源帧 ID")
    result = dict(frames=len(out), words=out.size, diff=int(np.count_nonzero(out != target)))
    for name, e in (("code", out - target), ("real", out / 256.0 - real)):
        ae = np.abs(e)
        f, r, c = np.unravel_index(ae.argmax(), ae.shape)
        result.update({name + "_" + key: val for key, val in dict(
            mae=ae.mean(), rmse=np.sqrt(np.mean(e * e)), bias=e.mean(),
            p99=np.quantile(ae, .99, method="higher"), maximum=ae[f,r,c],
            id=ids[f], row=r, col=c).items()})
    return {k: v.item() if isinstance(v, np.generic) else v for k, v in result.items()}


def audit(dest):
    x, meta = public()
    real, target = mathematical(x)
    y = {m: integer(x, m) for m in ("base2", "lut")}
    for name, a in {"qkv": x, "ideal": target, **y}.items():
        raw = bytes.fromhex((ARCHIVE / f"{name}.mem").read_text("ascii"))
        if a.astype(">u2").tobytes() != raw:
            raise ValueError(f"与独立存档不一致 {name}")
        print(name, "words", a.size, "sha256_u16be", sha(raw))
    groups = {"teacher": [0], "all": range(len(x)),
              "unique": sorted(np.unique([r["sha"] for r in meta], return_index=True)[1])}
    for i, row in enumerate(meta):
        groups.setdefault("suite_" + row["suite"], []).append(i)
    rows = []
    for name, ids in groups.items():
        ix = np.asarray(ids)
        for mode, output in y.items():
            rows.append(dict(group=name, mode=mode, **metrics(output[ix], real[ix], target[ix], ix)))
    for row in rows[:6]:
        print(row["group"], row["mode"], "different", row["diff"], "MAE_codes",
              round(row["code_mae"], 8), "max_codes", row["code_maximum"])
    print("PASS public independent archive cross-check, two integer modes and mathematical RNE")
    if dest:
        with dest.open("x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", type=Path, help="另存分组结果，拒绝覆盖已有文件")
    audit(ap.parse_args().csv)
