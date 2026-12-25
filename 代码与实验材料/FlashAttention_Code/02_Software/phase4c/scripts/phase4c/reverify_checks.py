#!/usr/bin/env python3
"""Reproducibility check from a fresh extraction of the Phase 4C package.

1. Verify manifest.sha256 (all relative files).
2. Rerun the software summary (matrix4c.py) and compare deterministic output
   hashes with reports/reverify_expected.json.
3. Rerun one mid->tile4 joint simulation (first frame of all200) via the
   packaged Icarus testbench and compare against the 4B model scores.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
THIS = Path(__file__).resolve()
sys.dont_write_bytecode = True
sys.path.insert(0, str(THIS.parent))
from verify_manifest import verify, sha_file  # noqa: E402


def run(cmd, timeout=900):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
    return {"cmd": " ".join(cmd), "rc": p.returncode,
            "elapsed_s": round(time.time() - t0, 3),
            "stdout": p.stdout[-4000:], "stderr": p.stderr[-4000:]}


def main():
    res = {"root": str(ROOT)}
    mv = verify(ROOT)
    res["manifest"] = mv

    r_sw = run([sys.executable, str(ROOT / "scripts" / "phase4c" / "matrix4c.py")])
    exp_path = ROOT / "reports" / "reverify_expected.json"
    exp = json.loads(exp_path.read_text(encoding="utf-8"))
    got = json.loads((ROOT / "results" / "summary4c.json").read_text(encoding="utf-8"))
    out_hashes = {}
    for rel in sorted(exp["results_sha256"]):
        p = ROOT / rel
        out_hashes[rel] = sha_file(p) if p.exists() else None
    sw_cmp = {
        "output_hashes_expected": exp["results_sha256"],
        "output_hashes_actual": out_hashes,
        "matches_expected": out_hashes == exp["results_sha256"],
        "model_crosscheck_all_match": got.get("model_crosscheck_all_match"),
        "all_matches_4b": got.get("all_matches_4b"),
        "counts": got.get("counts"),
        "elapsed_s": got.get("elapsed_s"),
    }
    res["software"] = {"run": r_sw, "compare": sw_cmp}

    r_j = run([sys.executable, str(ROOT / "scripts" / "phase4c" / "run_icarus.py"),
               "--only", "joint", "--joint-frames", "1"])
    jsum = json.loads((ROOT / "runs" / "icarus" / "summary_joint_1.json").read_text(encoding="utf-8"))
    jr = jsum["runs"]["joint"]
    joint_ok = (r_j["rc"] == 0 and bool(jsum.get("all_ok"))
                and bool(jr.get("pass_log"))
                and jr["mid_vs_4b_mid_npy"]["mismatch_count"] == 0
                and jr["scores_vs_4b_model_npy_1"]["mismatch_count"] == 0
                and jr["tile_row_structure_mismatch"] == 0)
    res["joint_first_frame"] = {
        "run": r_j,
        "ok": joint_ok,
        "status_line": jr.get("status_line"),
        "frames": jr.get("frames"),
        "mid_words": jr.get("mid_words"),
        "tile_scores_parsed": jr.get("tile_scores_parsed"),
        "scores_vs_4b_model_npy_1": jr.get("scores_vs_4b_model_npy_1"),
        "mid_vs_4b_mid_npy": jr.get("mid_vs_4b_mid_npy"),
        "summary_sha256": sha_file(ROOT / "runs" / "icarus" / "summary_joint_1.json"),
    }
    ok = bool(mv["ok"]) and bool(sw_cmp["matches_expected"]) \
        and bool(sw_cmp["model_crosscheck_all_match"]) and bool(sw_cmp["all_matches_4b"]) \
        and joint_ok
    res["all_ok"] = ok
    out_dir = ROOT / "runs" / "reverify"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "reverify_result.json"
    out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "manifest_ok": mv["ok"], "manifest_files": mv["files_actual"],
        "software_ok": sw_cmp["matches_expected"],
        "joint_ok": joint_ok,
        "joint_status": jr.get("status_line"),
        "all_ok": ok,
        "result_json": str(out_json),
        "result_sha256": sha_file(out_json),
    }, indent=2))
    print("REVERIFY " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
