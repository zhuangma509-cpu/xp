#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Phase 6 verifier (gates H0..H6). Read-only inside package."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def req(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def verify_manifest(root: Path) -> int:
    man = root / "manifest.sha256"
    req(man.is_file(), f"missing manifest: {man}")
    stated = {}
    for ln, line in enumerate(man.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        m = re.match(r"^([0-9a-f]{64})  (.+)$", line)
        req(m is not None, f"malformed manifest line {ln}")
        stated[m.group(2)] = m.group(1)
    actual = set()
    for p in root.rglob("*"):
        if p.is_file() and not (p == man):
            actual.add(p.relative_to(root).as_posix())
    missing = sorted(actual - set(stated))
    extra = sorted(set(stated) - actual)
    req(not missing, f"manifest missing files: {missing[:5]}")
    req(not extra, f"manifest extra files: {extra[:5]}")
    bad = [rel for rel, h in stated.items() if sha256_file(root / rel) != h]
    req(not bad, f"manifest hash mismatch: {bad[:5]}")
    return len(stated)


def gate_h0() -> dict:
    sh = list(csv.DictReader((ROOT / "reports" / "source_hashes.csv").open(encoding="utf-8")))
    by = {r["item"]: r for r in sh}
    expected_zips = {
        "FlashAttention_Phase35_Review.zip": "e9cc44abd31a69358dce4f21e3d463fa463869b712dbd51925d627c75aea7ecb",
        "FlashAttention_Phase36_Review.zip": "3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae",
        "FlashAttention_Phase361_Review.zip": "9a121d6bdbda3b213933fcb96483f8e67a212b1199e4e813eaa1b41f777c71f4",
        "FlashAttention_Phase4A_Review.zip": "2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431",
        "FlashAttention_Phase4B_Review.zip": "02b08a16ff083a483aa25f0829fe11b185d3b834dfaea948f1d7e8abd859947c",
        "FlashAttention_Phase4C_Review.zip": "08432b4ee4b7b602f1978c683cf0eaff18b0bc95ca0ab037e1b522c5027b2e41",
        "FlashAttention_Phase5_Review.zip": "4b6012ae8f006d945a58c03efbf16f0f7ac856508da42dca070edbc00ab8dd6a",
    }
    for nm, h in expected_zips.items():
        req(nm in by and by[nm]["sha256"] == h and by[nm]["status"] == "frozen_untouched", f"frozen archive check failed: {nm}")
    return {"frozen_archives": len(expected_zips), "source_hash_rows": len(sh)}


def gate_h1() -> dict:
    p5 = ROOT / "Phase5_closeout"
    req((p5 / "CLOSEOUT_CHANGES.md").is_file() and (p5 / "closeout_diff_hashes.csv").is_file(), "missing Phase5_closeout diff docs")
    diff_rows = list(csv.DictReader((p5 / "closeout_diff_hashes.csv").open(encoding="utf-8")))
    for r in diff_rows:
        req(not r["relative_path"].startswith(("evidence/", "4c_closeout/")), f"raw evidence modified in Phase5_closeout: {r['relative_path']}")
    r = subprocess.run([sys.executable, "-B", str(p5 / "run_phase5.py")], cwd=str(p5), capture_output=True, text=True, timeout=180)
    req(r.returncode == 0 and "PHASE5 VERIFY PASS" in r.stdout, f"Phase5_closeout verify failed rc={r.returncode}: {r.stdout[-300:]}")
    # Confirm Section 2.3 Figure 3 fix
    mf = (p5 / "scripts" / "phase5" / "make_figures.py").read_text(encoding="utf-8")
    req("words / 128-bit beat" not in mf and "words per beat, UQ8.8" in mf, "Fig 3 x-axis label fix missing")
    return {"phase5_verify": "PASS", "diff_rows": len(diff_rows)}


def gate_h2() -> dict:
    cand = ROOT / "submission_candidate"
    r = subprocess.run([sys.executable, "-B", str(cand / "scripts" / "verify_candidate.py")], cwd=str(cand), capture_output=True, text=True, timeout=60)
    req(r.returncode == 0, f"verify_candidate failed: {r.stdout} {r.stderr}")
    data = json.loads(r.stdout)
    req(data["status"] == "PASS" and data["build_id"] == "p36-joint-590ef4d17082" and data["synth_sources_count"] == 16, "candidate identity mismatch")
    n_man = verify_manifest(cand)
    return {"build_id": data["build_id"], "synth_sources": data["synth_sources_count"], "sim_sources": data["sim_sources_count"], "cand_manifest_files": n_man}


def gate_h3() -> dict:
    ref_py = ROOT / "submission_candidate" / "model" / "phase3" / "reference.py"
    q = ROOT / "submission_candidate" / "official" / "code" / "build" / "q.mem"
    k = ROOT / "submission_candidate" / "official" / "code" / "build" / "k.mem"
    v = ROOT / "submission_candidate" / "official" / "code" / "build" / "v.mem"
    checked = {}
    for sim in ("icarus", "xsim"):
        for mode in ("lut", "base2"):
            rdir = ROOT / "runs" / f"official_{sim}_{mode}"
            res = json.loads((rdir / "result.json").read_text(encoding="utf-8"))
            req(res["status"] == "PASS" and res["compile_rc"] == 0 and res["sim_rc"] == 0, f"{sim}_{mode} not PASS")
            req(res["tb_parse"]["matched_words"] == 512 and res["tb_parse"]["compute_cycles"] == 1059, f"{sim}_{mode} cycles/words mismatch")
            # Re-verify archived rtl_output.mem directly against independent Golden
            p = subprocess.run([
                sys.executable, "-B", str(ref_py),
                "--q", str(q), "--k", str(k), "--v", str(v),
                "--mode", mode, "--output", str(rdir / "rtl_output.mem"),
            ], cwd=str(ROOT / "submission_candidate"), capture_output=True, text=True)
            req(p.returncode == 0 and '"status": "PASS"' in p.stdout, f"{sim}_{mode} independent Golden recheck failed")
            checked[f"{sim}_{mode}"] = {"cycles": 1059, "words": 512, "digest": res["independent_compare"]["rtl_digest_be_u16"][:12]}
    return checked


def gate_h4() -> dict:
    cand = ROOT / "submission_candidate"
    # Run live isolated negative checks for both LUT and BASE2
    for mode in ("lut", "base2"):
        p = subprocess.run([
            sys.executable, "-B", str(cand / "scripts" / "run_negative_check.py"),
            "--mode", mode, "--rtl-output", str(ROOT / "runs" / f"official_icarus_{mode}" / "rtl_output.mem"),
        ], cwd=str(cand), capture_output=True, text=True, timeout=60)
        req(p.returncode == 0, f"negative check {mode} failed: {p.stdout}")
        d = json.loads(p.stdout)
        req(d["status"] == "PASS" and d["comparator_rc"] != 0 and d["observed_mismatches"] == 1 and d["originals_untouched"], f"negative check {mode} invalid")
    n_root = verify_manifest(ROOT)
    return {"negative_lut": "PASS", "negative_base2": "PASS", "root_manifest_files": n_root}


def gate_h5() -> dict:
    re_dir = ROOT / "report_evidence"
    cl = list(csv.DictReader((re_dir / "claim_ledger.csv").open(encoding="utf-8")))
    req(len(cl) >= 15, f"claim_ledger too short: {len(cl)}")
    valid_cls = {"实际仿真", "物理", "解析", "模型"}
    for r in cl:
        req(r["classification"] in valid_cls, f"invalid classification {r['claim_id']}: {r['classification']}")
        req((ROOT / r["source_rel_path"]).is_file(), f"claim {r['claim_id']} source missing: {r['source_rel_path']}")
    req((re_dir / "report_index.md").is_file() and (re_dir / "advanced_and_ai_index.md").is_file(), "missing report_index or advanced_and_ai_index")
    figs = list((re_dir / "figures").glob("*.png"))
    req(len(figs) == 5, f"expected 5 png figures in report_evidence, got {len(figs)}")
    return {"claims": len(cl), "figures_png": len(figs)}


def gate_h6() -> dict:
    bad_ext = {".vvp", ".dcp", ".bit", ".pyc", ".pyo", ".lic", ".key", ".pem"}
    leak_pat = re.compile(
        r"([A-Za-z]:[\/]" + "Users" + r"[\/]|/mnt/[a-z]/" + "Users" + r"/|BEGIN " + "PRIVATE KEY" + r"|AI" + "za[0-9A-Za-z_-]{20}|sk-" + r"[A-Za-z0-9]{20,})",
        re.I,
    )
    scanned = 0
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        req(p.suffix.lower() not in bad_ext and "__pycache__" not in p.parts, f"forbidden artifact: {rel}")
        if p.suffix.lower() in {".v", ".sv", ".py", ".md", ".csv", ".json", ".txt", ".log", ".f", ".hex", ".mem"}:
            scanned += 1
            txt = p.read_text(encoding="utf-8", errors="replace")
            m = leak_pat.search(txt)
            req(m is None, f"potential sensitive/personal path leak in {rel}: {m.group(0) if m else ''}")
    return {"scanned_text_files": scanned, "leaks": 0}


GATES = [
    ("H0_frozen_sources", gate_h0),
    ("H1_phase5_closeout", gate_h1),
    ("H2_candidate_closure", gate_h2),
    ("H3_official_sims", gate_h3),
    ("H4_negative_and_manifest", gate_h4),
    ("H5_report_evidence", gate_h5),
    ("H6_hygiene", gate_h6),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)
    out = {"gates": {}, "all_pass": True}
    for name, fn in GATES:
        try:
            det = fn()
            out["gates"][name] = {"status": "PASS", "details": det, "error": None}
            print(f"[PASS] {name} {json.dumps(det, ensure_ascii=False)}")
        except Exception as e:
            out["gates"][name] = {"status": "FAIL", "details": None, "error": f"{type(e).__name__}: {e}"}
            out["all_pass"] = False
            print(f"[FAIL] {name} error={type(e).__name__}: {e}")
    print("PHASE6 VERIFY PASS" if out["all_pass"] else "PHASE6 VERIFY FAIL")
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if out["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
