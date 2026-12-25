#!/usr/bin/env python3
"""Hypothetical GUARD_D4 wrap-to-zero negative case.

The correct fixed-point rule saturates D_pre=2^20 to the 20-bit maximum
1048575.  This child demonstrates a broken 20-bit wrapping implementation:
it must fail loudly with exit code 2 and never substitute D=1.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
sys.path.insert(0, str(C.MODEL_DIR))
import model4a as M


def main() -> int:
    q = np.full((16, 32), 256, dtype=np.int64)
    k = np.full((16, 32), 256, dtype=np.int64)
    v = ((np.arange(512, dtype=np.int64).reshape(16, 32) * 12345 + 7) % 65536)
    rows, cfgs = M.load_configs()
    cfg = next(c for c in cfgs if c["config"] == "GUARD_D4")
    roms = M.load_roms()
    det = M.attention4a(q, k, v, cfg, "lut", roms, detail=True)
    d_pre = det["D_pre"]
    mask = (1 << (4 + 16)) - 1
    wrap_d = d_pre & mask
    print(f"GUARD_D4 D_pre={int(d_pre[0])} raw (rows unique={sorted(set(int(x) for x in d_pre.tolist()))})")
    print(f"hypothetical 20-bit wrap D={int(wrap_d[0])} raw (mask=0x{mask:x})")
    if np.any(wrap_d <= 0):
        print("ERROR: D wrapped to zero under 20-bit truncation; "
              "refusing to substitute D=1. Explicit error exit rc=2.")
        return 2
    print("ERROR: expected wrap-to-zero was not reproduced")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
