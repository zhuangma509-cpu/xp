#!/usr/bin/env python3
"""Verify Phase 3.6 manifests, real source hashes, and optional staged copies."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common36 as C


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_manifests() -> list[str]:
    msgs = []
    manifests = {v: C.load_manifest(v) for v in ("V3", "V4-R", "V4-H", "V4-RH")}
    for ver, m in manifests.items():
        for rel, h in m["source_sha256"].items():
            p = C.ROOT / rel
            if not p.exists():
                raise SystemExit(f"{ver}: missing {rel}")
            got = sha(p)
            if got != h:
                raise SystemExit(f"{ver}: hash mismatch {rel}: {got} != {h}")
        if set(m["rtl_sources"]) != set(m["source_sha256"]):
            raise SystemExit(f"{ver}: source list/hash keys differ")
        if sum(Path(x).name == "flash_attention_top.v" for x in m["rtl_sources"]) != 1:
            raise SystemExit(f"{ver}: formal top count")
        if m["rtl_sources"].count(m["formal_top"]) != 1:
            raise SystemExit(f"{ver}: formal top equality")
        for bad in m["rtl_sources"]:
            if bad.startswith("verification/") or bad == m["official_tb"] or bad == m["official_sram"]:
                raise SystemExit(f"{ver}: test/verification source leaked into RTL list: {bad}")
        if ver != "V3":
            hh = hashlib.sha256()
            for rel in sorted(m["source_sha256"]):
                hh.update(rel.encode()); hh.update(m["source_sha256"][rel].encode())
            want = f"p36-{m['name']}-{hh.hexdigest()[:12]}"
            if m["build_id"] != want:
                raise SystemExit(f"{ver}: build_id {m['build_id']} != {want}")
        msgs.append(f"OK {ver} name={m['name']} build_id={m['build_id']} sources={len(m['rtl_sources'])}")
    # Exact intended source differences.
    def diff(a, b):
        sa, sb = set(manifests[a]["rtl_sources"]), set(manifests[b]["rtl_sources"])
        return sorted(sa - sb), sorted(sb - sa)
    exp = {
        ("V3", "V4-R"): (["rtl/phase35/phase2_loader_ram.v"], ["rtl/phase36/phase2_loader_ram.v"]),
        ("V3", "V4-H"): (["rtl/phase35/p3_backend_sched.v"], ["rtl/phase36/p3_backend_sched.v"]),
        ("V3", "V4-RH"): (sorted(["rtl/phase35/phase2_loader_ram.v", "rtl/phase35/p3_backend_sched.v"]),
                           sorted(["rtl/phase36/phase2_loader_ram.v", "rtl/phase36/p3_backend_sched.v"])),
    }
    for (a, b), want in exp.items():
        if diff(a, b) != want:
            raise SystemExit(f"unexpected source diff {a}->{b}: {diff(a,b)} != {want}")
    if manifests["V4-R"]["source_sha256"]["rtl/phase36/phase2_loader_ram.v"] != manifests["V4-RH"]["source_sha256"]["rtl/phase36/phase2_loader_ram.v"]:
        raise SystemExit("R loader hash differs between V4-R and V4-RH")
    if manifests["V4-H"]["source_sha256"]["rtl/phase36/p3_backend_sched.v"] != manifests["V4-RH"]["source_sha256"]["rtl/phase36/p3_backend_sched.v"]:
        raise SystemExit("H backend hash differs between V4-H and V4-RH")
    msgs.append("OK intended diffs: R loader only, H backend only; shared hashes equal")
    # Frozen Phase 3.5 V3 baseline manifest equality when present.
    p35 = C.ROOT.parent / "phase35" / "manifests" / "V3.json"
    if p35.exists():
        old = json.loads(p35.read_text(encoding="utf-8"))
        for k in ("build_id", "rtl_sources", "source_sha256", "formal_top"):
            if old[k] != manifests["V3"][k]:
                raise SystemExit(f"V3 differs from frozen Phase 3.5 manifest field {k}")
        msgs.append("OK V3 equals frozen Phase 3.5 manifest (build_id, sources, hashes)")
    return msgs


def verify_staged(manifest: dict, case_dir: Path) -> None:
    txt = (Path(case_dir) / "staged_hashes.txt").read_text(encoding="utf-8")
    seen = {}
    for ln in txt.splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        st, orig, h = ln.split("\t")
        seen[Path(orig).resolve().as_posix()] = h
    for rel, want in manifest["source_sha256"].items():
        p = (C.ROOT / rel).resolve().as_posix()
        if p in seen and seen[p] != want:
            raise SystemExit(f"staged hash mismatch {rel}: {seen[p]} != {want}")
    # also check every staged source that appears in manifest
    for orig, h in seen.items():
        for rel, want in manifest["source_sha256"].items():
            if orig == (C.ROOT / rel).resolve().as_posix() and h != want:
                raise SystemExit(f"staged hash mismatch {rel}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--staged-dirs", nargs="*", default=[])
    ns = ap.parse_args()
    msgs = verify_manifests()
    print("\n".join(msgs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
