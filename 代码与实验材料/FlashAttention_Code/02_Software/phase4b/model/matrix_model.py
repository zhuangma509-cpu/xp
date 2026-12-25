"""Independent Phase 4B software precision model (Float64 backend)."""
from __future__ import annotations
import numpy as np
import fp8_model as FP8

CONFIGS = [
    "REF", "U8", "U6", "U4", "U2",
    "E4_Q", "E4_K", "E4_V", "E4_QK", "E4_QKV",
    "E5_Q", "E5_K", "E5_V", "E5_QK", "E5_QKV",
]
U_INT_BITS = {"U8": 8, "U6": 6, "U4": 4, "U2": 2}


def quantize_fixed(x: np.ndarray, int_bits: int):
    """UQ(int_bits).(8-int_bits) with RNE and clip to 8-bit code 0..255."""
    step = 2.0 ** (int_bits - 8)
    scaled = x / step
    lo = np.floor(scaled)
    frac = scaled - lo
    up = (frac > 0.5) | ((frac == 0.5) & ((lo.astype(np.int64) & 1) == 1))
    code = lo + up.astype(np.float64)
    clipped = np.clip(code, 0.0, 255.0)
    counts = {
        "low": int((code < 0).sum()),
        "high": int((code > 255).sum()),
        "total": int(((code < 0) | (code > 255)).sum()),
    }
    return clipped * step, counts


def fp8_quantized(x: np.ndarray, fmt: str) -> np.ndarray:
    raw = np.rint(x * 256.0).astype(np.int64)
    assert np.max(np.abs(x * 256.0 - raw)) == 0.0
    if fmt == "E4":
        code = FP8.encode_uq88_e4_bitwise(raw)
        nan, val = FP8.decode_e4_array(code)
        assert not nan.any()
        return val.astype(np.float64) / 512.0
    if fmt == "E5":
        code = FP8.encode_uq88_e5_bitwise(raw)
        e = ((code >> 2) & 0x1F).astype(np.int64)
        f = (code & 3).astype(np.int64)
        mag = np.where(e == 0, f, (4 + f) << np.maximum(e - 1, 0))
        return mag.astype(np.float64) / 65536.0
    raise ValueError(fmt)


def apply_config(x: np.ndarray, config: str, stats_out: dict | None = None):
    if config == "REF":
        return x.copy()
    if config in U_INT_BITS:
        y = x.copy()
        total = {"low": 0, "high": 0, "total": 0}
        for j in range(3):
            q, c = quantize_fixed(x[:, j], U_INT_BITS[config])
            y[:, j] = q
            for k in total:
                total[k] += c[k]
        if stats_out is not None:
            stats_out[config] = total
        return y
    fmt, mask = config.split("_")
    assert fmt in ("E4", "E5") and mask in ("Q", "K", "V", "QK", "QKV")
    y = x.copy()
    for j, ch in enumerate("QKV"):
        if ch in mask:
            y[:, j] = fp8_quantized(x[:, j], fmt)
    if stats_out is not None:
        stats_out[config] = {"low": 0, "high": 0, "total": 0}
    return y


def attention_ref(x: np.ndarray):
    """Float64 attention as defined in taskbook 3.2; x shape [N,3,16,32]."""
    q = x[:, 0]
    k = x[:, 1]
    v = x[:, 2]
    s = np.matmul(q, np.swapaxes(k, 1, 2))
    m = np.max(s, axis=2, keepdims=True)
    w = np.exp(s - m)
    out = np.matmul(w / np.sum(w, axis=2, keepdims=True), v)
    maxset = (s == m)
    return out, maxset, s


def evaluate_case(case_x: np.ndarray, config: str, ref_out=None, ref_set=None, stats_out=None):
    y = apply_config(case_x[None, ...], config, stats_out)
    out, maxset, s = attention_ref(y)
    if ref_out is None:
        ref_out, ref_set, _ = attention_ref(case_x[None, ...])
        ref_out = ref_out[0]
        ref_set = ref_set[0]
    d = out[0] - ref_out
    changed_rows = int(np.any(maxset[0] != ref_set, axis=1).sum())
    m = {
        "mae": float(np.mean(np.abs(d))),
        "rmse": float(np.sqrt(np.mean(d * d))),
        "max_abs": float(np.max(np.abs(d))),
        "bias": float(np.mean(d)),
        "changed_rows": changed_rows,
    }
    return m, out[0], maxset[0], s[0]


def eval_all(raw200: np.ndarray, n_cases: int | None = None, with_stats: bool = False):
    if n_cases is None:
        n_cases = raw200.shape[0]
    x = raw200[:n_cases].astype(np.float64) / 256.0
    ref_out = {}
    ref_set = {}
    for i in range(n_cases):
        o, ms, _ = attention_ref(x[i:i + 1])
        ref_out[i] = o[0]
        ref_set[i] = ms[0]
    stats = {}
    rows = []
    for cfg in CONFIGS:
        for i in range(n_cases):
            m, _, _, _ = evaluate_case(x[i], cfg, ref_out[i], ref_set[i], stats if with_stats else None)
            rows.append((cfg, i, m))
    return rows, stats
