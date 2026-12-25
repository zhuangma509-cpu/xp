#!/usr/bin/env python3
"""Build manifest.sha256 and the FlashAttention_Phase36_Review.zip archive."""
from __future__ import annotations

import argparse
import csv
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Keep the delivered layout clean: local handoff input, caches, tool temp builds,
# XSim/Vivado binary products and DCPs are not part of the formal archive.
EXCLUDE_TOP_DIRS = {"reference"}
EXCLUDE_DIR_NAMES = {"__pycache__", ".pytest_cache", ".Xil", "xsim.dir", ".cache", ".runs",
                     "_build", "_unit_vectors_tmp", ".ipynb_checkpoints", "xsim.dir"}
EXCLUDE_PREFIXES = ("runs/_build", "runs/extra36/tmp_", "runs/negative36/tmp_")
EXCLUDE_SUFFIXES = {".dcp", ".pyc", ".pyo", ".vvp", ".vo", ".jou", ".pb", ".str", ".wdb",
                    ".bit", ".ltx", ".log~", ".vcd.gz"}
EXCLUDE_NAMES = {"vivado.jou", "vivado.str", "usage_statistics_webtalk.html",
                 "usage_statistics_webtalk.xml", "webtalk.jou", "webtalk.log",
                 "xtask.log", "doctor36_vivado.log", "xelab.log", "xsim.log",
                 "xvlog.log"}
EXCLUDE_TOP_FILES_PREFIX = ("docs/handoff_",)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def is_excluded(rel: Path) -> bool:
    posix = rel.as_posix()
    if rel.parts and rel.parts[0] in EXCLUDE_TOP_DIRS:
        return True
    if any(posix.startswith(p) for p in EXCLUDE_PREFIXES):
        return True
    if any(posix.startswith(p) for p in EXCLUDE_TOP_FILES_PREFIX):
        return True
    if set(rel.parts[:-1]) & EXCLUDE_DIR_NAMES:
        return True
    return False


def included_files():
    out = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if is_excluded(rel):
            continue
        if p.suffix.lower() in EXCLUDE_SUFFIXES:
            continue
        if p.name in EXCLUDE_NAMES:
            continue
        if p.name == "manifest.sha256" or (p.parent == ROOT and p.suffix.lower() == ".zip"):
            continue
        # Nested archives must never be packaged.
        if p.suffix.lower() == ".zip":
            continue
        out.append((rel.as_posix(), p))
    return out


def write_dcp_index(force: bool = False):
    rows = []
    phys = ROOT / "runs" / "physical"
    if phys.exists():
        for p in sorted(phys.rglob("*.dcp")):
            rel = p.relative_to(ROOT).as_posix()
            parts = p.relative_to(phys).parts
            exp = parts[0] if len(parts) > 1 else ""
            stage = p.stem
            rows.append({
                "config_id": exp,
                "stage": stage,
                "path": rel,
                "size_bytes": p.stat().st_size,
                "sha256": sha256(p),
                "delivery": "local_only_excluded_from_zip",
            })
    out = ROOT / "reports" / "dcp_index.csv"
    if rows or force or not out.exists():
        if not rows and out.exists() and not force:
            print(f"dcp_index preserved (no local DCPs found): {out}")
            return 0
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["config_id", "stage", "path", "size_bytes", "sha256", "delivery"])
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {out} rows={len(rows)}")
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=str(ROOT.parent / "FlashAttention_Phase36_Review.zip"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-dcp-index", action="store_true")
    ap.add_argument("--force-dcp-index", action="store_true")
    args = ap.parse_args()
    if not (ROOT / "README.md").exists():
        raise SystemExit("README.md missing at archive root")
    if not args.no_dcp_index:
        write_dcp_index(force=args.force_dcp_index)
    files = included_files()
    total = sum(p.stat().st_size for _, p in files)
    print(f"files={len(files)} raw_bytes={total}")
    if args.dry_run:
        for rel, _ in files:
            print(rel)
        return 0
    manifest_lines = [f"{sha256(p)}  {rel}" for rel, p in files]
    manifest = ROOT / "manifest.sha256"
    manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel, p in files:
            zf.write(p, rel)
        zf.write(manifest, "manifest.sha256")
    print(f"wrote zip={out} entries={len(files)+1} size_bytes={out.stat().st_size}")
    print(f"zip_sha256={sha256(out)}")


if __name__ == "__main__":
    main()
