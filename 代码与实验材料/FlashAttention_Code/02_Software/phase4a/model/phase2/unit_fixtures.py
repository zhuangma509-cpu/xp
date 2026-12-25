#!/usr/bin/env python3
"""Deterministic private fixtures for the Phase-2 loader/cache unit testbenches.

The loader testbench preloads the official simple_sram_8port model with 2048
16-bit words; the P-cache testbench preloads 16 x 128-bit rows.  Both files are
generated locally from default_rng with fixed seeds so the unit runs are
reproducible and contain no external data.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

LOADER_SEED = 20261220
PCACHE_SEED = 20261221


def write_loader_fixture(out_dir: Path, seed: int = LOADER_SEED, depth: int = 2048):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    words = rng.integers(0, 65536, depth, dtype=np.int64)
    path = out_dir / "priv_sram.hex"
    path.write_text("".join(f"{int(w):04x}\n" for w in words), encoding="ascii", newline="\r\n")
    return {
        "seed": seed,
        "depth": depth,
        "path": "priv_sram.hex",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "first8": [int(x) for x in words[:8]],
    }


def write_p_rows_fixture(out_dir: Path, seed: int = PCACHE_SEED):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    rows = rng.integers(0, 65536, (16, 8), dtype=np.int64)
    lines = []
    for row in rows:
        word = 0
        for lane in range(8):
            word |= int(row[lane]) << (16 * lane)
        lines.append(f"{word:032x}\n")
    path = out_dir / "p_rows.hex"
    path.write_text("".join(lines), encoding="ascii", newline="\r\n")
    return {
        "seed": seed,
        "rows": 16,
        "cols": 8,
        "path": "p_rows.hex",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "first8": [int(x) for x in rows[0][:8]],
    }


if __name__ == "__main__":
    import sys
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "runs/_dev_phase2_fixtures")
    print(write_loader_fixture(target))
    print(write_p_rows_fixture(target))
