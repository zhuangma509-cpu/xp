#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract compact RTL declaration excerpts used by Phase 5 storage/traversal analysis."""
import hashlib
import os

SRC_ROOT = os.environ.get("FA_SRC_ROOT", os.path.join(os.getcwd(), "FA"))
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       'evidence', 'rtl_excerpts')
ITEMS = [
    ('tb_p35_full_constants.txt', 'phase36/verification/phase35/tb_p35_full.sv', [(15, 27), (100, 108)]),
    ('p_cache_storage.txt', 'phase36/rtl/phase2/p_cache.v', [(64, 90)]),
    ('p3_backend_sched_storage.txt', 'phase36/rtl/phase35/p3_backend_sched.v', [(100, 118), (138, 178), (408, 424)]),
    ('opt_sm_storage.txt', 'phase36/rtl/phase35/opt_sm.v', [(28, 55), (100, 106), (165, 175)]),
    ('systolic_array_accum.txt', 'phase36/rtl/phase2/systolic_array.v', [(22, 36), (190, 200), (208, 228)]),
    ('p3_inverse_dual_widths.txt', 'phase36/rtl/phase3/p3_inverse_dual.v', [(1, 16), (75, 92)]),
]


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    manifest = []
    for out_name, rel, ranges in ITEMS:
        path = os.path.join(SRC_ROOT, rel)
        with open(path, 'rb') as f:
            raw = f.read()
        sha = hashlib.sha256(raw).hexdigest()
        lines = raw.decode('utf-8', errors='replace').splitlines()
        out = []
        out.append(f"# Phase 5 compact excerpt; source_project_relative_path={rel}")
        out.append(f"# source_sha256={sha}; extracted_ranges={ranges}; original file unchanged")
        for a, b in ranges:
            out.append(f"# --- {rel}:{a}-{b} ---")
            for i in range(a, min(b, len(lines)) + 1):
                out.append(f"{i}: {lines[i - 1]}")
        with open(os.path.join(OUT_DIR, out_name), 'w', encoding='utf-8', newline='\n') as f:
            f.write("\n".join(out) + "\n")
        manifest.append((out_name, rel, sha))
    with open(os.path.join(OUT_DIR, 'SOURCE.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write("# Compact RTL excerpts copied from frozen Phase-3.6 project for Phase 5 storage/traversal analysis only.\n")
        f.write("# No RTL was modified; no new synthesis was run.\n")
        for out_name, rel, sha in manifest:
            f.write(f"{out_name}\t{rel}\t{sha}\n")
    print(f"wrote {len(manifest)} excerpts to {OUT_DIR}")


if __name__ == '__main__':
    main()
