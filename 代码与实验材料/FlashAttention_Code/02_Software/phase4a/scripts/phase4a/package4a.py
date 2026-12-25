#!/usr/bin/env python3
"""Build and review the Phase 4A delivery manifest and zip archive."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C

ROOT = C.ROOT
MANIFEST_NAME = "manifest.sha256"
EXCLUDED_DIRS = {"__pycache__", ".git", ".Xil", "xsim.dir"}
EXCLUDED_EXTS = {".pyc", ".pyo", ".vvp", ".pb", ".jou", ".zip", ".dcp", ".bit",
                 ".pdf", ".vcd", ".fsdb", ".tmp", ".bak"}
EXCLUDED_PREFIXES = (
    "runs/phase4a/cli_logs/",
    "runs/phase4a/joint/_compile/",
)


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _excluded(rel: str, p: Path) -> bool:
    parts = rel.split("/")
    if any(part in EXCLUDED_DIRS for part in parts[:-1]):
        return True
    if p.suffix.lower() in EXCLUDED_EXTS:
        return True
    if any(rel.startswith(pref) for pref in EXCLUDED_PREFIXES):
        return True
    if rel == MANIFEST_NAME:
        return True
    if p.name.endswith("~"):
        return True
    return False


def collect_files(root: Path = ROOT) -> list[tuple[str, Path]]:
    out = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if _excluded(rel, p):
            continue
        out.append((rel, p))
    out.sort(key=lambda x: x[0])
    return out


def all_disk_files(root: Path = ROOT) -> list[tuple[str, Path]]:
    out = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel == MANIFEST_NAME:
            continue
        out.append((rel, p))
    out.sort(key=lambda x: x[0])
    return out


def write_manifest(root: Path = ROOT) -> tuple[Path, int]:
    files = collect_files(root)
    lines = [f"{_sha_file(p)}  {rel}" for rel, p in files]
    mp = root / MANIFEST_NAME
    mp.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return mp, len(lines)


def make_zip(out: Path, root: Path = ROOT) -> dict:
    out = Path(out).resolve()
    if root.resolve() in out.parents:
        raise SystemExit(f"refusing to write archive inside package root: {out}")
    files = collect_files(root)
    mp = root / MANIFEST_NAME
    if not mp.is_file():
        raise SystemExit("manifest.sha256 missing; run pack first")
    out.parent.mkdir(parents=True, exist_ok=True)
    entries = [rel for rel, _ in files] + [MANIFEST_NAME]
    if len(entries) != len(set(entries)):
        raise SystemExit("duplicate entry names while collecting package files")
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel, p in files:
            zf.write(p, rel)
        zf.write(mp, MANIFEST_NAME)
    return {"zip": out.as_posix(), "entries": len(entries), "sha256": _sha_file(out),
            "size_bytes": out.stat().st_size}


def review(root: Path = ROOT, zpath: Path | None = None) -> dict:
    res = {"ok": True, "errors": []}
    mp = root / MANIFEST_NAME
    if not mp.is_file():
        res["ok"] = False
        res["errors"].append("missing manifest.sha256")
        return res
    manifest = {}
    dup_manifest = []
    for ln in mp.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        if len(ln) < 67 or ln[64:66] != "  ":
            res["ok"] = False
            res["errors"].append(f"bad manifest line: {ln!r}")
            continue
        h, rel = ln[:64], ln[66:]
        if rel in manifest:
            dup_manifest.append(rel)
        manifest[rel] = h
    if dup_manifest:
        res["ok"] = False
        res["errors"].append(f"duplicate manifest entries: {dup_manifest[:5]}")
    files = collect_files(root)
    cur_all = {rel: p for rel, p in all_disk_files(root)}
    cur = {rel: p for rel, p in files}
    missing = sorted(set(manifest) - set(cur_all))
    extra = sorted(set(cur_all) - set(manifest))
    bad_hash = []
    for rel in sorted(set(manifest) & set(cur_all)):
        if _sha_file(cur_all[rel]) != manifest[rel]:
            bad_hash.append(rel)
    bad_path = [rel for rel in list(manifest) + list(cur_all)
                if rel.startswith("/") or "\\" in rel or rel.startswith("../")
                or ":" in rel or any(part == ".." for part in rel.split("/"))]
    forbidden = []
    for rel, p in all_disk_files(root):
        if _excluded(rel, p) or p.suffix.lower() in EXCLUDED_EXTS or any(
                part in EXCLUDED_DIRS for part in rel.split("/")[:-1]):
            if rel not in manifest:
                forbidden.append(rel)
    res.update({
        "manifest_entries": len(manifest),
        "files_on_disk": len(cur_all),
        "missing": missing[:20], "missing_count": len(missing),
        "extra": extra[:20], "extra_count": len(extra),
        "bad_hash": bad_hash[:20], "bad_hash_count": len(bad_hash),
        "bad_relative_paths": bad_path[:10],
        "forbidden_files": forbidden[:10],
    })
    if missing or extra or bad_hash or bad_path or forbidden or dup_manifest:
        res["ok"] = False
        if missing:
            res["errors"].append(f"{len(missing)} manifest files missing")
        if extra:
            res["errors"].append(f"{len(extra)} files not in manifest")
        if bad_hash:
            res["errors"].append(f"{len(bad_hash)} hash mismatches")
        if bad_path:
            res["errors"].append("non-relative or unsafe paths")
        if forbidden:
            res["errors"].append("forbidden artifacts present")
    if zpath is not None:
        zp = Path(zpath)
        if not zp.is_file():
            res["ok"] = False
            res["errors"].append(f"zip missing: {zp}")
            return res
        with zipfile.ZipFile(zp) as zf:
            names = zf.namelist()
            dup = sorted({n for n in names if names.count(n) > 1})
            unsafe = [n for n in names if n.startswith("/") or "\\" in n or ":" in n
                      or any(part == ".." for part in n.split("/"))]
            forbidden_zip = [n for n in names if Path(n).suffix.lower() in EXCLUDED_EXTS
                             or any(part in EXCLUDED_DIRS for part in n.split("/")[:-1])]
            expected = set(manifest) | {MANIFEST_NAME}
            missing_z = sorted(expected - set(names))
            extra_z = sorted(set(names) - expected)
            zmatch = {}
            arch_bad = []
            try:
                for n in names:
                    data = zf.read(n)
                    if n == MANIFEST_NAME:
                        if data != mp.read_bytes():
                            arch_bad.append(n)
                    else:
                        zmatch[n] = _sha_bytes(data)
            except Exception as exc:  # pragma: no cover
                arch_bad.append(f"read_error:{exc}")
            mismatch_z = sorted(n for n in set(zmatch) & set(manifest) if zmatch[n] != manifest[n])
            bad_crc = zf.testzip()
            zres = {
                "zip": zp.as_posix(),
                "sha256": _sha_file(zp),
                "size_bytes": zp.stat().st_size,
                "entries": len(names),
                "duplicate_entries": dup[:10],
                "unsafe_paths": unsafe[:10],
                "forbidden_entries": forbidden_zip[:10],
                "missing_vs_manifest": missing_z[:10],
                "extra_vs_manifest": extra_z[:10],
                "hash_mismatch_vs_manifest": mismatch_z[:10],
                "bad_crc": bad_crc,
                "manifest_mismatch": arch_bad[:10],
            }
            res["zip_check"] = zres
            if (dup or unsafe or forbidden_zip or missing_z or extra_z or mismatch_z
                    or bad_crc is not None or arch_bad):
                res["ok"] = False
                res["errors"].append("zip archive check failed")
    res["errors"] = res["errors"]
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Phase 4A pack/review helper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("manifest")
    p.add_argument("--root", default=str(ROOT))
    p = sub.add_parser("pack")
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--out", required=True)
    p = sub.add_parser("review")
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--zip", default=None)
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if a.cmd == "manifest":
        mp, n = write_manifest(root)
        print(json.dumps({"manifest": mp.as_posix(), "entries": n}, ensure_ascii=False))
        return 0
    if a.cmd == "pack":
        mp, n = write_manifest(root)
        info = make_zip(Path(a.out), root)
        info["manifest_entries"] = n
        info["manifest_sha256"] = _sha_file(mp)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "review":
        res = review(root, Path(a.zip) if a.zip else None)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
