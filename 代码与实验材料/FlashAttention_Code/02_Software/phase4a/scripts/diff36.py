#!/usr/bin/env python3
"""Phase-3.6 12-pair cycle diff and key-window VCD evidence.

Uses the Icarus matrix sample runs (P=C=1, E0/E1, normal/stress) that were
executed with +BUS=1 +TRACE=1 +CYCLES=1. Copies the raw traces per pair,
runs qa36/compare36.py, adds an exact per-cycle CSV comparison, and preserves
first-failure +/-8 context if any difference is found. Also generates narrow
key-window VCDs for all four versions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import common36 as C  # noqa: E402

DIFF = ROOT / "runs" / "diff36"
REPORT = ROOT / "reports" / "diff36.csv"
VCD_REPORT = ROOT / "reports" / "diff36_vcds.csv"
HEADER = ["pair_id", "version", "ref_version", "exp", "profile", "cycle_limit", "compare_rc",
          "bus_ok", "events_ok", "cycles_csv_identical", "bus_rows", "event_count",
          "result", "first_failure", "context_path", "log_path", "build_dir"]
VCD_HEADER = ["version", "window", "profile", "stress", "start_cycle", "end_cycle", "event_cycle",
              "vcd_path", "log_path", "vcd_bytes"]
CONTEXT_COLS = ["cycle", "state", "loader_loading", "loader_ext_en", "loader_beat", "loader_kind",
                "loader_blk", "fifo_count", "fifo_reserved", "corr_inflight", "out_valid",
                "out_ready", "wr_grant", "wr_mode", "wr_qb", "wr_f", "wr_row", "wr_addr",
                "vpu_in_valid", "vpu_in_ready", "vpu_out_valid", "ev_corr", "ev_merge"]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_build(src: Path, dst: Path):
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for nm in ("bus_trace.csv", "trace.txt", "cycles.csv", "rtl_output.mem", "summary.txt"):
        if (src / nm).exists():
            shutil.copy2(src / nm, dst / nm)


def first_csv_diff(a: Path, b: Path):
    with a.open(encoding="utf-8-sig", newline="") as f:
        ra = list(csv.reader(f))
    with b.open(encoding="utf-8-sig", newline="") as f:
        rb = list(csv.reader(f))
    if ra == rb:
        return None, 0
    for i in range(max(len(ra), len(rb))):
        if i >= len(ra) or i >= len(rb) or ra[i] != rb[i]:
            return i, len(ra)
    return None, len(ra)


def write_context(ref_b: Path, cand_b: Path, pair_dir: Path, first_diff_cycles: int | None):
    if first_diff_cycles is None:
        return ""
    rows_c = {}
    for name, path in (("ref_cycles.csv", ref_b / "cycles.csv"), ("cand_cycles.csv", cand_b / "cycles.csv")):
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows_c[name] = list(csv.DictReader(f))
    ref = rows_c.get("ref_cycles.csv", [])
    cand = rows_c.get("cand_cycles.csv", [])
    if not ref or not cand:
        return ""
    # find first cycle where the row dicts differ
    first_cycle = None
    for r, c in zip(ref, cand):
        if r != c:
            try:
                first_cycle = int(r.get("cycle", 0))
            except Exception:
                first_cycle = 0
            break
    if first_cycle is None:
        try:
            first_cycle = int(first_diff_cycles) + 1
        except Exception:
            first_cycle = 1
    lo, hi = max(1, first_cycle - 8), first_cycle + 8
    out = pair_dir / "failure_context.csv"
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["side", "cycle_offset"] + CONTEXT_COLS)
        for side, rows in (("ref", ref), ("cand", cand)):
            for r in rows:
                try:
                    cy = int(r.get("cycle", 0))
                except Exception:
                    continue
                if lo <= cy <= hi:
                    w.writerow([side, cy - first_cycle] + [r.get(c, "") for c in CONTEXT_COLS])
    (pair_dir / "first_failure.txt").write_text(
        f"first_diff_cycle={first_cycle} context_window={lo}..{hi} context=failure_context.csv\n", encoding="utf-8")
    return str(out.relative_to(ROOT).as_posix())


def run_pairs():
    rows_out = []
    versions = ["V4-R", "V4-H", "V4-RH"]
    for ver in versions:
        for exp in (0, 1):
            for prof in ("normal", "stress"):
                pair_id = f"{ver}_e{exp}_{prof}"
                pair_dir = DIFF / "pairs" / pair_id
                pair_dir.mkdir(parents=True, exist_ok=True)
                v3_row = ROOT / "runs" / "matrix" / f"V3_icarus_sample_e{exp}p1c1_{prof}"
                cd_row = ROOT / "runs" / "matrix" / f"{ver}_icarus_sample_e{exp}p1c1_{prof}"
                ref_b = pair_dir / "ref"
                cand_b = pair_dir / "cand"
                copy_build(v3_row / "build", ref_b)
                copy_build(cd_row / "build", cand_b)
                for nm, srcp in (("ref_source_run.log", v3_row / "run.log"), ("cand_source_run.log", cd_row / "run.log")):
                    if srcp.exists():
                        shutil.copy2(srcp, pair_dir / nm)
                rr = json.loads((v3_row / "row_result.json").read_text(encoding="utf-8"))["result"]
                cyc_lim = int(rr["cycles"])
                (pair_dir / "SOURCE.txt").write_text(
                    f"ref_build={v3_row.relative_to(ROOT).as_posix()}/build\n"
                    f"cand_build={cd_row.relative_to(ROOT).as_posix()}/build\n"
                    f"ref_bus_sha={sha(ref_b/'bus_trace.csv')}\n"
                    f"cand_bus_sha={sha(cand_b/'bus_trace.csv')}\n"
                    f"ref_trace_sha={sha(ref_b/'trace.txt')}\n"
                    f"cand_trace_sha={sha(cand_b/'trace.txt')}\n"
                    f"ref_cycles_sha={sha(ref_b/'cycles.csv')}\n"
                    f"cand_cycles_sha={sha(cand_b/'cycles.csv')}\n"
                    f"cycle_limit={cyc_lim}\n"
                    f"plusargs_ref=+STRESS={1 if prof=='stress' else 0} +BUS=1 +TRACE=1 +CYCLES=1\n"
                    f"plusargs_cand=+STRESS={1 if prof=='stress' else 0} +BUS=1 +TRACE=1 +CYCLES=1\n"
                    "note=raw traces copied from independent matrix Icarus rows run with +BUS=1 +TRACE=1 +CYCLES=1\n",
                    encoding="utf-8")
                import subprocess, time as _time
                _cmd = [sys.executable, "qa36/compare36.py", str(ref_b), str(cand_b), str(cyc_lim)]
                _t0 = _time.time()
                _pr = subprocess.run(_cmd, cwd=str(ROOT), capture_output=True, timeout=300)
                r = {"cmd": " ".join(_cmd), "rc": _pr.returncode,
                     "stdout": _pr.stdout.decode("utf-8", "replace"),
                     "stderr": _pr.stderr.decode("utf-8", "replace"),
                     "duration_s": round(_time.time() - _t0, 3)}
                text = r.get("stdout", "") + r.get("stderr", "")
                logp = pair_dir / "compare.log"
                logp.write_text(
                    f"# cmd: {r.get('cmd')}\n# rc={r.get('rc')} duration_s={r.get('duration_s')}\n"
                    f"--- stdout ---\n{r.get('stdout','')}\n--- stderr ---\n{r.get('stderr','')}\n",
                    encoding="utf-8")
                bus_ok = "OK bus" in text
                ev_ok = "OK events" in text
                cdiff_idx, crows = first_csv_diff(ref_b / "cycles.csv", cand_b / "cycles.csv")
                cyc_same = cdiff_idx is None
                # parse bus rows / event count
                with (cand_b / "bus_trace.csv").open(encoding="utf-8-sig") as f:
                    bus_rows = sum(1 for _ in csv.DictReader(f))
                events = sum(1 for l in (cand_b / "trace.txt").read_text().splitlines() if l.strip())
                ok = r.get("rc") == 0 and bus_ok and ev_ok and cyc_same
                first_fail = ""
                ctx = ""
                if not ok:
                    if not bus_ok or not ev_ok:
                        # compare36 error message carries label and index; capture raw stderr
                        lines = [x for x in text.splitlines() if x.strip()]
                        first_fail = " | ".join(lines[-3:])[:800]
                    if not cyc_same:
                        first_fail += f" | cycles.csv first_diff_csv_row={cdiff_idx}"
                    ctx = write_context(ref_b, cand_b, pair_dir, cdiff_idx)
                    (pair_dir / "cycles_ref.csv").write_text((ref_b / "cycles.csv").read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
                    (pair_dir / "cycles_cand.csv").write_text((cand_b / "cycles.csv").read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
                rows_out.append({
                    "pair_id": pair_id, "version": ver, "ref_version": "V3", "exp": exp,
                    "profile": prof, "cycle_limit": cyc_lim, "compare_rc": r.get("rc"),
                    "bus_ok": bus_ok, "events_ok": ev_ok, "cycles_csv_identical": cyc_same,
                    "bus_rows": bus_rows, "event_count": events,
                    "result": "PASS" if ok else "FAIL", "first_failure": first_fail,
                    "context_path": ctx, "log_path": logp.relative_to(ROOT).as_posix(),
                    "build_dir": pair_dir.relative_to(ROOT).as_posix(),
                })
                print(f"[{'PASS' if ok else 'FAIL'}] {pair_id} rc={r.get('rc')} bus={bus_ok} events={ev_ok} cycles={cyc_same} rows={bus_rows}", flush=True)
    out = ROOT / "reports" / "diff36.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        for x in rows_out:
            w.writerow(x)
    return rows_out


def find_key_cycles():
    norm_dir = ROOT / "runs" / "matrix" / "V4-RH_icarus_sample_e1p1c1_normal" / "build"
    stress_dir = ROOT / "runs" / "matrix" / "V4-RH_icarus_sample_e1p1c1_stress" / "build"
    bus = list(csv.DictReader((norm_dir / "bus_trace.csv").open(encoding="utf-8-sig")))
    cyc_n = list(csv.DictReader((norm_dir / "cycles.csv").open(encoding="utf-8-sig")))
    cyc_s = list(csv.DictReader((stress_dir / "cycles.csv").open(encoding="utf-8-sig")))
    first_read = next(int(r["cycle"]) for r in bus if int(r["en"], 16) == 0xff and int(r["wr_mode"]) == 0)
    first_write = next(int(r["cycle"]) for r in bus if int(r["en"], 16) == 0xff and int(r["wr_mode"]) == 1)
    last_write = max(int(r["cycle"]) for r in bus if int(r["en"], 16) == 0xff and int(r["wr_mode"]) == 1)
    done = max(int(r["cycle"]) for r in cyc_n)
    swaps = [int(r["cycle"]) for r in cyc_n if int(r["fifo_count"]) == 1 and int(r["out_valid"]) == 1
             and int(r["out_ready"]) == 1 and int(r["vpu_out_valid"]) == 1]
    swap = swaps[len(swaps) // 2] if swaps else None
    full = [int(r["cycle"]) for r in cyc_s if int(r["fifo_count"]) == 16]
    recover = None
    if full:
        last_full = full[-1]
        for r in cyc_s:
            c = int(r["cycle"])
            if c > last_full and int(r["fifo_count"]) < 16 and int(r["out_ready"]) == 1 and int(r["vpu_out_valid"]) == 1:
                recover = c
                break
    windows = {
        "first_legal_read": {"profile": "normal", "stress": 0, "event_cycle": first_read, "start": max(1, first_read - 4), "end": first_read + 8},
        "first_write": {"profile": "normal", "stress": 0, "event_cycle": first_write, "start": first_write - 8, "end": first_write + 8},
        "depth1_exchange": {"profile": "normal", "stress": 0, "event_cycle": swap, "start": (swap or 1) - 8, "end": (swap or 1) + 8},
        "full_recovery": {"profile": "stress", "stress": 1, "event_cycle": recover, "start": (recover or 1) - 8, "end": (recover or 1) + 8},
        "last_write": {"profile": "normal", "stress": 0, "event_cycle": last_write, "start": last_write - 8, "end": min(done + 2, last_write + 8)},
        "done": {"profile": "normal", "stress": 0, "event_cycle": done, "start": done - 8, "end": done + 5},
    }
    return windows


def run_vcds():
    windows = find_key_cycles()
    vdir = DIFF / "vcd"
    vdir.mkdir(parents=True, exist_ok=True)
    (DIFF / "vcd_windows.json").write_text(json.dumps(windows, indent=2) + "\n", encoding="utf-8")
    rows = []
    for ver in ("V3", "V4-R", "V4-H", "V4-RH"):
        man = C.load_manifest(ver)
        srcs = C.manifest_source_list(man) + [
            man["official_sram"],
            "verification/phase35/tb_p35_full.sv", "verification/phase35/p35_cfg_wrappers.sv"]
        defs = list(man.get("tb_defines", []))
        bdir = vdir / "_build" / ver
        bdir.mkdir(parents=True, exist_ok=True)
        vvp = bdir / "vcd.vvp"
        comp = C.compile_icarus(vvp, srcs, "tb_p3_e1p1c1", defs)
        (vdir / f"{ver}_compile.log").write_text(
            f"# cmd: {comp.get('cmd_echo')}\n# rc={comp.get('rc')}\n--- stdout ---\n{comp.get('stdout','')}\n--- stderr ---\n{comp.get('stderr','')}\n",
            encoding="utf-8", errors="replace")
        if comp.get("rc") != 0:
            print(f"[VCD-COMPILE-FAIL] {ver} rc={comp.get('rc')}", flush=True)
            continue
        for name, w in windows.items():
            if w.get("event_cycle") is None:
                continue
            rdir = vdir / f"_{ver}_{name}"
            if rdir.exists():
                shutil.rmtree(rdir)
            (rdir / "build").mkdir(parents=True)
            for nm in ("q.mem", "k.mem", "v.mem"):
                shutil.copy2(C.SHARED / "sample" / nm, rdir / "build" / nm)
            shutil.copy2(C.SHARED / "sample" / "expected_e1.mem", rdir / "build" / "expected.mem")
            pa = (f"+STRESS={w['stress']} +BUS=0 +TRACE=0 +CYCLES=0 "
                  f"+VCD_START={w['start']} +VCD_END={w['end']}")
            sim = C.run_icarus(vvp, rdir, pa, timeout=300)
            logp = vdir / f"{ver}_{name}.log"
            logp.write_text(
                f"# version={ver} window={name} plusargs={pa}\n# compile_cmd={comp.get('cmd_echo')}\n"
                f"# sim_cmd={sim.get('cmd')}\n# rc={sim.get('rc')} duration_s={sim.get('duration_s')} timed_out={sim.get('timed_out')}\n"
                f"--- stdout ---\n{sim.get('stdout','')}\n--- stderr ---\n{sim.get('stderr','')}\n",
                encoding="utf-8", errors="replace")
            vfile = rdir / "build" / "window.vcd"
            outp = vdir / f"{ver}_{name}.vcd"
            if vfile.exists():
                shutil.copy2(vfile, outp)
                vbytes = outp.stat().st_size
                vrel = outp.relative_to(ROOT).as_posix()
            else:
                vbytes = 0
                vrel = ""
            rows.append({
                "version": ver, "window": name, "profile": w["profile"], "stress": w["stress"],
                "start_cycle": w["start"], "end_cycle": w["end"], "event_cycle": w["event_cycle"],
                "vcd_path": vrel, "log_path": logp.relative_to(ROOT).as_posix(), "vcd_bytes": vbytes,
            })
            print(f"[VCD] {ver} {name} rc={sim.get('rc')} bytes={vbytes}", flush=True)
    with VCD_REPORT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=VCD_HEADER)
        w.writeheader()
        for x in rows:
            w.writerow(x)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-pairs", action="store_true")
    ap.add_argument("--skip-vcd", action="store_true")
    args = ap.parse_args()
    DIFF.mkdir(parents=True, exist_ok=True)
    if not args.skip_pairs:
        run_pairs()
    if not args.skip_vcd:
        run_vcds()


if __name__ == "__main__":
    main()
