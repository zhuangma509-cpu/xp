#!/usr/bin/env python3
"""Verify every physical run's short-path src/ copy against its manifest hashes."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import common36 as C  # noqa: E402


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    phys = C.ROOT / "runs" / "physical"
    rows = []
    bad = 0
    for d in sorted(phys.iterdir()):
        ri = d / "run_info.json"
        if not d.is_dir() or not ri.exists():
            continue
        info = json.loads(ri.read_text(encoding="utf-8"))
        if info.get("top") != "flash_attention_top":
            continue
        man = C.load_manifest(info["version"])
        workdir = Path(info["short_workdir"])
        src = workdir / "src"
        lines = ["# source_rel\tmanifest_sha256\tstaged_sha256\trun_info_sha256\tmatch"]
        mism = []
        for rel in man["rtl_sources"]:
            want_m = man["source_sha256"][rel]
            want_r = info.get("source_sha256", {}).get(rel)
            p = src / rel
            if not p.exists():
                got = "MISSING"
                ok = False
            else:
                got = sha(p)
                ok = got == want_m and got == want_r
            if not ok:
                mism.append(rel)
            lines.append(f"{rel}\t{want_m}\t{got}\t{want_r or 'MISSING'}\t{'MATCH' if ok else 'MISMATCH'}")
        extra = sorted(str(p.relative_to(src)).replace("\\", "/") for p in src.rglob("*")
                       if p.is_file() and str(p.relative_to(src)).replace("\\", "/") not in man["rtl_sources"])
        if extra:
            mism.extend(f"extra:{x}" for x in extra)
            lines.append("# extra staged files: " + ";".join(extra))
        lines.append(f"# build_id={man['build_id']} checked={len(man['rtl_sources'])} "
                     f"mismatches={len(mism)} result={'PASS' if not mism else 'FAIL'}")
        (d / "staged_hashes.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok = not mism
        bad += 0 if ok else 1
        rows.append({
            "config_id": d.name,
            "version": info["version"],
            "build_id": man["build_id"],
            "strategy": info.get("strategy", "default"),
            "period_ns": info.get("period_ns"),
            "workdir": str(workdir),
            "files_checked": len(man["rtl_sources"]),
            "extra_files": len(extra),
            "mismatch_count": len(mism),
            "result": "PASS" if ok else "FAIL",
            "staged_hashes_txt": f"runs/physical/{d.name}/staged_hashes.txt",
        })
        print(f"{'PASS' if ok else 'FAIL'} {d.name} checked={len(man['rtl_sources'])} mism={mism}", flush=True)
    out = ROOT / "reports" / "staged_hashes36.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["config_id"])
        w.writeheader()
        w.writerows(rows)
    print(f"runs={len(rows)} fail={bad} -> {out.relative_to(ROOT)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
