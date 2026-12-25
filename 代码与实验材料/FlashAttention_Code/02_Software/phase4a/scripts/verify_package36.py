#!/usr/bin/env python3
"""Clean-extract verification for the final Phase-3.6 package B."""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_zip(zp: Path):
    issues = []
    with zipfile.ZipFile(zp) as zf:
        names = zf.namelist()
        dup = [n for n, c in Counter(names).items() if c > 1]
        if dup:
            issues.append(f"duplicate entries: {dup[:10]}")
        for n in names:
            if n.startswith("/") or "\\" in n or ".." in Path(n).parts:
                issues.append(f"unsafe path: {n}")
            if n.lower().endswith(".zip"):
                issues.append(f"nested zip: {n}")
            if n.lower().endswith((".dcp", ".bit", ".ltx", ".pdf", ".vvp", ".wdb", ".jou", ".str")):
                issues.append(f"forbidden suffix: {n}")
            if n.startswith(("reference/", "docs/handoff_")) or "__pycache__" in Path(n).parts:
                issues.append(f"forbidden entry: {n}")
        if "manifest.sha256" not in names:
            issues.append("manifest.sha256 missing")
        else:
            manifest = {}
            for ln in zf.read("manifest.sha256").decode("utf-8").splitlines():
                if not ln.strip():
                    continue
                h, rel = ln.split("  ", 1)
                manifest[rel] = h
            listed = set(manifest) | {"manifest.sha256"}
            if listed != set(names):
                issues.append(f"manifest/zip name mismatch only_manifest={sorted(listed - set(names))[:5]} only_zip={sorted(set(names) - listed)[:5]}")
            bad = 0
            for rel, want in manifest.items():
                if rel not in names:
                    continue
                got = sha_bytes(zf.read(rel))
                if got != want:
                    bad += 1
                    if bad <= 5:
                        issues.append(f"hash mismatch {rel}")
            if bad:
                issues.append(f"total hash mismatches={bad}")
            for must in ("runs/smoke35/smoke35_record.json", "runs/smoke36/smoke36_record.json",
                         "reports/physical36.csv", "reports/run_index.csv", "reports/dcp_index.csv",
                         "reports/phase36_matrix.csv", "reports/extra36.csv", "reports/diff36.csv", "reports/staged_hashes36.csv",
                         "README.md", "reports/review.md"):
                if must not in manifest:
                    issues.append(f"required file not in manifest: {must}")
            # Non-empty raw smoke logs.
            s35 = [n for n in names if n.startswith("runs/smoke35/") and n.endswith((".log", ".jsonl", ".md"))]
            s36 = [n for n in names if n.startswith("runs/smoke36/") and n.endswith((".log", ".json", ".md"))]
            s35_req = [n for n in s35 if "stderr" not in Path(n).name.lower()]
            s36_req = [n for n in s36 if "stderr" not in Path(n).name.lower()]
            if len(s35_req) < 8 or any(not zf.read(n).strip() for n in s35_req):
                issues.append(f"smoke35 raw logs missing/empty total={len(s35)} req={len(s35_req)}")
            if len(s36_req) < 8 or any(not zf.read(n).strip() for n in s36_req):
                bad36 = [n for n in s36_req if not zf.read(n).strip()]
                issues.append(f"smoke36 raw logs missing/empty total={len(s36)} req={len(s36_req)} empty={bad36[:5]}")
            # DCP index must be non-empty even though DCPs are excluded.
            dcp_idx = zf.read("reports/dcp_index.csv").decode("utf-8").splitlines()
            if len(dcp_idx) < 2:
                issues.append("dcp_index.csv is empty")
    return issues, names


def verify_tree(root: Path, zip_name: str, run_compare: bool, run_check: bool):
    issues = []
    manifest = {}
    mp = root / "manifest.sha256"
    for ln in mp.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            h, rel = ln.split("  ", 1)
            manifest[rel] = h
    actual_files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} - {"manifest.sha256"}
    if set(manifest) != actual_files:
        issues.append(f"tree manifest mismatch only_manifest={sorted(set(manifest)-actual_files)[:5]} only_tree={sorted(actual_files-set(manifest))[:5]}")
    bad = 0
    for rel, want in manifest.items():
        p = root / rel
        if not p.exists():
            issues.append(f"missing file {rel}")
            continue
        if sha_file(p) != want:
            bad += 1
            if bad <= 5:
                issues.append(f"tree hash mismatch {rel}")
    if bad:
        issues.append(f"tree total hash mismatches={bad}")
    # smoke35/36 raw logs from the extracted tree.
    s35 = [p for p in (root / "runs" / "smoke35").rglob("*") if p.is_file() and p.suffix in (".log", ".jsonl", ".md")]
    s36 = [p for p in (root / "runs" / "smoke36").rglob("*") if p.is_file() and p.suffix in (".log", ".json", ".md")]
    s35_req = [p for p in s35 if "stderr" not in p.name.lower()]
    s36_req = [p for p in s36 if "stderr" not in p.name.lower()]
    if len(s35_req) < 8 or any(p.stat().st_size == 0 for p in s35_req):
        issues.append("extracted smoke35 logs missing/empty")
    if len(s36_req) < 8 or any(p.stat().st_size == 0 for p in s36_req):
        issues.append("extracted smoke36 logs missing/empty")
    else:
        recp = root / "runs" / "smoke36" / "smoke36_record.json"
        if recp.exists():
            import json
            rec = json.loads(recp.read_text(encoding="utf-8"))
            if not rec.get("all_pass"):
                issues.append("smoke36_record all_pass is not true")
        else:
            issues.append("smoke36_record.json missing")
    # Checker.
    if run_check:
        r = subprocess.run([sys.executable, str(root / "qa36" / "check36.py"), str(root)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(f"[verify_package] check36 rc={r.returncode} :: {(r.stdout + r.stderr).strip().splitlines()[-1:]}")
        if r.returncode != 0:
            issues.append(f"check36 failed rc={r.returncode}: {(r.stdout + r.stderr)[-400:]}")
    # Re-run all 12 compare36.py pairs from the extracted evidence.
    if run_compare:
        rows = list(csv.DictReader((root / "reports" / "diff36.csv").open(encoding="utf-8-sig")))
        if len(rows) != 12:
            issues.append(f"diff36.csv rows={len(rows)} expected 12")
        for row in rows:
            pid = row["pair_id"]
            limit = row["cycle_limit"]
            pair = root / "runs" / "diff36" / "pairs" / pid
            cmd = [sys.executable, str(root / "qa36" / "compare36.py"),
                   str(pair / "ref"), str(pair / "cand"), str(limit)]
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            ok = r.returncode == 0 and "OK bus" in r.stdout and "OK events" in r.stdout
            print(f"[verify_package] compare36 {pid} limit={limit} rc={r.returncode} ok={ok}")
            if not ok:
                issues.append(f"compare36 {pid} failed rc={r.returncode}: {(r.stdout + r.stderr)[-200:]}")
    # Physical CSV vs raw reports spot check on every route row.
    pr = root / "reports" / "physical36.csv"
    phys_rows = list(csv.DictReader(pr.open(encoding="utf-8-sig")))
    header = (root / "qa36" / "physical_header.csv").read_text(encoding="utf-8").strip().splitlines()[0].split(",")
    if list(phys_rows[0].keys()) != header:
        issues.append("physical36.csv header differs from qa36/physical_header.csv")
    route_rows = [r for r in phys_rows if r.get("stage") == "route" and r.get("status", "").startswith("COMPLETED")]
    main_expected = {
        "V3_lut_10ns", "V3_base2_10ns", "V4-R_lut_10ns", "V4-H_lut_10ns", "V4-RH_lut_10ns",
        "V3_lut_15ns", "V3_base2_20ns", "V4-RH_base2_10ns", "V4-RH_lut_15ns", "V4-RH_base2_20ns",
    }
    present_main = {Path(r.get("run_path", "")).name for r in route_rows} & main_expected
    if present_main != main_expected:
        issues.append(f"physical main route rows missing: {sorted(main_expected - present_main)}")
    checked = 0
    for r in route_rows:
        rd = root / r["run_path"]
        rt = (rd / "route_timing.rpt").read_text(encoding="utf-8", errors="replace")
        rs = (rd / "route_status.rpt").read_text(encoding="utf-8", errors="replace") if (rd / "route_status.rpt").exists() else ""
        ut = (rd / "route_util.rpt").read_text(encoding="utf-8", errors="replace") if (rd / "route_util.rpt").exists() else ""
        # Parse overall design timing summary first numeric row.
        nums = None
        in_blk = False
        for ln in rt.splitlines():
            if "Design Timing Summary" in ln:
                in_blk = True
                continue
            if in_blk:
                if "Timing constraints are" in ln or "Clock Summary" in ln:
                    break
                toks = ln.split()
                if len(toks) >= 8 and re.fullmatch(r"-?\d+(?:\.\d+)?", toks[0]) and re.fullmatch(r"-?\d+(?:\.\d+)?", toks[1]):
                    nums = toks
                    break
        if not nums:
            issues.append(f"{r.get('run_path')} route timing summary missing")
            continue
        wns_csv = float(r["wns_ns"]) if r["wns_ns"] else None
        tns_csv = float(r["tns_ns"]) if r["tns_ns"] else None
        if abs(float(nums[0]) - wns_csv) > 1e-6 or abs(float(nums[1]) - tns_csv) > 1e-6:
            issues.append(f"{r.get('run_path')} timing mismatch csv=({wns_csv},{tns_csv}) raw=({nums[0]},{nums[1]})")
        m_err = re.search(r"# of nets with routing errors[.\s]*:\s*(\d+)", rs)
        if m_err and m_err.group(1) != "0":
            issues.append(f"{r.get('run_path')} routing errors raw={m_err.group(1)}")
        m_lut = re.search(r"^\|\s*Slice LUTs\s*\|\s*(\d+)\s*\|", ut, re.M)
        m_ff = re.search(r"^\|\s*Slice Registers\s*\|\s*(\d+)\s*\|", ut, re.M)
        if m_lut and r["lut"] and int(r["lut"]) != int(m_lut.group(1)):
            issues.append(f"{r.get('run_path')} LUT csv={r['lut']} raw={m_lut.group(1)}")
        if m_ff and r["ff"] and int(r["ff"]) != int(m_ff.group(1)):
            issues.append(f"{r.get('run_path')} FF csv={r['ff']} raw={m_ff.group(1)}")
        sh = rd / "staged_hashes.txt"
        if not sh.exists():
            issues.append(f"{r.get('run_path')} staged_hashes.txt missing")
        else:
            stxt = sh.read_text(encoding="utf-8", errors="replace")
            if "result=PASS" not in stxt or "mismatches=0" not in stxt:
                issues.append(f"{r.get('run_path')} staged_hashes.txt not PASS")
            for ln in stxt.splitlines():
                if not ln or ln.startswith("#"):
                    continue
                parts = ln.split("	")
                if len(parts) != 5 or parts[4] != "MATCH" or parts[1] != parts[2] or parts[1] != parts[3]:
                    issues.append(f"{r.get('run_path')} bad staged hash row: {ln[:100]}")
                    break
        checked += 1
    print(f"[verify_package] physical route rows checked against raw reports={checked} (main={len(present_main)}/10)")
    return issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--zip", dest="zip_path", default=None)
    ap.add_argument("--skip-check36", action="store_true")
    ap.add_argument("--skip-compare", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    issues = []
    if args.zip_path:
        zi, names = verify_zip(Path(args.zip_path))
        print(f"[verify_package] zip={args.zip_path} entries={len(names)} issues={len(zi)}")
        issues += zi
    issues += verify_tree(root, args.zip_path or "", not args.skip_compare, not args.skip_check36)
    if issues:
        print("RESULT=FAIL")
        for x in issues[:80]:
            print("ISSUE", x)
        return 1
    print("RESULT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
