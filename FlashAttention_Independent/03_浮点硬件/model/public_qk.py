"""Reproducible course -> OFP8 E4M3 codes and all exact public QK dots."""
import argparse
import hashlib
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "common/golden"))
import reference as ref


def positive_table(fmt):
    """All positive finite encodings and zero in increasing order."""
    m, bias, last = {"e4": (3, 7, 126), "e5": (2, 15, 123)}[fmt]
    field, mant = np.divmod(np.arange(last + 1), 1 << m)
    sig = mant + ((field != 0) << m)
    return np.ldexp(sig.astype(np.float64), np.maximum(field, 1) - bias - m)


def quantize(x, fmt="e4"):
    """Finite binary64 input, RNE + SAT, returns codes, decoded values, overflow mask."""
    x = np.asarray(x, dtype=np.float64)
    if not np.isfinite(x).all():
        raise ValueError("quantize expects finite numbers")
    a = np.abs(x)
    grid = positive_table(fmt)
    mid = (grid[1:] + grid[:-1]) / 2
    # Equality goes to lower code for an even lower code, otherwise upper.
    hi = np.searchsorted(mid, a, side="left")
    up = (hi < len(mid)) & (mid[np.minimum(hi, len(mid)-1)] == a) & ((hi & 1) == 1)
    idx = hi + up
    over = (a > 464) if fmt == "e4" else (a >= 61440)
    code = idx.astype(np.uint8) | (np.signbit(x).astype(np.uint8) << 7)
    return code, np.copysign(grid[idx], x), over


def exact_public(x):
    # Do all 65536 conversions, then look up the whole public stream.
    codes, decoded, sat = quantize(np.arange(65536, dtype=np.int64) / 256)
    assert not np.any(sat) and np.all(decoded * 256 == np.rint(decoded * 256))
    q9 = (decoded * 512).astype(np.int64)
    q, k, _ = q9[x].transpose(1, 0, 2, 3)
    s = q @ k.swapaxes(-1, -2)
    assert np.all((s & 3) == 0) and 0 <= s.min() and s.max() <= 1 << 39
    return codes[x], s


def emit(dest):
    if not __debug__:
        raise RuntimeError("run with python3 -B, never -O")
    x, _ = ref.public()
    codes, s = exact_public(x)
    dest.mkdir(parents=True, exist_ok=True)
    for name, a in (("qkv.u8", codes), ("qk_q18.i64be", s.astype(">i8"))):
        raw = a.tobytes()
        with (dest / name).open("xb") as f:
            f.write(raw)
        print(name, a.shape, a.dtype, a.min(), a.max(), hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    emit(ap.parse_args().out)
