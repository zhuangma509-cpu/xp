#!/usr/bin/env python3
"""Generate the frozen 96-case stress set with NumPy default_rng(42317)."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
AMPS = [8, 12, 16, 24, 32, 48, 96, 256]
CLASSES = ["normal", "near", "outlier"]


def main():
    rng = np.random.default_rng(42317)
    frames = []
    meta = []
    idx = 0
    for amp in AMPS:
        for j in range(12):
            q = rng.integers(0, 256 * amp, size=(16, 32), dtype=np.int64)
            k = rng.integers(0, 256 * amp, size=(16, 32), dtype=np.int64)
            v = rng.integers(0, 256 * amp, size=(16, 32), dtype=np.int64)
            cls = CLASSES[j % 3]
            if cls == "near":
                perturb = rng.integers(-2, 3, size=(8, 32), dtype=np.int64)
                k[8:16, :] = np.clip(k[0:8, :] + perturb, 0, 65535)
            elif cls == "outlier":
                k[j, 0] = 65535
                v[j, 1] = 65535
            frames.append(np.stack([q, k, v], axis=0))
            meta.append({
                "stress_idx": idx,
                "case": f"stress_A{amp}_{j:02d}",
                "amp": amp,
                "j": j,
                "stress_class": cls,
                "group": f"stress_A{amp}",
                "split": "stress",
                "dataset": "stress",
            })
            idx += 1
    arr = np.stack(frames, axis=0).astype("<i8")
    assert arr.shape == (96, 3, 16, 32)
    out_npy = ROOT / "inputs" / "stress.npy"
    out_csv = ROOT / "inputs" / "stress_meta.csv"
    np.save(out_npy, arr)
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(meta[0].keys()))
        w.writeheader()
        w.writerows(meta)
    info = {
        "rng": "numpy.random.default_rng(42317)",
        "amps": AMPS,
        "per_amp": 12,
        "cases": 96,
        "order": "for amp in amps, for j in 0..11: Q,K,V rng.integers(0,256*amp,(16,32),int64); j%3=0 normal,1 near (K[8:16]=clip(K[0:8]+rng.integers(-2,3,(8,32)),0,65535)),2 outlier (K[j,0]=65535,V[j,1]=65535)",
        "stress.npy": {"sha256": hashlib.sha256(out_npy.read_bytes()).hexdigest(), "bytes": out_npy.stat().st_size, "shape": list(arr.shape), "dtype": str(arr.dtype)},
        "stress_meta.csv": {"sha256": hashlib.sha256(out_csv.read_bytes()).hexdigest(), "rows": len(meta)},
    }
    (ROOT / "reports" / "stress_generation.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
