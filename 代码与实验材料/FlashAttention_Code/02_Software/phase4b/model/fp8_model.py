"""Independent Phase 4B FP8 model (bit operations + separate nearest-grid path)."""
from __future__ import annotations
import hashlib, json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
HANDOFF = ROOT / "handoff"
QA = HANDOFF / "qa4b"

E4_FRAC_BITS = 3
E4_EXP_BITS = 4
E4_BIAS = 7
E5_FRAC_BITS = 2
E5_EXP_BITS = 5
E5_BIAS = 15


def e4_mag512(code: int) -> int:
    """Positive finite E4M3FN code -> magnitude * 512 (integer). NaN raises."""
    code = int(code) & 0xFF
    if code >= 128:
        raise ValueError("expected nonnegative code")
    e = (code >> 3) & 0xF
    f = code & 7
    if e == 15 and f == 7:
        raise ValueError("E4M3FN NaN")
    if e == 0:
        return f
    return (8 + f) << (e - 1)


def e5_mag65536(code: int) -> int:
    """Positive finite E5M2 code -> magnitude * 65536 (integer). Special raises."""
    code = int(code) & 0xFF
    if code >= 128:
        raise ValueError("expected nonnegative code")
    e = (code >> 2) & 0x1F
    f = code & 3
    if e == 31:
        raise ValueError("E5M2 inf/NaN")
    if e == 0:
        return f
    return (4 + f) << (e - 1)


def decode_e4(code: int):
    """Decode signed E4M3FN code: returns (is_nan, value_scaled512_signed)."""
    code = int(code) & 0xFF
    sign = -1 if (code & 0x80) else 1
    e = (code >> 3) & 0xF
    f = code & 7
    if e == 15 and f == 7:
        return True, 0
    mag = f if e == 0 else (8 + f) << (e - 1)
    return False, sign * mag


def decode_e5(code: int):
    """Decode signed E5M2 code: returns (kind, value_scaled65536_signed)."""
    code = int(code) & 0xFF
    sign = -1 if (code & 0x80) else 1
    e = (code >> 2) & 0x1F
    f = code & 3
    if e == 31:
        if f == 0:
            return "inf", 0
        return "nan", 0
    mag = f if e == 0 else (4 + f) << (e - 1)
    return "finite", sign * mag


# Separate nearest-grid encoders (table search, integer-scaled exact arithmetic)
E4_POS_GRID = np.array([e4_mag512(c) for c in range(127)], dtype=np.int64)
E5_POS_GRID = np.array([e5_mag65536(c) for c in range(124)], dtype=np.int64)


def _nearest_grid_positive(v: np.ndarray, grid: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=np.int64)
    r = np.searchsorted(grid, v, side="left")
    # input range is within finite positive grid in all uses here
    r = np.clip(r, 1, len(grid) - 1)
    l = r - 1
    gl = grid[l]
    gr = grid[r]
    choose_r = (2 * v > gl + gr) | ((2 * v == gl + gr) & ((r % 2) == 0))
    return np.where(choose_r, r, l).astype(np.uint8)


def encode_uq88_e4_nearest(raw: np.ndarray) -> np.ndarray:
    raw = np.asarray(raw, dtype=np.int64)
    v = raw * 2  # UQ8.8 raw/256 * 512
    return _nearest_grid_positive(v, E4_POS_GRID)


def encode_uq88_e5_nearest(raw: np.ndarray) -> np.ndarray:
    raw = np.asarray(raw, dtype=np.int64)
    v = raw * 256  # raw/256 * 65536
    return _nearest_grid_positive(v, E5_POS_GRID)


def _encode_uq88_e4_one(raw: int) -> int:
    if raw < 8:
        return raw << 1
    h = raw.bit_length() - 1  # 3..15
    n = raw << (15 - h)
    frac = (n >> 12) & 7
    round_bit = (n >> 11) & 1
    sticky = 1 if (n & 0x7FF) else 0
    up = round_bit & (sticky | (frac & 1))
    base = ((h - 1) << 3) | frac
    return base + up


def _encode_uq88_e5_one(raw: int) -> int:
    if raw == 0:
        return 0
    h = raw.bit_length() - 1  # 0..15, all nonzero UQ8.8 inputs are normal in E5M2
    n = raw << (15 - h)
    frac = (n >> 13) & 3
    round_bit = (n >> 12) & 1
    sticky = 1 if (n & 0xFFF) else 0
    up = round_bit & (sticky | (frac & 1))
    e = h + 7
    base = (e << 2) | frac
    return base + up


def encode_uq88_e4_bitwise(raw: np.ndarray) -> np.ndarray:
    return np.array([_encode_uq88_e4_one(int(x)) for x in np.asarray(raw).ravel()], dtype=np.uint8).reshape(np.shape(raw))


def encode_uq88_e5_bitwise(raw: np.ndarray) -> np.ndarray:
    return np.array([_encode_uq88_e5_one(int(x)) for x in np.asarray(raw).ravel()], dtype=np.uint8).reshape(np.shape(raw))


def encode_signed_mid_e4(num512: np.ndarray) -> np.ndarray:
    """Encode real value = num512 / 512 into signed E4M3FN using RNE."""
    num512 = np.asarray(num512, dtype=np.int64)
    sign = (num512 < 0).astype(np.uint8) << 7
    mag = np.abs(num512)
    pos = _nearest_grid_positive(mag, E4_POS_GRID)
    out = sign | pos
    # canonical zero when value is exactly zero
    out = np.where(num512 == 0, 0, out).astype(np.uint8)
    return out


def decode_e4_array(codes: np.ndarray):
    """Vector decode signed E4M3FN -> (is_nan bool array, int64 scaled512)."""
    c = np.asarray(codes, dtype=np.uint8)
    sign = np.where((c & 0x80) != 0, -1, 1).astype(np.int64)
    e = ((c >> 3) & 0xF).astype(np.int64)
    f = (c & 7).astype(np.int64)
    nan = (e == 15) & (f == 7)
    mag = np.where(e == 0, f, (8 + f) << np.maximum(e - 1, 0))
    return nan, sign * mag


def load_cases():
    a = np.concatenate([np.load(QA / "qkv.npy"), np.load(QA / "fresh.npy")]).astype(np.uint16)
    assert a.shape == (200, 3, 16, 32)
    import csv
    rows = []
    for fn in ("cases.csv", "fresh.csv"):
        with open(QA / fn, encoding="utf-8-sig", newline="") as f:
            rows.extend(list(csv.DictReader(f)))
    assert len(rows) == 200 and [int(r["idx"]) for r in rows] == list(range(200))
    return a, rows


def build_codes_and_mid(raw200: np.ndarray):
    # raw200 [200,3,16,32] uint16
    codes = encode_uq88_e4_bitwise(raw200)
    # midpoint K using original integer codes: (2K - max - min)/512
    k = raw200[:, 1].astype(np.int64)  # [200,16,32]
    mn = k.min(axis=1, keepdims=True)
    mx = k.max(axis=1, keepdims=True)
    num = 2 * k - mx - mn
    mid = encode_signed_mid_e4(num)
    return codes, mid


def build_model(codes: np.ndarray, mid: np.ndarray) -> np.ndarray:
    qnan, qv = decode_e4_array(codes[:, 0])
    knan, kv = decode_e4_array(codes[:, 1])
    mnan, mv = decode_e4_array(mid)
    assert not (qnan.any() or knan.any() or mnan.any())
    direct = np.einsum("cid,cjd->cij", qv, kv, optimize=True)
    midp = np.einsum("cid,cjd->cij", qv, mv, optimize=True)
    return np.stack([direct, midp], axis=0).astype("<i8")


def sha_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


if __name__ == "__main__":
    raw, rows = load_cases()
    x = np.arange(65536, dtype=np.int64)
    enc4_b = encode_uq88_e4_bitwise(x)
    enc4_n = encode_uq88_e4_nearest(x)
    enc5_b = encode_uq88_e5_bitwise(x)
    enc5_n = encode_uq88_e5_nearest(x)
    print("E4 bitwise==nearest:", np.array_equal(enc4_b, enc4_n), "sha", hashlib.sha256(enc4_b.tobytes()).hexdigest())
    print("E5 bitwise==nearest:", np.array_equal(enc5_b, enc5_n), "sha", hashlib.sha256(enc5_b.tobytes()).hexdigest())
    print("round256 E4", int((enc4_b == 0x78).sum()), "E5", int((enc5_b == 0x5C).sum()))
    spec = json.loads((QA / "digests.json").read_text())
    print("expected encE4", spec["encE4.npy"][2])
    print("expected encE5", spec["encE5.npy"][2])
    codes, mid = build_codes_and_mid(raw)
    print("codes sha", hashlib.sha256(codes.tobytes()).hexdigest(), "expected", spec["codes.npy"][2])
    print("mid sha", hashlib.sha256(mid.tobytes()).hexdigest(), "expected", spec["mid.npy"][2])
    model = build_model(codes, mid)
    print("model sha", hashlib.sha256(model.tobytes()).hexdigest(), "expected", spec["model.npy"][2])
