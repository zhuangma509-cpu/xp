#!/usr/bin/env python3
"""Phase-3.6.1 functional recheck and recommended-RTL smoke from a fresh extraction.

- verifies the frozen Phase-3.6 review zip SHA-256
- extracts it to a fresh short directory
- runs the original manifest verifier and qa36/check36.py (old-evidence recheck)
- reruns the original 12 compare36.py pairs and byte-compares cycles.csv
- clean-compiles V4-RH LUT official sample and BASE2 stress on Icarus and XSim
  from the extracted frozen RTL (1059/1233 cycles, 512 output words, zero mismatch)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

EXPECTED_ZIP_SHA = "3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae"
EXPECTED_ZIP_ENTRIES = 4623
PY = sys.executable


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def words_digest(p: Path) -> str:
    toks = p.read_text(encoding="ascii").split()
    if len(toks) != 512 or not all(len(t) == 4 for t in toks):
        raise ValueError(f"invalid 512x4hex memory file: {p}")
    return hashlib.sha256(bytes.fromhex("".join(toks))).hexdigest()


def run_logged(cmd: list[str], cwd: Path, out_log: Path, timeout: int = 1800) -> dict:
    t0 = time.time()
    r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    elapsed = round(time.time() - t0, 2)
    out_log.parent.mkdir(parents=True, exist_ok=True)
    out_log.write_text(
        f"# cwd: {cwd}\n# cmd: {cmd}\n# rc={r.returncode} elapsed_s={elapsed}\n"
        f"--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}\n", encoding="utf-8")
    return {"rc": r.returncode, "elapsed_s": elapsed, "stdout": r.stdout, "stderr": r.stderr}


def copy_evidence(src: Path, dst: Path) -> int:
    skip_dirs = {"xsim.dir", "__pycache__", ".Xil", "_build"}
    skip_suffix = {".pb", ".jou", ".str", ".wdb", ".vvp", ".dcp", ".bit"}
    n = 0
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if set(rel.parts) & skip_dirs or p.suffix.lower() in skip_suffix:
            continue
        if p.is_file():
            q = dst / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, q)
            n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase36-zip", required=True)
    ap.add_argument("--expected-sha", default=EXPECTED_ZIP_SHA)
    ap.add_argument("--work", required=True, help="fresh directory for extraction")
    ap.add_argument("--out", required=True, help="fresh directory for evidence")
    a = ap.parse_args()
    zpath, work, out = Path(a.phase36_zip), Path(a.work), Path(a.out)
    if not zpath.is_file():
        print("ERROR missing zip", file=sys.stderr); return 2
    if work.exists() and any(work.iterdir()):
        print(f"ERROR work not empty: {work}", file=sys.stderr); return 2
    if out.exists() and any(out.iterdir()):
        print(f"ERROR out not empty: {out}", file=sys.stderr); return 2
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    zsha = sha256_file(zpath)
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        dups = sorted({n for n in names if names.count(n) > 1})
        unsafe = [n for n in names if n.startswith(("/", "\\")) or ".." in Path(n).parts or ":" in n]
        z.extractall(work)
    root = work
    # Support both flat root and single-wrapper extraction.
    if not (root / "qa36" / "check36.py").is_file():
        subs = [d for d in root.iterdir() if d.is_dir()]
        if len(subs) == 1 and (subs[0] / "qa36" / "check36.py").is_file():
            root = subs[0]
    env = [
        f"time={started}", f"python={sys.version.split()[0]} executable={PY}",
        f"zip={zpath}", f"zip_size={zpath.stat().st_size}", f"zip_sha256={zsha}",
        f"zip_entries={len(names)}", f"duplicate_entries={dups}", f"unsafe_entries={unsafe}",
        f"extracted_root={root}",
    ]
    (out / "env.log").write_text("\n".join(env) + "\n", encoding="utf-8")
    zip_ok = (zsha == a.expected_sha and len(names) == EXPECTED_ZIP_ENTRIES and not dups and not unsafe)
    # Static frozen-source and matrix evidence checks.
    vm = run_logged([PY, str(root / "scripts" / "verify_manifest36.py")], root,
                    out / "verify_manifest36.log")
    ck = run_logged([PY, str(root / "qa36" / "check36.py"), "."], root, out / "check36.log")
    # Original 12 compare36 pairs (old-evidence recheck).
    rows = list(csv.DictReader((root / "reports" / "diff36.csv").open(encoding="utf-8-sig")))
    pair_results = []
    pairs_out = out / "compare36_pairs"
    pairs_out.mkdir(parents=True, exist_ok=True)
    for row in rows:
        pid = row["pair_id"]
        cycle_limit = row["cycle_limit"]
        pdir = root / (row.get("build_dir") or f"runs/diff36/pairs/{pid}")
        ref, cand = pdir / "ref", pdir / "cand"
        log = pairs_out / f"{pid}.log"
        res = run_logged([PY, str(root / "qa36" / "compare36.py"), str(ref), str(cand), str(cycle_limit)],
                         root, log, timeout=600)
        cycles_identical = (sha256_file(ref / "cycles.csv") == sha256_file(cand / "cycles.csv"))
        out_identical = (sha256_file(ref / "rtl_output.mem") == sha256_file(cand / "rtl_output.mem"))
        ok = (res["rc"] == 0 and f"OK bus {cycle_limit}" in res["stdout"] and "OK events 324" in res["stdout"]
              and cycles_identical and out_identical)
        pair_results.append({
            "pair_id": pid, "version": row["version"], "exp": row["exp"], "profile": row["profile"],
            "cycle_limit": cycle_limit, "rc": res["rc"], "elapsed_s": res["elapsed_s"],
            "cycles_csv_identical": cycles_identical, "rtl_output_mem_identical": out_identical,
            "stdout": " | ".join(x.strip() for x in res["stdout"].splitlines() if x.strip()),
            "result": "PASS" if ok else "FAIL", "log": str(log),
            "source_kind": "phase36_frozen_old_evidence_recheck",
            "note": "rerun compare36.py on frozen Phase-3.6 pair outputs; not a new simulation",
        })
    with (out / "compare36_recheck.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(pair_results[0].keys()))
        w.writeheader(); w.writerows(pair_results)
    # Recommended original RTL smoke: V4-RH LUT official sample + BASE2 stress, Icarus + XSim.
    vec = {r["case"]: r for r in csv.DictReader((root / "qa36" / "vectors.csv").open(encoding="utf-8-sig", newline=""))}
    smoke_cases = [
        ("V4-RH_lut_official_sample_icarus", "V4-RH_icarus_sample_e0p1c1_normal", 1059, 0, "normal", "icarus"),
        ("V4-RH_base2_stress_icarus", "V4-RH_icarus_sample_e1p1c1_stress", 1233, 1, "stress", "icarus"),
        ("V4-RH_lut_official_sample_xsim", "V4-RH_xsim_sample_e0p1c1_normal", 1059, 0, "normal", "xsim"),
        ("V4-RH_base2_stress_xsim", "V4-RH_xsim_sample_e1p1c1_stress", 1233, 1, "stress", "xsim"),
    ]
    smoke_meta = []
    for label, row_id, cycles_exp, exp, profile, sim in smoke_cases:
        dst = out / "smoke" / label
        dst.mkdir(parents=True, exist_ok=True)
        row_dir = root / "runs" / "matrix" / row_id
        if row_dir.exists():
            shutil.rmtree(row_dir)
        for p in (root / "runs").glob("_build36_p*"):
            shutil.rmtree(p, ignore_errors=True)
        cmd = [PY, str(root / "scripts" / "run_matrix36.py"), "--only-row", row_id]
        t0 = time.time()
        r = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=1800)
        elapsed = round(time.time() - t0, 2)
        (dst / "runner.stdout.log").write_text(r.stdout, encoding="utf-8", errors="replace")
        (dst / "runner.stderr.log").write_text(r.stderr, encoding="utf-8", errors="replace")
        (dst / "command.txt").write_text(
            f"cwd={root}\nargv={cmd}\nrc={r.returncode}\nelapsed_s={elapsed}\n", encoding="utf-8")
        ncopy = copy_evidence(row_dir, dst / "row") if row_dir.exists() else 0
        rr = row_dir / "row_result.json"
        res = json.loads(rr.read_text(encoding="utf-8")) if rr.exists() else {}
        result = res.get("result", {})
        logp = row_dir / "run.log"
        login = logp.read_text(encoding="utf-8", errors="replace") if logp.exists() else ""
        official_line_required = (profile == "normal" and exp == 0)
        official_ok = f"PASS: all 512 output words match golden ({cycles_exp} compute cycles)" in login
        monitor_ok = f"PASS: exp={exp} prefetch=1 cross=1 stress={1 if profile == 'stress' else 0} cycles={cycles_exp}" in login
        expected_sha = vec["sample"]["lut_sha" if exp == 0 else "base2_sha"]
        out_mem = row_dir / "build" / "rtl_output.mem"
        out_digest = words_digest(out_mem) if out_mem.exists() else ""
        output_ok = (out_digest == expected_sha)
        # run_matrix36.py invokes the official golden TB only for sample/normal rows.
        # Stress rows are checked by the self-checking monitor (512 words zero mismatch)
        # plus independent 512-word output digest equality against qa36/vectors.csv.
        ok = (r.returncode == 0 and result.get("status") == "PASS"
              and int(result.get("cycles", -1)) == cycles_exp
              and int(result.get("mismatches", -1)) == 0 and monitor_ok and output_ok
              and (official_ok if official_line_required else True))
        meta = {
            "label": label, "row_id": row_id, "sim": sim, "exp": exp, "profile": profile,
            "expected_cycles": cycles_exp, "runner_rc": r.returncode, "elapsed_s": elapsed,
            "build_id": "p36-joint-590ef4d17082", "result": result,
            "official_512_words_pass": official_ok if official_line_required else None,
            "official_512_words_required": official_line_required,
            "output_512_words_digest": out_digest, "expected_output_sha": expected_sha,
            "output_512_words_match_expected": output_ok,
            "monitor_pass": monitor_ok,
            "evidence_files_copied": ncopy, "pass": ok,
        }
        (dst / "smoke_summary.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        smoke_meta.append(meta)
        print(f"[smoke] {label} rc={r.returncode} status={result.get('status')} cycles={result.get('cycles')} elapsed={elapsed}s", flush=True)
    all_ok = (zip_ok and vm["rc"] == 0 and ck["rc"] == 0
              and all(p["result"] == "PASS" for p in pair_results)
              and all(s["pass"] for s in smoke_meta))
    summary = {
        "started": started, "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "phase36_zip": str(zpath), "phase36_zip_sha256": zsha, "phase36_zip_entries": len(names),
        "duplicate_entries": dups, "unsafe_entries": unsafe, "zip_sha_entries_ok": zip_ok,
        "extracted_root": str(root), "verify_manifest36_rc": vm["rc"], "check36_rc": ck["rc"],
        "check36_stdout": ck["stdout"],
        "compare36_pairs_total": len(pair_results),
        "compare36_pairs_pass": sum(1 for p in pair_results if p["result"] == "PASS"),
        "smoke_total": len(smoke_meta), "smoke_pass": sum(1 for s in smoke_meta if s["pass"]),
        "all_pass": all_ok,
        "note": ("check36 and 12 compare36 pairs are old-evidence rechecks on the frozen Phase-3.6 extraction; "
                 "the 4 smokes are fresh RTL compilations from the same frozen extraction for recommended V4-RH. "
                 "RTL smoke does not prove full behavior of the implemented netlist."),
    }
    (out / "recheck361_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("zip_sha_entries_ok", "verify_manifest36_rc", "check36_rc",
                                              "compare36_pairs_total", "compare36_pairs_pass",
                                              "smoke_total", "smoke_pass", "all_pass")}, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
