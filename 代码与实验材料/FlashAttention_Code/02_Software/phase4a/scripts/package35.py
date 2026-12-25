#!/usr/bin/env python3
"""Build manifest.sha256 and the FlashAttention_Phase35_Review.zip archive."""
from __future__ import annotations

import argparse
import csv
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXCLUDE_DIR_NAMES = {"__pycache__", ".pytest_cache", ".Xil", "xsim.dir", ".cache", ".runs", "_build", ".ipynb_checkpoints"}
EXCLUDE_SUFFIXES = {".dcp", ".pyc", ".pyo", ".vvp", ".jou", ".pb", ".str", ".wdb", ".bit", ".ltx", ".log~"}
# Raw Vivado stdout/stderr logs are kept; only local/binary tool products and DCPs are excluded.
EXCLUDE_NAMES = {"vivado.jou", "vivado.str", "usage_statistics_webtalk.html", "usage_statistics_webtalk.xml",
                 "webtalk.jou", "webtalk.log", "xtask.log"}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def included_files():
    out = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        parts = set(rel.parts[:-1])
        if parts & EXCLUDE_DIR_NAMES:
            continue
        if p.suffix.lower() in EXCLUDE_SUFFIXES:
            continue
        if p.name in EXCLUDE_NAMES:
            continue
        if p.name in ("manifest.sha256",) or (p.parent == ROOT and p.suffix.lower() == ".zip"):
            continue
        out.append((rel.as_posix(), p))
    return out


def write_dcp_index():
    rows = []
    for root in (ROOT / "runs" / "physical", ROOT / "runs" / "physical_loader"):
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.dcp")):
            rows.append({
                "path": p.relative_to(ROOT).as_posix(),
                "size_bytes": p.stat().st_size,
                "sha256": sha256(p),
                "delivery": "local_only_excluded_from_zip",
            })
    out = ROOT / "reports" / "dcp_index.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "size_bytes", "sha256", "delivery"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out} rows={len(rows)}")
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=str(ROOT.parent / "FlashAttention_Phase35_Review.zip"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-dcp-index", action="store_true")
    args = ap.parse_args()
    if not (ROOT / "README.md").exists():
        raise SystemExit("README.md missing at archive root")
    if not args.no_dcp_index:
        write_dcp_index()
    files = included_files()
    total = sum(p.stat().st_size for _, p in files)
    print(f"files={len(files)} raw_bytes={total}")
    if args.dry_run:
        for rel, _ in files:
            print(rel)
        return 0
    manifest_lines = []
    for rel, p in files:
        manifest_lines.append(f"{sha256(p)}  {rel}")
    manifest = ROOT / "manifest.sha256"
    manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")
    # manifest itself is included in zip but not hashed in manifest.sha256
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
