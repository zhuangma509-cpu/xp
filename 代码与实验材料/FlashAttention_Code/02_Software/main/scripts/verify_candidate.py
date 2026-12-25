#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify submission_candidate closure: frozen RTL identity, synth/sim separation, ROMs, Golden, hygiene."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

CAND_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_INPUT_SHA = {
    "official/code/build/q.mem": "e2e346d7044582d985779b4f8ac30ee5cfc8680f14a213995777d8ab8bbd3690",
    "official/code/build/k.mem": "992a8868644dc9ccd2a70f33a77c481b091b12bc56fbebf1fe28a7ccc73b82a2",
    "official/code/build/v.mem": "60f98052ed20ee6652e8a5f93dc3b54f9c8210a7734e77ac1ebf0e13d7dfdc00",
}
EXPECTED_GOLDEN_SHA = {
    "lut": "559169f86fbb3b4f6ff977231b20145716bcd995025bf6007d0d3b4fb72fa9b0",
    "base2": "db5c60d068ab17aa8299c2e59da7cd29f0ab9d464c097bf65d38765d35cca3d3",
}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sha256_mem_u16_be(p: Path) -> str:
    words = [int(x, 16) for x in p.read_text(encoding="utf-8").split()]
    return hashlib.sha256(b"".join(w.to_bytes(2, "big") for w in words)).hexdigest()


def main() -> int:
    errors = []

    # 1. Frozen V4-RH manifest identity
    m = json.loads((CAND_ROOT / "manifests" / "V4-RH.json").read_text(encoding="utf-8"))
    if m.get("version") != "V4-RH" or m.get("build_id") != "p36-joint-590ef4d17082":
        errors.append("V4-RH manifest version/build_id mismatch")
    if len(m["synthesis_sources"]) != 16:
        errors.append(f"Expected 16 synthesis sources, got {len(m['synthesis_sources'])}")

    for rel, exp in m["source_sha256"].items():
        fp = CAND_ROOT / rel
        if not fp.is_file():
            errors.append(f"Missing frozen RTL: {rel}")
        elif sha256_file(fp) != exp:
            errors.append(f"Frozen RTL SHA mismatch: {rel}")

    # 2. Synthesis vs simulation filelist separation & forbidden-role check
    synth_f = [ln.strip() for ln in (CAND_ROOT / "filelist_synth.f").read_text(encoding="utf-8").splitlines() if ln.strip()]
    sim_f = [ln.strip() for ln in (CAND_ROOT / "filelist_sim.f").read_text(encoding="utf-8").splitlines() if ln.strip()]
    if synth_f != m["synthesis_sources"]:
        errors.append("filelist_synth.f != frozen V4-RH synthesis_sources")
    if sim_f != list(m["simulation_sources"]) + [m["official_tb"]]:
        errors.append("filelist_sim.f != frozen V4-RH simulation_sources + official_tb")

    forbidden_tokens = ("fp8", "tile", "k_mid", "k_direct", "xor", "smoke", "tb_", "simple_sram", "thin_top", "wrapper")
    seen_mods = {}
    for rel in synth_f:
        low = rel.lower()
        if any(tok in low for tok in forbidden_tokens):
            errors.append(f"Forbidden file in synth sources: {rel}")
        txt = (CAND_ROOT / rel).read_text(encoding="utf-8", errors="replace")
        for mod in re.findall(r"^\s*module\s+([A-Za-z_][A-Za-z0-9_]*)", txt, re.M):
            if mod in seen_mods:
                errors.append(f"Duplicate module {mod} in {seen_mods[mod]} and {rel}")
            seen_mods[mod] = rel

    # 3. ROM manifest verification
    rm = json.loads((CAND_ROOT / "rtl" / "phase2" / "rom_manifest.json").read_text(encoding="utf-8"))
    for name in ("lut", "base2"):
        got = sha256_mem_u16_be(CAND_ROOT / "rtl" / "phase2" / f"rom_{name}.hex")
        if got != rm[name]["sha256_be_u16"]:
            errors.append(f"ROM {name} SHA mismatch: {got} != {rm[name]['sha256_be_u16']}")

    # 4. Official inputs + independent Golden determinism
    for rel, exp in EXPECTED_INPUT_SHA.items():
        got = sha256_mem_u16_be(CAND_ROOT / rel)
        if got != exp:
            errors.append(f"Official input {rel} digest mismatch: {got} != {exp}")

    ref_py = CAND_ROOT / "model" / "phase3" / "reference.py"
    with tempfile.TemporaryDirectory(prefix="fa_cand_gold_") as td:
        for mode, exp_sha in EXPECTED_GOLDEN_SHA.items():
            rep = Path(td) / f"{mode}.json"
            p = subprocess.run([
                sys.executable, "-B", str(ref_py),
                "--q", str(CAND_ROOT / "official" / "code" / "build" / "q.mem"),
                "--k", str(CAND_ROOT / "official" / "code" / "build" / "k.mem"),
                "--v", str(CAND_ROOT / "official" / "code" / "build" / "v.mem"),
                "--mode", mode,
                "--report", str(rep),
            ], cwd=str(CAND_ROOT), capture_output=True, text=True)
            if p.returncode != 0:
                errors.append(f"Golden {mode} failed rc={p.returncode}")
            else:
                got = json.loads(rep.read_text(encoding="utf-8"))["out_sha256"]
                if got != exp_sha:
                    errors.append(f"Golden {mode} SHA mismatch: {got} != {exp_sha}")

    # 5. Hygiene: no compiled artifacts, licenses, credentials, or personal paths
    bad_ext = {".vvp", ".dcp", ".bit", ".pyc", ".pyo", ".lic", ".key", ".pem"}
    leak_pat = re.compile(
        r"([A-Za-z]:[\\/]" + "Users" + r"[\\/]|/mnt/[a-z]/" + "Users" + r"/|BEGIN " + "PRIVATE KEY" + r"|AI" + "za[0-9A-Za-z_-]{20}|sk-" + r"[A-Za-z0-9]{20,})",
        re.I,
    )
    for p in CAND_ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(CAND_ROOT).as_posix()
        if p.suffix.lower() in bad_ext or "__pycache__" in p.parts:
            errors.append(f"Forbidden binary/cache artifact: {rel}")
        if p.suffix.lower() in {".v", ".sv", ".py", ".md", ".f", ".json", ".txt", ".hex", ".mem"}:
            txt = p.read_text(encoding="utf-8", errors="replace")
            if leak_pat.search(txt):
                errors.append(f"Potential personal path or secret in: {rel}")

    summary = {
        "status": "PASS" if not errors else "FAIL",
        "version": m.get("version"),
        "build_id": m.get("build_id"),
        "synth_sources_count": len(synth_f),
        "sim_sources_count": len(sim_f),
        "unique_synth_modules": len(seen_mods),
        "errors": errors,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
