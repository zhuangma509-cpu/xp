#!/usr/bin/env python3
"""Create explicit V0..V3 build manifests (exactly one formal top each)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

P2_BASE = [
    "rtl/phase2/pe.v",
    "rtl/phase2/delay_pipe.v",
    "rtl/phase2/systolic_array.v",
    "rtl/phase2/exp_rom_lut.v",
    "rtl/phase2/exp_rom_base2.v",
    "rtl/phase2/p_cache.v",
]
P2_OLD_SM = [
    "rtl/phase2/exp_lane_lut.v",
    "rtl/phase2/exp_lane_base2.v",
    "rtl/phase2/exp8_row.v",
    "rtl/phase2/softmax_frontend.v",
]
P2_LOADER = "rtl/phase2/phase2_loader.v"
P3 = [
    "rtl/phase3/p3_mul35.v",
    "rtl/phase3/p3_inv_unit.v",
    "rtl/phase3/p3_inverse_dual.v",
    "rtl/phase3/p3_vpu.v",
]
TOP = "rtl/phase3/flash_attention_top.v"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    versions = {}
    v0 = P2_BASE + P2_OLD_SM + [P2_LOADER] + P3 + [
        "rtl/phase3/p3_backend.v", "rtl/phase3/flash_attention_core.v", TOP,
    ]
    v1 = P2_BASE + P2_OLD_SM + [P2_LOADER] + P3 + [
        "rtl/phase35/p3_backend_sched.v", "rtl/phase3/flash_attention_core.v", TOP,
    ]
    v2 = P2_BASE + [P2_LOADER] + P3 + [
        "rtl/phase35/p3_backend_sched.v",
        "rtl/phase35/opt_exp_lane.v",
        "rtl/phase35/opt_sm.v",
        "rtl/phase35/flash_attention_core_pipe.v",
        TOP,
    ]
    v3 = P2_BASE + ["rtl/phase35/phase2_loader_ram.v"] + P3 + [
        "rtl/phase35/p3_backend_sched.v",
        "rtl/phase35/opt_exp_lane.v",
        "rtl/phase35/opt_sm.v",
        "rtl/phase35/flash_attention_core_pipe.v",
        TOP,
    ]
    specs = [
        ("V0", "base", v0, "Original Phase-3 RTL baseline", []),
        ("V1", "sched", v1, "P=C=1 scheduling: backend_sched", []),
        ("V2", "pipe", v2, "Add block softmax + four-stage Exp + schedule", ["P35_BLOCK_SM"]),
        ("V3", "ram", v3, "Add reset-free distributed-RAM cache arrays", ["P35_BLOCK_SM"]),
    ]
    for ver, name, srcs, desc, tbdefs in specs:
        for rel in srcs:
            if not (ROOT / rel).exists():
                raise SystemExit(f"missing source {rel}")
        if sum(Path(x).name == "flash_attention_top.v" for x in srcs) != 1:
            raise SystemExit(f"{ver}: expected exactly one formal top")
        if ver in ("V2", "V3"):
            for bad in ("rtl/phase2/exp8_row.v", "rtl/phase2/softmax_frontend.v"):
                if bad in srcs:
                    raise SystemExit(f"{ver}: forbidden legacy SM source {bad}")
        hashes = {rel: sha(ROOT / rel) for rel in srcs}
        h = hashlib.sha256()
        for rel in sorted(hashes):
            h.update(rel.encode())
            h.update(hashes[rel].encode())
        build_id = f"p35-{name}-{h.hexdigest()[:12]}"
        man = {
            "version": ver,
            "name": name,
            "description": desc,
            "build_id": build_id,
            "formal_top": TOP,
            "formal_top_module": "flash_attention_top",
            "rtl_sources": srcs,
            "simulation_sources": srcs + ["official/code/rtl/simple_sram_8port.v"],
            "synthesis_sources": srcs,
            "tb_defines": tbdefs,
            "source_sha256": hashes,
            "official_tb": "official/code/tb/tb_flash_attention.v",
            "official_sram": "official/code/rtl/simple_sram_8port.v",
        }
        versions[ver] = man
        (ROOT / "manifests" / f"{ver}.json").write_text(
            json.dumps(man, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    (ROOT / "manifests" / "index.json").write_text(
        json.dumps({k: {"name": v["name"], "build_id": v["build_id"],
                        "rtl_sources": v["rtl_sources"]}
                    for k, v in versions.items()}, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    print("OK: wrote manifests for " + ", ".join(
        f"{k}={v['name']}({v['build_id']})" for k, v in versions.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
