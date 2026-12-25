#!/usr/bin/env python3
"""Create explicit V3 / V4-R / V4-H / V4-RH manifests for Phase 3.6."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "rtl/phase3/flash_attention_top.v"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def base_sources():
    # Read the frozen Phase-3.5 V3 source list from the copied reference manifest
    # if present, else reconstruct it exactly as in scripts/gen_manifests.py.
    p35_manifest = ROOT.parent / "phase35" / "manifests" / "V3.json"
    if p35_manifest.exists():
        return json.loads(p35_manifest.read_text(encoding="utf-8"))["rtl_sources"]
    p2_base = [
        "rtl/phase2/pe.v", "rtl/phase2/delay_pipe.v", "rtl/phase2/systolic_array.v",
        "rtl/phase2/exp_rom_lut.v", "rtl/phase2/exp_rom_base2.v", "rtl/phase2/p_cache.v",
    ]
    p3 = ["rtl/phase3/p3_mul35.v", "rtl/phase3/p3_inv_unit.v",
          "rtl/phase3/p3_inverse_dual.v", "rtl/phase3/p3_vpu.v"]
    return p2_base + ["rtl/phase35/phase2_loader_ram.v"] + p3 + [
        "rtl/phase35/p3_backend_sched.v", "rtl/phase35/opt_exp_lane.v",
        "rtl/phase35/opt_sm.v", "rtl/phase35/flash_attention_core_pipe.v", TOP]


def main() -> int:
    v3_sources = base_sources()
    assert sum(Path(x).name == "flash_attention_top.v" for x in v3_sources) == 1
    for rel in v3_sources:
        if not (ROOT / rel).exists():
            raise SystemExit(f"missing V3 source {rel}")

    r_loader = "rtl/phase36/phase2_loader_ram.v"
    h_backend = "rtl/phase36/p3_backend_sched.v"
    versions = {}

    # V3 is byte-identical to the frozen Phase-3.5 V3 baseline and keeps its build_id.
    specs = [
        ("V3", "ram", v3_sources, "Frozen Phase-3.5 V3 baseline (reset-free RAM loader + scheduled backend)",
         "p35-ram-1d87c9ee66ac", ["P35_BLOCK_SM"]),
        ("V4-R", "ram_addr", [r_loader if x == "rtl/phase35/phase2_loader_ram.v" else x for x in v3_sources],
         "V3 + registered/bypass loader address path (R prototype, width-safe)",
         None, ["P35_BLOCK_SM"]),
        ("V4-H", "head", [h_backend if x == "rtl/phase35/p3_backend_sched.v" else x for x in v3_sources],
         "V3 + FIFO head register/mirror with bypass (H prototype, explicit 5-bit depth)",
         None, ["P35_BLOCK_SM"]),
        ("V4-RH", "joint", [r_loader if x == "rtl/phase35/phase2_loader_ram.v" else
                            h_backend if x == "rtl/phase35/p3_backend_sched.v" else x
                            for x in v3_sources],
         "V3 + R loader + H backend head register (joint candidate)",
         None, ["P35_BLOCK_SM"]),
    ]
    for ver, name, srcs, desc, fixed_build, tbdefs in specs:
        for rel in srcs:
            if not (ROOT / rel).exists():
                raise SystemExit(f"missing source {rel}")
        if sum(Path(x).name == "flash_attention_top.v" for x in srcs) != 1:
            raise SystemExit(f"{ver}: expected exactly one formal top")
        hashes = {rel: sha(ROOT / rel) for rel in srcs}
        if fixed_build:
            build_id = fixed_build
        else:
            h = hashlib.sha256()
            for rel in sorted(hashes):
                h.update(rel.encode())
                h.update(hashes[rel].encode())
            build_id = f"p36-{name}-{h.hexdigest()[:12]}"
        versions[ver] = {
            "version": ver, "name": name, "description": desc, "build_id": build_id,
            "formal_top": TOP, "formal_top_module": "flash_attention_top",
            "rtl_sources": srcs, "simulation_sources": srcs + ["official/code/rtl/simple_sram_8port.v"],
            "synthesis_sources": srcs, "tb_defines": tbdefs,
            "source_sha256": hashes, "official_tb": "official/code/tb/tb_flash_attention.v",
            "official_sram": "official/code/rtl/simple_sram_8port.v",
        }

    # Assertion of intended source-level diffs only.
    def diff(a, b):
        sa, sb = set(versions[a]["rtl_sources"]), set(versions[b]["rtl_sources"])
        return sorted(sa - sb), sorted(sb - sa)

    assert diff("V3", "V4-R") == (["rtl/phase35/phase2_loader_ram.v"], [r_loader])
    assert diff("V3", "V4-H") == (["rtl/phase35/p3_backend_sched.v"], [h_backend])
    d = diff("V3", "V4-RH")
    assert d == (sorted(["rtl/phase35/phase2_loader_ram.v", "rtl/phase35/p3_backend_sched.v"]), sorted([r_loader, h_backend]))
    assert diff("V4-R", "V4-RH") == (["rtl/phase35/p3_backend_sched.v"], [h_backend])
    assert diff("V4-H", "V4-RH") == (["rtl/phase35/phase2_loader_ram.v"], [r_loader])
    assert versions["V4-R"]["source_sha256"][r_loader] == versions["V4-RH"]["source_sha256"][r_loader]
    assert versions["V4-H"]["source_sha256"][h_backend] == versions["V4-RH"]["source_sha256"][h_backend]
    # All unchanged files must keep identical hashes across versions.
    for a in ("V3", "V4-R", "V4-H", "V4-RH"):
        for b in ("V3", "V4-R", "V4-H", "V4-RH"):
            for rel, h in versions[a]["source_sha256"].items():
                if rel in versions[b]["source_sha256"]:
                    assert versions[b]["source_sha256"][rel] == h, (a, b, rel)
    # Verify the frozen V3 manifest if available.
    p35 = ROOT.parent / "phase35" / "manifests" / "V3.json"
    if p35.exists():
        old = json.loads(p35.read_text(encoding="utf-8"))
        assert old["build_id"] == versions["V3"]["build_id"]
        assert old["rtl_sources"] == versions["V3"]["rtl_sources"]
        assert old["source_sha256"] == versions["V3"]["source_sha256"]

    outdir = ROOT / "manifests"
    outdir.mkdir(parents=True, exist_ok=True)
    for ver, man in versions.items():
        (outdir / f"{ver}.json").write_text(json.dumps(man, indent=2) + "\n",
                                             encoding="utf-8", newline="\n")
    (outdir / "index.json").write_text(json.dumps(
        {k: {"name": v["name"], "build_id": v["build_id"], "rtl_sources": v["rtl_sources"]}
         for k, v in versions.items()}, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("OK manifests: " + ", ".join(f"{k}={v['name']}({v['build_id']})" for k, v in versions.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
