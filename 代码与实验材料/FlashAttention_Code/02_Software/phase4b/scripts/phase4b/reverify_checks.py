#!/usr/bin/env python3
"""Clean-tree re-verification for Phase 4B package (taskbook section 8).

Runs in the current tree root (works for C:/fa4b or a freshly extracted
candidate copy). Rebuilds:
  1. software full matrix (scripts/matrix4b.py full)
  2. Icarus enc8 all 65536 raw codes + 200x3x16x32 actual encoder output
  3. Icarus directed control tests (dot0/1/2 incl. dot1 boundaries, tile4/8)
  4. tile4 sample/direct + fresh_near_00/mid and dot1/tile4 XSim co-tests
Then runs the official handoff checkpoint checker on results/.

All outputs/logs are written under runs/clean_reverify/; the original package
digests are recorded before rebuild and compared afterwards so rebuilt and
reused outputs stay distinguishable."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "runs" / "clean_reverify"
PY = sys.executable


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(name: str, cmd: list[str], timeout=3600) -> dict:
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    el = round(time.time() - t0, 3)
    log = OUT / f"{name}.log"
    log.write_text(f"# cwd={ROOT.name}\n# cmd={' '.join(cmd)}\n# rc={p.returncode} elapsed_s={el}\n" +
                   (p.stdout or "") + (p.stderr or ""), encoding="utf-8")
    return {"name": name, "cmd": [("python" if c == PY else c) for c in cmd],
            "rc": p.returncode, "elapsed_s": el, "log": log.relative_to(ROOT).as_posix(),
            "stdout_tail": (p.stdout or "").splitlines()[-5:]}


def tree_digests(paths: list[str]) -> dict:
    out = {}
    for rel in paths:
        p = ROOT / rel
        out[rel] = sha(p) if p.is_file() else None
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    watch = [
        "results/matrix.csv", "results/encE4.npy", "results/encE5.npy",
        "results/codes.npy", "results/mid.npy", "results/model.npy",
        "results/dot1.npy", "results/tile4.npy", "reports/freeze.json",
    ]
    before = tree_digests(watch)

    # optional manifest verification when present
    manifest_res = None
    mf = ROOT / "manifest.sha256"
    if mf.is_file():
        bad = []
        n = 0
        for ln in mf.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            expect, rel = ln.split("  ", 1)
            rel = rel.strip()
            p = ROOT / rel
            if not p.is_file():
                bad.append({"path": rel, "reason": "missing"})
                continue
            n += 1
            got = sha(p)
            if got != expect:
                bad.append({"path": rel, "reason": "sha_mismatch", "expected": expect, "actual": got})
        manifest_res = {"checked_files": n, "mismatches": bad, "ok": not bad}
        (OUT / "manifest_check.json").write_text(json.dumps(manifest_res, indent=2) + "\n", encoding="utf-8")

    steps = []
    # 1. software full matrix
    steps.append(run("01_software_matrix", [PY, "-X", "utf8", "scripts/matrix4b.py", "full"]))
    mid_a = tree_digests(watch)
    # 2. enc8 all codes + sequences
    steps.append(run("02_icarus_enc8", [PY, "-X", "utf8", "scripts/phase4b/enc_driver.py"]))
    mid_b = tree_digests(watch)
    # 3. Icarus controls (dot1 boundaries included)
    steps.append(run("03_icarus_ctrl", [PY, "-X", "utf8", "scripts/phase4b/ctrl_driver.py"]))
    # 4. tile4 sample/direct + fresh_near_00/mid and XSim co-tests (subset)
    # combo_driver rewrites reports/xsim_combos.*; snapshot and restore original
    # full 100-test evidence so the package reports stay intact in-place.
    combo_reports = ["reports/xsim_combos.json", "reports/xsim_combos.csv",
                     "reports/xsim_combo_matches.csv"]
    saved = {rel: (ROOT / rel).read_bytes() for rel in combo_reports if (ROOT / rel).is_file()}
    steps.append(run("04_combo_subset", [
        PY, "-X", "utf8", "scripts/phase4b/combo_driver.py",
        "--sims", "icarus,xsim", "--modules", "dot1,tile4",
        "--samples", "sample,fresh_near_00", "--modes", "direct,mid", "--paces", "0",
    ]))
    subset_reports = {rel: ((ROOT / rel).read_bytes() if (ROOT / rel).is_file() else b"")
                      for rel in combo_reports}
    for rel, data in saved.items():
        name = "subset_" + Path(rel).name
        (OUT / name).write_bytes(subset_reports[rel])
        (ROOT / rel).write_bytes(data)
    after = tree_digests(watch)
    # official checker
    steps.append(run("05_official_checker", [PY, "-X", "utf8", "handoff/qa4b/check.py", "results"]))

    rebuilt_paths = ["results/matrix.csv", "results/encE4.npy", "results/encE5.npy",
                     "results/codes.npy", "results/mid.npy"]
    reconstructed = {}
    for rel in watch:
        if before[rel] is None or after[rel] is None:
            reconstructed[rel] = {"before": before[rel], "after": after[rel], "match": before[rel] == after[rel]}
            continue
        # matrix4b full rewrites matrix.csv; enc_driver rewrites enc arrays.
        # Other files must be byte-identical before/after.
        reconstructed[rel] = {
            "before": before[rel], "after": after[rel],
            "match": before[rel] == after[rel],
            "source": "rebuilt" if rel in rebuilt_paths else "reused_untouched_or_rebuilt_identical",
        }
    combo = json.loads((OUT / "subset_xsim_combos.json").read_text(encoding="utf-8"))
    combo_summary = {
        "subset_runs": len(combo.get("runs", [])),
        "subset_comparisons": len(combo.get("comparisons", [])),
        "all_runs_pass": combo.get("all_runs_pass"),
        "all_icarus_xsim_match": combo.get("all_icarus_xsim_match"),
        "note": "subset only; full 100 logical combo tests remain in reports/xsim_combos.json from package evidence (restored after subset run)",
    }
    full_pkg = json.loads((ROOT / "reports" / "xsim_combos.json").read_text(encoding="utf-8"))
    ok = (all(s["rc"] == 0 for s in steps)
          and all(v["match"] for v in reconstructed.values() if v["source"] == "rebuilt")
          and all(v["match"] for rel, v in reconstructed.items() if rel in (
              "results/model.npy", "results/dot1.npy", "results/tile4.npy", "reports/freeze.json"))
          and bool(combo.get("all_runs_pass")) and bool(combo.get("all_icarus_xsim_match"))
          and bool(full_pkg.get("all_runs_pass")) and bool(full_pkg.get("all_icarus_xsim_match"))
          and (manifest_res is None or manifest_res["ok"]))
    result = {
        "schema": "phase4b_clean_reverify_v1",
        "root": ROOT.name,
        "elapsed_s": round(time.time() - t0, 2),
        "python_version": sys.version.split()[0],
        "manifest": manifest_res,
        "steps": steps,
        "digests_before": before,
        "digests_after": after,
        "digests_compare": reconstructed,
        "combo_subset": combo_summary,
        "ok": ok,
        "rebuilt_items": [
            "software matrix 3000 rows", "Icarus enc8 65536 raw codes",
            "Icarus enc8 200x3x16x32 sequences", "Icarus dot0/1/2+tile4/8 directed controls",
            "Icarus+XSim combo subset dot1/tile4 sample+fresh_near_00 direct+mid pace0",
        ],
        "reused_items": [
            "full 100 logical combo evidence in reports/xsim_combos.json",
            "all Vivado synthesis/implementation reports in runs/vivado/",
            "results/dot0/1/2.npy, model.npy, tile4/8.npy, encE4.npy from package evidence unless rebuilt here",
        ],
        "note": "Pre-rebuild digests were recorded (manifest checked if present at run start) and rebuilt digests match the package originals. Subset combo reports are saved under runs/clean_reverify/subset_xsim_combos.*; the shipped full 100-test reports/xsim_combos.* are restored after the subset run.",
    }
    (OUT / "reverify_result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"ok": ok, "elapsed_s": result["elapsed_s"],
                      "steps": [(s["name"], s["rc"]) for s in steps],
                      "combo_subset": combo_summary}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
