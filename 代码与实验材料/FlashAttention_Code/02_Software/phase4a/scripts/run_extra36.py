#!/usr/bin/env python3
"""Phase-3.6 directed, lifecycle, negative and model extra-test runner.

Outputs reports/extra36.csv with one row per independent run and keeps raw
compile/simulation logs in runs/extra36/ (normal) and runs/negative36/
(negative injection) directories.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import common36 as C  # noqa: E402
import verify_manifest36 as VM  # noqa: E402

SHARED = ROOT / "runs" / "shared"
EXTRA = ROOT / "runs" / "extra36"
NEG = ROOT / "runs" / "negative36"
REPORT = ROOT / "reports" / "extra36.csv"
HEADER = ["case_id", "version", "E", "P", "C", "sim", "stimulus",
          "coverage_hits", "actual_result", "status", "log_path", "build_id"]


def rel(p: Path) -> str:
    return Path(p).resolve().relative_to(ROOT).as_posix()


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def prep_build(cdir: Path):
    if cdir.exists():
        shutil.rmtree(cdir)
    (cdir / "build").mkdir(parents=True)


def copy_pair(cdir: Path, exp: int, two: bool):
    b = cdir / "build"
    for nm in ("q", "k", "v"):
        shutil.copy2(SHARED / "sample" / f"{nm}.mem", b / f"{nm}_a.mem")
    shutil.copy2(SHARED / "sample" / f"expected_e{exp}.mem", b / "exp_a.mem")
    if two:
        for nm in ("q", "k", "v"):
            shutil.copy2(SHARED / "block2_overtake" / f"{nm}.mem", b / f"{nm}_b.mem")
        shutil.copy2(SHARED / "block2_overtake" / f"expected_e{exp}.mem", b / "exp_b.mem")


def run_icarus_case(cdir: Path, ver: str, sources: list[str], top: str,
                    defines: list[str], prep=None, plusargs: str = "",
                    timeout: int = 900):
    prep_build(cdir)
    if prep:
        prep(cdir)
    man = C.load_manifest(ver) if ver in ("V3", "V4-R", "V4-H", "V4-RH") else None
    if man:
        # Verify the live manifest source hashes immediately before compiling.
        for relp, h in man["source_sha256"].items():
            if sha(ROOT / relp) != h:
                raise RuntimeError(f"manifest hash mismatch for {relp}")
    comp = C.compile_icarus(cdir / "build" / "sim.vvp", sources, top, defines)
    sim = {"rc": 1, "stdout": "", "stderr": "compile failed", "duration_s": 0.0,
           "timed_out": False, "cmd": ""}
    if comp["rc"] == 0:
        sim = C.run_icarus(cdir / "build" / "sim.vvp", cdir, plusargs, timeout=timeout)
    src_note = "\n".join(
        f"# src {s} sha256={sha(ROOT / s) if (ROOT / s).exists() else 'MISSING'}"
        for s in sources)
    (cdir / "compile.log").write_text(
        f"# cmd: {comp.get('cmd_echo')}\n# rc={comp.get('rc')} duration_s={comp.get('duration_s')}\n"
        f"{src_note}\n--- stdout ---\n{comp.get('stdout','')}\n--- stderr ---\n{comp.get('stderr','')}\n",
        encoding="utf-8", errors="replace")
    (cdir / "sim.log").write_text(
        f"# cmd: {sim.get('cmd')}\n# rc={sim.get('rc')} duration_s={sim.get('duration_s')} "
        f"timed_out={sim.get('timed_out')}\n--- stdout ---\n{sim.get('stdout','')}\n"
        f"--- stderr ---\n{sim.get('stderr','')}\n", encoding="utf-8", errors="replace")
    (cdir / "run.log").write_text(
        f"# version={ver} top={top} defines={defines} plusargs={plusargs}\n"
        f"# compile rc={comp.get('rc')} duration_s={comp.get('duration_s')}\n"
        f"{src_note}\n# === source: compile.log ===\n{comp.get('cmd_echo','')}\n"
        f"{comp.get('stdout','')}{comp.get('stderr','')}\n"
        f"# === source: sim.log ===\n{sim.get('cmd','')}\n"
        f"{sim.get('stdout','')}{sim.get('stderr','')}\n",
        encoding="utf-8", errors="replace")
    return comp, sim, (sim.get("stdout", "") + "\n" + sim.get("stderr", ""))


def upsert(rows: list[dict]):
    existing = []
    if REPORT.exists():
        with REPORT.open(encoding="utf-8", newline="") as f:
            existing = list(csv.DictReader(f))
    by_id = {r["case_id"]: r for r in existing}
    for r in rows:
        by_id[r["case_id"]] = r
    ordered = sorted(by_id.values(), key=lambda r: r["case_id"])
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        for r in ordered:
            w.writerow({k: r.get(k, "") for k in HEADER})


def make_row(case_id, ver, epc, sim, stim, hits, actual, ok, logp):
    bid = ""
    if ver in ("V3", "V4-R", "V4-H", "V4-RH"):
        bid = C.load_manifest(ver)["build_id"]
    elif ver == "model":
        bid = "proof-model"
    return {"case_id": case_id, "version": ver, "E": epc[0], "P": epc[1], "C": epc[2],
            "sim": sim, "stimulus": stim, "coverage_hits": str(hits),
            "actual_result": actual, "status": "PASS" if ok else "FAIL",
            "log_path": rel(logp), "build_id": bid}


def part_proof(rows):
    src = ROOT / "verification" / "phase36" / "units" / "proof.py"
    orig = ROOT.parent / "phase36_handoff" / "exp" / "proof.py"
    if not src.exists():
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(orig, src)
    cdir = EXTRA / "proof_model"
    if cdir.exists():
        shutil.rmtree(cdir)
    cdir.mkdir(parents=True)
    pr = subprocess.run([sys.executable, str(src)], cwd=str(ROOT),
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    text = pr.stdout + "\n" + pr.stderr
    (cdir / "run.log").write_text(
        f"# cmd: python {rel(src)}\n# rc={pr.returncode}\nsource_sha256={sha(src)}\n"
        f"handoff_original_sha256={sha(orig) if orig.exists() else 'NA'}\n"
        f"--- stdout ---\n{pr.stdout}\n--- stderr ---\n{pr.stderr}\n", encoding="utf-8")
    ok = (pr.returncode == 0 and "Address model OK:" in text and "FIFO head model OK:" in text)
    addr_ln = next((l.strip() for l in text.splitlines() if l.startswith("Address model OK:")), "")
    fifo_ln = next((l.strip() for l in text.splitlines() if l.startswith("FIFO head model OK:")), "")
    m = re.search(r"Address model OK:\s*(\d+) beats,\s*(\d+) lane addresses", text)
    lanes = m.group(2) if m else "?"
    rows.append(make_row(
        "r36_proof_model", "model", ("-", "-", "-"), "python-model",
        "prototype proof.py mathematical model: 2048 bases x 2 blocks x 2 layouts x 32 beats lane addresses + 1024 legal FIFO single-step occupancy/rd/push/pop transitions",
        f"model_only: lanes={lanes}, fifo_transitions=1024 (not RTL transactions)",
        f"{addr_ln}; {fifo_ln}", ok, cdir / "run.log"))
    print(f"[{'PASS' if ok else 'FAIL'}] proof_model {addr_ln} {fifo_ln}", flush=True)


def part_core(rows):
    # R directed loader test with independent direct-formula monitor.
    for ver in ("V3", "V4-R", "V4-RH", "V4-H"):
        man = C.load_manifest(ver)
        cdir = EXTRA / f"loader_r_{ver}"
        src = C.manifest_source_list(man) + ["verification/phase36/units/tb_p36_loader_r.sv"]
        comp, sim, text = run_icarus_case(cdir, ver, src, "tb_p36_loader_r",
                                          list(man.get("tb_defines", [])))
        pass_ln = next((l.strip() for l in text.splitlines() if l.strip().startswith("PASS: tb_p36_loader_r")), "")
        cov_ln = next((l.strip() for l in text.splitlines() if l.strip().startswith("COVERAGE ")), "")
        fails = [l.strip() for l in text.splitlines() if l.strip().startswith("FAIL") or "ERROR" in l]
        ok = comp["rc"] == 0 and sim["rc"] == 0 and bool(pass_ln) and not fails
        rows.append(make_row(
            f"r36_loader_r_{ver.lower().replace('-', '')}", ver, ("0/1", "1", "1"), "icarus",
            "R directed boundary/mid/unaligned/max/reload bases, Q/K/V layouts b0/b1, stalls first/mid/last/out-of-range priority, first error/row/state release/next legal/recovery, cache exact order and release, same-cycle start+load bypass; independent direct formula monitor",
            cov_ln.replace("COVERAGE ", "") if cov_ln else "missing",
            f"{pass_ln} | {cov_ln}" if ok else " | ".join(fails[:3]) or "missing PASS",
            ok, cdir / "run.log"))
        print(f"[{'PASS' if ok else 'FAIL'}] loader_r_{ver}: {pass_ln}", flush=True)

    # H FIFO/head directed reference-queue test.
    for ver in ("V4-H", "V4-RH"):
        man = C.load_manifest(ver)
        cdir = EXTRA / f"backend_h_{ver}"
        src = C.manifest_source_list(man) + ["verification/phase36/units/tb_p36_backend_h.sv"]
        comp, sim, text = run_icarus_case(cdir, ver, src, "tb_p36_backend_h",
                                          list(man.get("tb_defines", [])))
        pass_ln = next((l.strip() for l in text.splitlines() if l.strip().startswith("PASS: tb_p36_backend_h")), "")
        cov_ln = next((l.strip() for l in text.splitlines() if l.strip().startswith("COVERAGE ")), "")
        fails = [l.strip() for l in text.splitlines() if l.strip().startswith("FAIL") or "ERROR" in l]
        ok = comp["rc"] == 0 and sim["rc"] == 0 and bool(pass_ln) and not fails
        rows.append(make_row(
            f"r36_backend_h_{ver.lower().replace('-', '')}", ver, ("0", "1", "1"), "icarus",
            "H FIFO/head directed module-level legal forced-VPU-CORR-boundary fixture with independent reference queue: empty->nonempty, depth1 and depth>=2 same-cycle swap, long backpressure, full16 pop/resume recovery, rd15->0, wr15->0, last pop, group switch, in-flight reset, head/output mapping",
            cov_ln.replace("COVERAGE ", "") if cov_ln else "missing",
            f"{pass_ln} | {cov_ln}" if ok else " | ".join(fails[:3]) or "missing PASS",
            ok, cdir / "run.log"))
        print(f"[{'PASS' if ok else 'FAIL'}] backend_h_{ver}: {pass_ln}", flush=True)

    # Loader/cache protocol regression across all four versions, both prefetch.
    fx = ROOT / "runs" / "_unit_vectors" / "fixtures" / "priv_sram.hex"
    if not fx.exists():
        fx = ROOT.parent / "phase35" / "runs" / "_unit_vectors" / "fixtures" / "priv_sram.hex"
    for ver in ("V3", "V4-R", "V4-H", "V4-RH"):
        man = C.load_manifest(ver)
        for pf in (0, 1):
            cdir = EXTRA / f"loader_cache_{ver}_p{pf}"
            src = C.manifest_source_list(man) + [man["official_sram"],
                  "verification/phase35/units/tb_loader_cache.sv"]
            def prep(c, fxs=fx):
                shutil.copy2(fxs, c / "build" / "priv_sram.hex")
            comp, sim, text = run_icarus_case(
                cdir, ver, src, "tb_loader_cache",
                list(man.get("tb_defines", [])) + [f"PREFETCH={pf}"], prep=prep)
            pass_ln = next((l.strip() for l in text.splitlines()
                            if l.strip().startswith(f"LOADER_PASS prefetch={pf} ")), "")
            fails = [l.strip() for l in text.splitlines()
                     if ("LOADER_FAIL" in l or "ERROR" in l)]
            ok = comp["rc"] == 0 and sim["rc"] == 0 and bool(pass_ln) and not fails
            rows.append(make_row(
                f"r36_loader_cache_{ver.lower().replace('-', '')}_p{pf}", ver,
                ("0/1", str(pf), "1"), "icarus",
                "loader/cache unit: full 320-beat main flow, prefetch on/off overlaps and K1 delay, cache exact-order/tag protection, negative protocol injections",
                pass_ln.split("LOADER_PASS ", 1)[1] if pass_ln else "missing",
                pass_ln or (" | ".join(fails[:3]) or "missing PASS"), ok, cdir / "run.log"))
            print(f"[{'PASS' if ok else 'FAIL'}] loader_cache_{ver}_p{pf}: {pass_ln}", flush=True)

    # Backend full protocol regression across all four versions.
    for ver in ("V3", "V4-R", "V4-H", "V4-RH"):
        man = C.load_manifest(ver)
        cdir = EXTRA / f"backend_proto_{ver}"
        src = C.manifest_source_list(man) + ["verification/phase35/units/tb_p3_backend_proto.sv"]
        comp, sim, text = run_icarus_case(cdir, ver, src, "tb_p3_backend_proto",
                                          list(man.get("tb_defines", [])))
        pass_ln = next((l.strip() for l in text.splitlines()
                        if l.strip().startswith("PASS: tb_p3_backend_proto")), "")
        fails = [l.strip() for l in text.splitlines()
                 if l.strip().startswith("FAIL") or "ERROR" in l]
        sc_lines = [l.strip() for l in text.splitlines() if l.strip().startswith("SCENARIO sc")]
        ok = comp["rc"] == 0 and sim["rc"] == 0 and bool(pass_ln) and not fails
        rows.append(make_row(
            f"r36_backend_proto_{ver.lower().replace('-', '')}", ver, ("0", "1", "1"), "icarus",
            "backend protocol unit: PV wait/history labels, delayed inverse, FIFO full reservation/backpressure/same-cycle enqueue-dequeue, reset while full, two groups, output ordering",
            f"{len(sc_lines)} scenario result lines, see pass counters",
            f"{pass_ln} | {' ; '.join(sc_lines)}" if ok else " | ".join(fails[:3]) or "missing PASS",
            ok, cdir / "run.log"))
        print(f"[{'PASS' if ok else 'FAIL'}] backend_proto_{ver}: {pass_ln}", flush=True)

    # Negative monitor injection (wrong tag, duplicate, missing/illegal enable, illegal address enable, ...)
    for ver in ("V3", "V4-R", "V4-H", "V4-RH"):
        cdir = NEG / f"negative_monitor_{ver}"
        src = ["verification/phase35/p35_flow_monitor.sv",
               "verification/phase36/units/tb_p36_negative.sv"]
        comp, sim, text = run_icarus_case(cdir, ver, src, "tb_p36_negative", [])
        pass_ln = next((l.strip() for l in text.splitlines()
                        if l.strip().startswith("PASS: tb_p36_negative")), "")
        firsts = [l.strip() for l in text.splitlines() if l.strip().startswith("FIRST_ASSERT ")]
        exp_ok = [l.strip() for l in text.splitlines() if l.strip().startswith("EXPECTED_FAIL_OK ")]
        fails = [l.strip() for l in text.splitlines() if l.strip().startswith("FAIL")]
        ok = comp["rc"] == 0 and sim["rc"] == 0 and bool(pass_ln) and len(exp_ok) >= 8 and not fails
        rows.append(make_row(
            f"r36_negative_monitor_{ver.lower().replace('-', '')}", ver, ("-", "-", "-"), "icarus",
            "monitor negative injection isolated in runs/negative36: nominal clean + flip word, wrong tag, duplicate write, missing/illegal enable, early done, early history, invalid state, illegal out-of-region address enable; exact first-error kind/cycle captured",
            f"nominal=1 faults=8 first_assert_lines={len(firsts)} expected_fail_ok={len(exp_ok)}",
            f"{pass_ln} | {' ; '.join(exp_ok)}" if ok else " | ".join(fails[:3]) or "missing PASS",
            ok, cdir / "run.log"))
        print(f"[{'PASS' if ok else 'FAIL'}] negative_monitor_{ver}: {pass_ln}", flush=True)


def part_lifecycle(rows, only=None):
    kinds = [
        ("lifecycle_full", "verification/phase36/units/tb_p3_lifecycle.sv",
         "tb_p3_lifecycle", "PASS: tb_p3_lifecycle", True,
         "2 full no-reset txns (distinct inputs/permuted bases, latch swap, busy/held start ignored) + reset in load/inverse/normalize/queue with quiet bus and 4 full recoveries; 6 done pulses"),
        ("lifecycle_ext", "verification/phase36/units/tb_p35_lifecycle_ext.sv",
         "tb_p35_lifecycle_ext", "PASS: tb_p35_lifecycle_ext", True,
         "consecutive txns no reset on distinct inputs/legal nonoverlap bases; same-input repeat; busy start ignored; held start through done no retrigger; earliest legal start on done cycle; exact write/telemetry accounting; no stale output"),
        ("lifecycle_reset", "verification/phase36/units/tb_p35_reset_targets.sv",
         "tb_p35_reset_targets", "PASS: tb_p35_reset_targets", False,
         "four directed reset targets (loader last beat, SM in-flight, CORR in-flight, FIFO unwritten): quiet bus, internal clear, SRAM retained, no ghost/late done, reload+golden recovery; 4 done pulses"),
    ]
    diffs = {
        "sample": (sha(SHARED / "sample" / "expected_e0.mem"), sha(SHARED / "sample" / "expected_e1.mem")),
        "block2_overtake": (sha(SHARED / "block2_overtake" / "expected_e0.mem"),
                            sha(SHARED / "block2_overtake" / "expected_e1.mem")),
    }
    for kind, tbfile, mod, pass_prefix, two, stim in kinds:
        for ver in ("V3", "V4-RH"):
            man = C.load_manifest(ver)
            for e in (0, 1):
                cid = f"r36_{kind}_{ver.lower().replace('-', '')}_e{e}"
                if only and only not in cid:
                    continue
                cdir = EXTRA / f"{kind}_{ver}_e{e}"
                src = C.manifest_source_list(man) + [man["official_sram"], tbfile,
                      "verification/phase36/units/p36_lifecycle_wrappers.sv"]
                top = f"{mod}_e{e}"
                def prep(c, ee=e, tw=two):
                    copy_pair(c, ee, tw)
                comp, sim, text = run_icarus_case(cdir, ver, src, top,
                                                  list(man.get("tb_defines", [])), prep=prep)
                pass_ln = next((l.strip() for l in text.splitlines()
                                if l.strip().startswith(pass_prefix)), "")
                fails = [l.strip() for l in text.splitlines()
                         if l.strip().startswith("FAIL") or "ERROR" in l]
                ok = comp["rc"] == 0 and sim["rc"] == 0 and bool(pass_ln) and not fails
                diff_note = f"expected_e0_e1_differ sample={diffs['sample'][0] != diffs['sample'][1]} block2_overtake={diffs['block2_overtake'][0] != diffs['block2_overtake'][1]}"
                # Attach actual expected hashes and differing-vector evidence to the log.
                with (cdir / "run.log").open("a", encoding="utf-8") as f:
                    f.write(f"\n# EXP_MODE={e} wrapper_top={top} wrapper=verification/phase36/units/p36_lifecycle_wrappers.sv\n")
                    f.write(f"# {diff_note}\n")
                    f.write(f"# sample e0={diffs['sample'][0]} e1={diffs['sample'][1]}\n")
                    f.write(f"# block2_overtake e0={diffs['block2_overtake'][0]} e1={diffs['block2_overtake'][1]}\n")
                    f.write(f"# pass_line={pass_ln}\n")
                targets = [l.strip() for l in text.splitlines()
                           if l.strip().startswith("TARGET ") or l.strip().startswith("NEG_LOADER_OK") or
                           l.strip().startswith("LOADER_")]
                hits = f"wrapper_top={top}, EXP_MODE={e}, {diff_note}"
                rows.append(make_row(
                    cid, ver, (str(e), "1", "1"), "icarus", stim,
                    hits, pass_ln or (" | ".join(fails[:3]) or "missing PASS"), ok, cdir / "run.log"))
                print(f"[{'PASS' if ok else 'FAIL'}] {cid}: {pass_ln} ({sim.get('duration_s')}s)", flush=True)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="all", help="proof|core|lifecycle|all")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    rows = []
    t0 = time.time()
    if args.part in ("proof", "all"):
        part_proof(rows)
    if args.part in ("core", "all"):
        part_core(rows)
    if args.part in ("lifecycle", "all"):
        part_lifecycle(rows, args.only)
    upsert(rows)
    print(f"EXTRA36 done rows_this_run={len(rows)} total_report_rows={REPORT.exists() and sum(1 for _ in REPORT.open(encoding='utf-8'))-1} elapsed={round(time.time()-t0,1)}s", flush=True)


if __name__ == "__main__":
    main()
