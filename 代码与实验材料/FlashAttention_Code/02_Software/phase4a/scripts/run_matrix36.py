#!/usr/bin/env python3
"""Run the Phase 3.6 matrix (106 rows) and emit reports/phase36_matrix.csv."""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common36 as C
import xsim_backend36 as xb

HEADER = (C.ROOT / "qa36" / "result_header.csv").read_text(encoding="utf-8").strip().split(",")


def load_rows():
    with (C.ROOT / "qa36" / "matrix36.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def expected_sha(case: str, exp: int) -> str:
    field = "lut_sha" if int(exp) == 0 else "base2_sha"
    with (C.ROOT / "qa36" / "vectors.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["case"] == case:
                return r[field]
    raise KeyError(case)


def rel(p: Path) -> str:
    return Path(p).resolve().relative_to(C.ROOT.resolve()).as_posix()


def top_for_cfg(cfg: str) -> tuple[bool, str]:
    # cfg is e0p1c1 etc.  The default config uses the untouched formal top;
    # other configs use an explicit parameter wrapper with the same module name.
    if cfg == "e0p1c1":
        return True, ""
    p = f"verification/phase35/thin_tops/flash_attention_top_{cfg}.sv"
    if not (C.ROOT / p).exists():
        raise FileNotFoundError(p)
    return False, p


def compile_cache_key(ver: str, cfg: str, profile: str, kind: str) -> str:
    m = C.load_manifest(ver)
    return f"{ver}_{m['build_id']}_{cfg}_{profile}_{kind}"


def stage_inputs(row: dict, ctx: dict, dest: Path):
    case = row["case"]
    e = int(row["exp"])
    C.inputs_for_case(case, e, dest)
    # Verify the copied inputs match the frozen QA digests.
    vec = {r["case"]: r for r in csv.DictReader((C.ROOT / "qa36" / "vectors.csv").open(encoding="utf-8-sig", newline=""))}[case]
    for nm in ("q", "k", "v"):
        if C.words_digest(dest / f"{nm}.mem") != vec[f"{nm}_sha"]:
            raise AssertionError(f"input digest mismatch {case} {nm}")
    exp_sha = expected_sha(case, e)
    if C.words_digest(dest / "expected.mem") != exp_sha:
        raise AssertionError(f"expected digest mismatch {case} e{e}")
    return exp_sha


def verify_rtl_hashes(manifest: dict, where: str) -> None:
    for rel, want in manifest["source_sha256"].items():
        got = C.sha256_file(C.ROOT / rel)
        if got != want:
            raise RuntimeError(f"{where}: source hash mismatch {rel}: {got} != {want}")


def parse_official_output(path: Path) -> str:
    return C.words_digest(path)


def run_row(row: dict, compiled: dict, build_dir: Path, reuse: bool = False,
            keep_snapshot: bool = False) -> dict:
    ver = row["version"]
    sim = row["sim"]
    case = row["case"]
    e, p, c = int(row["exp"]), int(row["prefetch"]), int(row["cross"])
    profile = row["profile"]
    stress = profile == "stress"
    cfg = f"e{e}p{p}c{c}"
    row_id = f"{ver}_{sim}_{case}_e{e}p{p}c{c}_{profile}"
    row_dir = C.ROOT / "runs" / "matrix" / row_id
    result_path = row_dir / "row_result.json"
    if reuse and result_path.exists():
        rr = json.loads(result_path.read_text(encoding="utf-8"))
        if rr.get("result", {}).get("status") == "PASS" and (row_dir / "build" / "rtl_output.mem").exists():
            print(f"[reuse] {row_id} PASS cycles={rr['result']['cycles']}", flush=True)
            return rr["result"]
    if row_dir.exists():
        shutil.rmtree(row_dir)
    row_dir.mkdir(parents=True)
    build = row_dir / "build"
    build.mkdir()
    manifest = C.load_manifest(ver)
    verify_rtl_hashes(manifest, row_id)
    exp_sha = stage_inputs(row, {}, build)
    commands = []
    header_common = (f"Phase 3.6 version={ver}({C.VER_NAME[ver]}) manifest={ver}.json "
                     f"build_id={manifest['build_id']} formal_top={manifest['formal_top']} "
                     f"exp={e} prefetch={p} cross={c} profile={profile} case={case}")

    # ---------------- custom self-checking monitor ----------------
    tb_sources = (list(manifest["rtl_sources"]) + [manifest["official_sram"],
                  "verification/phase35/tb_p35_full.sv", "verification/phase35/p35_cfg_wrappers.sv"])
    defines = list(manifest.get("tb_defines", []))
    top = f"tb_p3_stress_{cfg}" if stress else f"tb_p3_{cfg}"
    extra_plus = f"+STRESS={1 if stress else 0}"
    want_bus = (case == "sample" and ver in ("V3", "V4-R", "V4-H", "V4-RH") and p == 1 and c == 1
                and sim == "icarus")
    if want_bus:
        extra_plus += " +BUS=1 +TRACE=1 +CYCLES=1"
    if sim == "icarus":
        key = compile_cache_key(ver, cfg, profile, "custom")
        if key not in compiled:
            vvp = build_dir / f"{key}.vvp"
            comp = C.compile_icarus(vvp, tb_sources, top, defines)
            compiled[key] = {"vvp": vvp, "comp": comp, "cmd": comp["cmd_echo"], "top": top,
                             "sources": tb_sources, "defines": defines}
            (build_dir / f"{key}.compile.log").write_text(
                f"# {header_common}\n# custom compile top={top} defines={defines}\n"
                f"# cmd: {comp['cmd_echo']}\n# rc={comp['rc']} duration_s={comp['duration_s']} timed_out={comp['timed_out']}\n"
                f"--- stdout ---\n{comp['stdout']}\n--- stderr ---\n{comp['stderr']}\n", encoding="utf-8")
        info = compiled[key]
        comp = info["comp"]
        if comp["rc"] != 0:
            raise RuntimeError(f"custom compile failed rc={comp['rc']}: {comp['stderr'][-1000:]}")
        shutil.copy2(build_dir / f"{key}.compile.log", row_dir / "compile_custom.log")
        simr = C.run_icarus(info["vvp"], row_dir, extra_plus, timeout=600)
        C.write_sim_log(row_dir / "sim_custom.log",
                        f"{header_common}; custom Icarus top={top} plusargs='{extra_plus}'", simr)
        commands.append({"step": "custom_compile", "cmd": comp["cmd_echo"], "rc": comp["rc"]})
        commands.append({"step": "custom_sim", "cmd": simr["cmd"], "rc": simr["rc"],
                         "duration_s": simr["duration_s"], "timed_out": simr["timed_out"]})
        custom_text = (f"# === source: custom_monitor tb_p35_full.sv (Icarus) ===\n"
                       f"# {header_common}\n# top={top} plusargs='{extra_plus}'\n"
                       f"# cmd: {simr['cmd']}\n# rc={simr['rc']}\n"
                       f"--- stdout ---\n{simr['stdout']}\n--- stderr ---\n{simr['stderr']}\n")
    else:
        sources = [C.ROOT / s for s in tb_sources]
        cdir = row_dir / "custom_xsim"
        cdir.mkdir()
        for f in ("q.mem", "k.mem", "v.mem", "expected.mem"):
            shutil.copy2(build / f, cdir / f) if False else None
        # compile_run expects build/ as a child of case_dir
        (cdir / "build").mkdir()
        for f in ("q.mem", "k.mem", "v.mem", "expected.mem"):
            shutil.copy2(build / f, cdir / "build" / f)
        comp, simr, _ = xb.compile_run(
            cdir, sources, [top], defines, run_sim=True, run_timeout=900,
            compile_timeout=600, commands=commands,
            step=f"matrix_custom_{ver}_{cfg}_{profile}", log_prefix="custom_xsim")
        if comp["rc"] != 0 or simr is None or simr["rc"] != 0:
            raise RuntimeError(f"custom XSim failed comp={comp['rc']} sim={None if simr is None else simr['rc']} see {cdir}")
        # Move build outputs up into the row build directory for the shared row layout.
        for f in ("rtl_output.mem", "summary.txt", "cycles.csv", "trace.txt", "bus_trace.csv"):
            srcf = cdir / "build" / f
            if srcf.exists():
                shutil.copy2(srcf, build / f)
        if (cdir / "build" / "window.vcd").exists():
            shutil.copy2(cdir / "build" / "window.vcd", row_dir / "window.vcd")
        if (cdir / "xsim.dir").exists():
            # keep only an auditable snapshot summary in the delivered archive
            snap = cdir / "xsim.dir" / xb.SNAPSHOT
            listing = []
            if snap.exists():
                for pth in sorted(snap.rglob("*")):
                    if pth.is_file():
                        listing.append(f"{pth.relative_to(cdir).as_posix()} {pth.stat().st_size}")
            (row_dir / "xsim_snapshot.txt").write_text(
                f"# elaborated snapshot={xb.SNAPSHOT} top={top} defines={defines}\n" +
                "\n".join(listing) + "\n", encoding="utf-8")
            if not keep_snapshot:
                shutil.rmtree(cdir / "xsim.dir", ignore_errors=True)
        if (cdir / "000_xsim_defines.vh").exists():
            shutil.copy2(cdir / "000_xsim_defines.vh", row_dir / "000_xsim_defines.vh")
        if (cdir / "xsim_run_info.json").exists():
            shutil.copy2(cdir / "xsim_run_info.json", row_dir / "xsim_run_info.json")
        import verify_manifest36 as VM
        VM.verify_staged(manifest, cdir)
        for nm in ("custom_xsim.compile.log", "custom_xsim.sim.log"):
            if (cdir / nm).exists():
                shutil.copy2(cdir / nm, row_dir / nm)
        compile_log = (cdir / "custom_xsim.compile.log").read_text(encoding="utf-8", errors="replace") if (cdir / "custom_xsim.compile.log").exists() else ""
        sim_log = (cdir / "custom_xsim.sim.log").read_text(encoding="utf-8", errors="replace") if (cdir / "custom_xsim.sim.log").exists() else ""
        (row_dir / "compile_custom.log").write_text(
            f"# {header_common}; XSim compile/elab top={top} defines={defines}\n" + compile_log,
            encoding="utf-8")
        custom_text = (f"# === source: custom_monitor tb_p35_full.sv (XSim 2018.1) ===\n"
                       f"# {header_common}\n# top={top} defines={defines}\n" + sim_log)
        # use displayed stdout from sim log for PASS parsing
        simr = {"rc": simr["rc"]}

    # Parse custom results.
    summary = C.parse_summary(build / "summary.txt")
    sim_raw = (row_dir / "sim_custom.log").read_text(encoding="utf-8", errors="replace") if (row_dir / "sim_custom.log").exists() else custom_text
    mon = C.parse_monitor_pass(custom_text)
    if not mon:
        # XSim sim log nests stdout; parse directly from full text
        mon = C.parse_monitor_pass(sim_raw)
    if summary.get("status") != "PASS" or mon is None:
        raise RuntimeError(f"custom monitor failed: summary={summary.get('status')} mon={mon}")
    me, mp, mc, ms, mcyc = mon
    if (me, mp, mc, ms) != (e, p, c, 1 if stress else 0):
        raise RuntimeError(f"monitor params mismatch {mon} vs {(e,p,c,stress)}")
    cycles = int(summary["cycles"])
    if cycles != mcyc:
        raise RuntimeError(f"summary cycles {cycles} != monitor {mcyc}")
    if not (0 < cycles < 100000):
        raise RuntimeError(f"invalid cycles {cycles}")
    # wait_cycles in Phase 3 is ST_GROUP_WAIT + ST_FINAL_WAIT; reject 0 in normal run.
    if summary.get("assert_err", "0") not in ("0", ""):
        raise RuntimeError("assertion errors reported")

    official_text = ""
    official_dir = row_dir / "official"
    exp_cycles_official = None
    if case == "sample" and profile == "normal":
        official_dir.mkdir()
        obuild = official_dir / "build"
        obuild.mkdir()
        for f in ("q.mem", "k.mem", "v.mem", "expected.mem"):
            shutil.copy2(build / f, obuild / f)
        use_formal, thin_top = top_for_cfg(cfg)
        osrc = C.manifest_source_list(manifest, include_formal_top=use_formal, include_official_sram=True)
        if not use_formal:
            osrc.append(thin_top)
        osrc.append(manifest["official_tb"])
        if sim == "icarus":
            okey = f"official_{ver}_{manifest['build_id']}_{cfg}"
            if okey not in compiled:
                vvp = build_dir / f"{okey}.vvp"
                comp = C.compile_icarus(vvp, osrc, "tb_flash_attention", [])
                compiled[okey] = {"vvp": vvp, "comp": comp, "cmd": comp["cmd_echo"]}
                (build_dir / f"{okey}.compile.log").write_text(
                    f"# {header_common}; official TB compile top=tb_flash_attention cfg={cfg}\n"
                    f"# cmd: {comp['cmd_echo']}\n# rc={comp['rc']}\n"
                    f"--- stdout ---\n{comp['stdout']}\n--- stderr ---\n{comp['stderr']}\n", encoding="utf-8")
            oinfo = compiled[okey]
            if oinfo["comp"]["rc"] != 0:
                raise RuntimeError(f"official compile failed: {oinfo['comp']['stderr'][-1000:]}")
            shutil.copy2(build_dir / f"{okey}.compile.log", official_dir / "compile_official.log")
            osim = C.run_icarus(oinfo["vvp"], official_dir, "", timeout=600)
            C.write_sim_log(official_dir / "sim_official.log",
                            f"{header_common}; official tb_flash_attention.v (Icarus) cfg={cfg}", osim)
            commands.append({"step": "official_sim", "cmd": osim["cmd"], "rc": osim["rc"]})
            official_text = (f"# === source: official unmodified tb_flash_attention.v + simple_sram_8port.v (Icarus) ===\n"
                             f"# {header_common}; cfg={cfg}; top_file={manifest['formal_top'] if use_formal else thin_top}\n"
                             f"# cmd: {osim['cmd']}\n# rc={osim['rc']}\n"
                             f"--- stdout ---\n{osim['stdout']}\n--- stderr ---\n{osim['stderr']}\n")
        else:
            osrc_abs = [C.ROOT / s for s in osrc]
            comp, osim, _ = xb.compile_run(
                official_dir, osrc_abs, ["tb_flash_attention"], [], run_sim=True,
                run_timeout=900, compile_timeout=600, commands=commands,
                step=f"matrix_official_{ver}_{cfg}", log_prefix="official_xsim")
            if comp["rc"] != 0 or osim is None or osim["rc"] != 0:
                raise RuntimeError(f"official XSim failed comp={comp['rc']} sim={None if osim is None else osim['rc']}")
            import verify_manifest36 as VM
            VM.verify_staged(manifest, official_dir)
            if (official_dir / "xsim.dir").exists():
                snap = official_dir / "xsim.dir" / xb.SNAPSHOT
                listing = []
                if snap.exists():
                    for pth in sorted(snap.rglob("*")):
                        if pth.is_file():
                            listing.append(f"{pth.relative_to(official_dir).as_posix()} {pth.stat().st_size}")
                (official_dir / "xsim_snapshot.txt").write_text(
                    f"# elaborated snapshot={xb.SNAPSHOT} top=tb_flash_attention cfg={cfg}\n" +
                    "\n".join(listing) + "\n", encoding="utf-8")
                if not keep_snapshot:
                    shutil.rmtree(official_dir / "xsim.dir", ignore_errors=True)
            olog = (official_dir / "official_xsim.sim.log").read_text(encoding="utf-8", errors="replace")
            official_text = (f"# === source: official unmodified tb_flash_attention.v + simple_sram_8port.v (XSim 2018.1) ===\n"
                             f"# {header_common}; cfg={cfg}\n" + olog)
        ocyc = C.parse_official_pass(official_text)
        if ocyc is None:
            raise RuntimeError(f"official PASS missing: {official_text[-800:]}")
        exp_cycles_official = ocyc
        if ocyc != cycles:
            raise RuntimeError(f"official cycles {ocyc} != monitor cycles {cycles}")
        oout = official_dir / "build" / "rtl_output.mem"
        if not oout.exists() or C.words_digest(oout) != exp_sha:
            raise RuntimeError("official TB output mismatch/missing")
        # preserve official objective already checked; raw merged log below

    out_mem = build / "rtl_output.mem"
    if not out_mem.exists():
        raise RuntimeError("missing custom output mem")
    out_sha = C.words_digest(out_mem)
    if out_sha != exp_sha:
        raise RuntimeError(f"output digest mismatch {out_sha} != {exp_sha}")
    # Required counters from summary.
    expect_counts = {"read_q": 64, "read_k": 128, "read_v": 128, "writes": 64,
                     "unique_words": 512, "mac": 16384, "mismatches": 0}
    for k, val in expect_counts.items():
        if int(summary.get(k, -999)) != val:
            raise RuntimeError(f"counter {k}={summary.get(k)} expected {val}")
    if int(summary.get("errors_dut", -999)) != 0 or int(summary.get("protocol_errors", -999)) != 0:
        raise RuntimeError("DUT/protocol errors nonzero")
    # merged raw log preserving source boundary
    runlog = (f"# {header_common}\n"
              f"# manifest build_id={manifest['build_id']}; version={ver}/{C.VER_NAME[ver]}\n"
              + custom_text + "\n" + (official_text + "\n" if official_text else "")
              + "--- custom summary ---\n"
              + (build / "summary.txt").read_text(encoding="utf-8", errors="replace") + "\n")
    # For Icarus custom sim log was already written separately; also include it in run.log.
    if sim == "icarus":
        simlog_text = (row_dir / "sim_custom.log").read_text(encoding="utf-8", errors="replace")
        if simlog_text not in runlog:
            runlog = (f"# {header_common}\n# manifest build_id={manifest['build_id']}\n"
                      + simlog_text + "\n" + (official_text + "\n" if official_text else "")
                      + "--- custom summary ---\n"
                      + (build / "summary.txt").read_text(encoding="utf-8", errors="replace") + "\n")
    (row_dir / "run.log").write_text(runlog, encoding="utf-8", newline="\n")
    # re-parse inside final run.log
    if C.parse_monitor_pass(runlog) != (e, p, c, 1 if stress else 0, cycles):
        raise RuntimeError("merged log monitor PASS mismatch")
    if case == "sample" and profile == "normal":
        if f"PASS: all 512 output words match golden ({cycles} compute cycles)" not in runlog:
            raise RuntimeError("merged log official PASS mismatch")

    result = {
        "version": ver, "sim": sim, "case": case, "exp": str(e), "prefetch": str(p),
        "cross": str(c), "profile": profile, "status": "PASS", "cycles": str(cycles),
        "read_q": str(summary["read_q"]), "read_k": str(summary["read_k"]),
        "read_v": str(summary["read_v"]), "writes": str(summary["writes"]),
        "unique_words": str(summary["unique_words"]), "mac": str(summary["mac"]),
        "mismatches": str(summary["mismatches"]),
        "q_path": rel(C.SHARED / case / "q.mem"),
        "k_path": rel(C.SHARED / case / "k.mem"),
        "v_path": rel(C.SHARED / case / "v.mem"),
        "output_path": rel(out_mem), "log_path": rel(row_dir / "run.log"),
    }
    info = {"row": row, "result": result, "commands": commands,
            "row_dir": rel(row_dir), "summary": summary,
            "official_cycles": exp_cycles_official}
    (row_dir / "row_result.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"[PASS] {row_id} cycles={cycles}"
          + (f" official={exp_cycles_official}" if exp_cycles_official else "")
          + (" bus" if want_bus else ""), flush=True)
    return result


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--only-version", default=None)
    ap.add_argument("--only-sim", default=None)
    ap.add_argument("--only-case", default=None)
    ap.add_argument("--only-profile", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--only-row", default=None)
    ap.add_argument("--shard-index", type=int, default=0)
    ap.add_argument("--shard-count", type=int, default=1)
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--keep-snapshot", action="store_true")
    args = ap.parse_args()
    rows = load_rows()
    if len(rows) != 106:
        raise SystemExit(f"matrix36.csv has {len(rows)} rows, expected 106")
    build_dir = C.ROOT / "runs" / f"_build36_p{os.getpid()}"
    build_dir.mkdir(parents=True, exist_ok=True)
    compiled = {}
    results = []
    failures = []
    selected = 0
    t0 = time.time()
    for idx, row in enumerate(rows):
        rid = f"{row['version']}_{row['sim']}_{row['case']}_e{row['exp']}p{row['prefetch']}c{row['cross']}_{row['profile']}"
        if args.only_row and rid != args.only_row:
            continue
        if args.only_version and row["version"] != args.only_version:
            continue
        if args.only_sim and row["sim"] not in args.only_sim.split(","):
            continue
        if args.only_case and row["case"] != args.only_case:
            continue
        if args.only_profile and row["profile"] != args.only_profile:
            continue
        if args.limit is not None and selected >= args.limit:
            break
        if (selected % args.shard_count) != args.shard_index:
            selected += 1
            continue
        selected += 1
        try:
            res = run_row(row, compiled, build_dir, reuse=args.reuse,
                          keep_snapshot=args.keep_snapshot)
            results.append(res)
        except Exception as exc:
            row_id = f"{row['version']}_{row['sim']}_{row['case']}_e{row['exp']}p{row['prefetch']}c{row['cross']}_{row['profile']}"
            row_dir = C.ROOT / "runs" / "matrix" / row_id
            row_dir.mkdir(parents=True, exist_ok=True)
            (row_dir / "row_error.txt").write_text(str(exc) + "\n", encoding="utf-8")
            print(f"[FAIL] {row_id}: {exc}", flush=True)
            failures.append({"row_id": row_id, "error": str(exc)})
            results.append({k: "" for k in HEADER} | {
                "version": row["version"], "sim": row["sim"], "case": row["case"],
                "exp": row["exp"], "prefetch": row["prefetch"], "cross": row["cross"],
                "profile": row["profile"], "status": "FAIL"})
    # Merge every completed row_result.json so filtered/parallel invocations
    # still produce one canonical report in matrix order.
    out_csv = C.ROOT / "reports" / "phase36_matrix.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    merged = []
    for row in rows:
        rid = f"{row['version']}_{row['sim']}_{row['case']}_e{row['exp']}p{row['prefetch']}c{row['cross']}_{row['profile']}"
        rp = C.ROOT / "runs" / "matrix" / rid / "row_result.json"
        if rp.exists():
            r = json.loads(rp.read_text(encoding="utf-8"))["result"]
        else:
            r = {k: "" for k in HEADER}
            r.update({"version": row["version"], "sim": row["sim"], "case": row["case"],
                      "exp": row["exp"], "prefetch": row["prefetch"], "cross": row["cross"],
                      "profile": row["profile"], "status": "NOT_RUN"})
        merged.append(r)
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        for r in merged:
            w.writerow({k: r.get(k, "") for k in HEADER})
    summary = {"rows_selected": selected, "rows_total": len(merged),
               "rows_pass_total": sum(1 for r in merged if r["status"] == "PASS"),
               "rows_not_run": sum(1 for r in merged if r["status"] == "NOT_RUN"),
               "pass": sum(1 for r in results if r["status"] == "PASS"),
               "fail": len(failures), "failures": failures,
               "duration_s": round(time.time() - t0, 2), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    (C.ROOT / "runs" / f"matrix_run_summary_{args.only_version or 'all'}_{args.only_sim or 'all'}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"DONE selected={selected} pass={summary['pass']} fail={summary['fail']} total_pass={summary['rows_pass_total']}/{len(merged)} "
          f"elapsed={summary['duration_s']}s -> {out_csv}", flush=True)
    if failures and args.only_version is None and args.only_sim is None and args.only_case is None and args.only_profile is None and args.limit is None and args.only_row is None:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
