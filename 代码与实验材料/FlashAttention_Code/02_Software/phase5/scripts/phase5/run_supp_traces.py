#!/usr/bin/env python3
"""Supplement the 12 missing V4-RH sample trace combinations with Icarus.

Existing P=1,C=1 full traces are never rerun.  The same Phase 3.6 V4-RH RTL,
testbench, sample Q/K/V vectors and Golden outputs are used.  Each run uses
internal probes (+BUS=1 +TRACE=1 +CYCLES=1), checks all 512 output words and
compares the measured cycle count against reports/phase36_matrix.csv.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT
P36 = Path(os.environ.get("FA_P36_ROOT", "phase36"))
sys.path.insert(0, str(P36 / "scripts"))
import common36 as C  # noqa: E402


def sha256_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def words(path: Path):
    toks = Path(path).read_text(encoding="ascii").split()
    if len(toks) != 512:
        raise ValueError(f"{path}: expected 512 words, got {len(toks)}")
    return [int(t, 16) for t in toks]


def first_mismatch(actual: Path, expected: Path):
    a, b = words(actual), words(expected)
    n = 0
    first = None
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            n += 1
            if first is None:
                first = {"index": i, "actual": f"{x:04x}", "expected": f"{y:04x}"}
    return n, first


def main():
    out_root = PKG / "evidence" / "traces" / "supp"
    out_root.mkdir(parents=True, exist_ok=True)
    manifest = C.load_manifest("V4-RH")
    for rel, want in manifest["source_sha256"].items():
        got = sha256_file(P36 / rel)
        if got != want:
            raise RuntimeError(f"source hash mismatch {rel}")
    rows = list(csv.DictReader((P36 / "reports" / "phase36_matrix.csv").open(encoding="utf-8")))
    matrix = {}
    for r in rows:
        if r["version"] == "V4-RH" and r["sim"] == "icarus" and r["case"] == "sample":
            key = (int(r["exp"]), int(r["prefetch"]), int(r["cross"]), r["profile"])
            matrix[key] = r
    vec = {r["case"]: r for r in csv.DictReader((P36 / "qa36" / "vectors.csv").open(encoding="utf-8-sig"))}
    sample = P36 / "runs" / "shared" / "sample"
    tb_sources = (list(manifest["rtl_sources"]) + [manifest["official_sram"],
                  "verification/phase35/tb_p35_full.sv",
                  "verification/phase35/p35_cfg_wrappers.sv"])
    defines = list(manifest.get("tb_defines", []))
    summary_rows = []
    for e in (0, 1):
        for p, c in ((0, 0), (0, 1), (1, 0)):
            for profile in ("normal", "stress"):
                key = (e, p, c, profile)
                row = matrix[key]
                tag = f"V4-RH_e{e}p{p}c{c}_{profile}"
                run_id = f"V4-RH_icarus_sample_e{e}p{p}c{c}_{profile}_supp"
                rdir = out_root / tag
                if rdir.exists():
                    shutil.rmtree(rdir)
                (rdir / "build").mkdir(parents=True)
                for nm in ("q", "k", "v"):
                    shutil.copy2(sample / f"{nm}.mem", rdir / "build" / f"{nm}.mem")
                    if C.words_digest(rdir / "build" / f"{nm}.mem") != vec["sample"][f"{nm}_sha"]:
                        raise RuntimeError(f"input digest mismatch {tag} {nm}")
                exp_name = f"expected_e{e}.mem"
                shutil.copy2(sample / exp_name, rdir / "build" / "expected.mem")
                if C.words_digest(rdir / "build" / "expected.mem") != vec["sample"][
                        "lut_sha" if e == 0 else "base2_sha"]:
                    raise RuntimeError(f"expected digest mismatch {tag}")
                top = f"tb_p3_stress_e{e}p{p}c{c}" if profile == "stress" else f"tb_p3_e{e}p{p}c{c}"
                vvp = rdir / "sim.vvp"
                comp = C.compile_icarus(vvp, tb_sources, top, defines)
                (rdir / "compile.log").write_text(
                    f"# cmd: {comp['cmd_echo']}\n# rc={comp['rc']} duration_s={comp['duration_s']}\n"
                    f"--- stdout ---\n{comp['stdout']}\n--- stderr ---\n{comp['stderr']}\n",
                    encoding="utf-8", newline="\n")
                if comp["rc"] != 0:
                    raise RuntimeError(f"compile failed {tag}: {comp['stderr'][-1500:]}")
                plus = f"+STRESS={1 if profile == 'stress' else 0} +BUS=1 +TRACE=1 +CYCLES=1"
                sim = C.run_icarus(vvp, rdir, plus, timeout=900)
                (rdir / "sim.log").write_text(
                    f"# cmd: {sim['cmd']}\n# rc={sim['rc']} duration_s={sim['duration_s']} timed_out={sim['timed_out']}\n"
                    f"--- stdout ---\n{sim['stdout']}\n--- stderr ---\n{sim['stderr']}\n",
                    encoding="utf-8", newline="\n")
                mon = C.parse_monitor_pass(sim["stdout"] + "\n" + (rdir / "sim.log").read_text(encoding="utf-8"))
                if sim["rc"] != 0 or mon is None:
                    raise RuntimeError(f"sim failed {tag}: mon={mon} stdout={sim['stdout'][-1000:]}")
                me, mp, mc, ms, cycles = mon
                if (me, mp, mc, ms) != (e, p, c, 1 if profile == "stress" else 0):
                    raise RuntimeError(f"monitor params mismatch {tag}: {mon}")
                summary = C.parse_summary(rdir / "build" / "summary.txt")
                counts = {k: int(summary[k]) for k in
                          ("read_q", "read_k", "read_v", "writes", "unique_words", "mac")}
                want_counts = {"read_q": 64, "read_k": 128, "read_v": 128, "writes": 64,
                               "unique_words": 512, "mac": 16384}
                mism_n, first = first_mismatch(rdir / "build" / "rtl_output.mem",
                                               rdir / "build" / "expected.mem")
                out_sha = C.words_digest(rdir / "build" / "rtl_output.mem")
                exp_sha = vec["sample"]["lut_sha" if e == 0 else "base2_sha"]
                matrix_cycles = int(row["cycles"])
                rec = {
                    "run_id": run_id,
                    "version": "V4-RH",
                    "sim": "icarus",
                    "case": "sample",
                    "exp": e, "prefetch": p, "cross": c, "profile": profile,
                    "stress": 1 if profile == "stress" else 0,
                    "source_id": "SRC36_V4RH_MANIFEST",
                    "top": top,
                    "cycles": cycles,
                    "matrix_cycles": matrix_cycles,
                    "cycles_match_matrix": cycles == matrix_cycles,
                    "status": "PASS" if (cycles == matrix_cycles and mism_n == 0 and
                                          summary.get("status") == "PASS") else "FAIL",
                    "monitor": {"exp": me, "prefetch": mp, "cross": mc, "stress": ms, "cycles": cycles},
                    "summary": {k: summary.get(k) for k in
                                ("status", "cycles", "read_q", "read_k", "read_v", "writes",
                                 "unique_words", "mac", "mismatches", "stress_en")},
                    "counts": counts,
                    "counts_match_expected": counts == want_counts,
                    "output_words": 512,
                    "output_mismatches": mism_n,
                    "first_mismatch": first,
                    "output_sha256": out_sha,
                    "expected_sha256": exp_sha,
                    "output_matches_golden": mism_n == 0 and out_sha == exp_sha,
                    "compile_cmd": comp["cmd_echo"],
                    "sim_cmd": sim["cmd"],
                    "compile_rc": comp["rc"], "sim_rc": sim["rc"],
                    "compile_s": comp["duration_s"], "sim_s": sim["duration_s"],
                    "manifest_build_id": manifest["build_id"],
                    "source_rtl_sha256": manifest["source_sha256"],
                    "input_sha256": {nm: C.words_digest(rdir / "build" / f"{nm}.mem")
                                     for nm in ("q", "k", "v")},
                    "run_dir": rdir.relative_to(PKG).as_posix(),
                }
                (rdir / "run_result.json").write_text(json.dumps(rec, indent=2) + "\n",
                                                      encoding="utf-8")
                summary_rows.append(rec)
                print(f"{tag}: {rec['status']} cycles={cycles} matrix={matrix_cycles} "
                      f"mism={mism_n} counts_ok={rec['counts_match_expected']}", flush=True)
    json.dump({"runs": summary_rows,
               "all_ok": all(r["status"] == "PASS" for r in summary_rows),
               "note": "12 supplemental V4-RH sample combinations; existing P=1,C=1 traces reused untouched."},
              (out_root / "supplement_summary.json").open("w", encoding="utf-8"), indent=2)
    print("SUPPLEMENT", "PASS" if all(r["status"] == "PASS" for r in summary_rows) else "FAIL")


if __name__ == "__main__":
    main()
