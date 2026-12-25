#!/usr/bin/env python3
"""Phase 4B section 5.2 combo tests: 5 samples x 2 modes x 2 paces x 5 modules
in Icarus and XSim. Inputs for direct mode come from actual enc8 outputs.
Shared fixed bubble trace (pace=1): cycle index c is a bubble when
c%11 in {3,4,9} or c%7==2; otherwise the next pending beat is accepted.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, shutil, subprocess, sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]

def _wsl(p):
    s = str(Path(p).resolve())
    return "/mnt/" + s[0].lower() + s[2:].replace("\\", "/")

sys.path.insert(0, str(ROOT / "model"))
sys.path.insert(0, str(ROOT / "scripts" / "phase4b"))
import fp8_model as FP8
import xsim_runner as XR

TB_DOT = ROOT / "tb" / "tb_dot_combo.v"
TB_TILE = ROOT / "tb" / "tb_tile_combo.v"
RTL_FP8 = ROOT / "rtl" / "fp8.v"
RTL_TILE = ROOT / "rtl" / "tile.v"
MODULES = ["dot0", "dot1", "dot2", "tile4", "tile8"]
SAMPLES = [("sample", 0), ("edge_k_lsb", 146), ("new_wide_14", 80),
           ("fresh_near_00", 176), ("fresh_wide_00", 168)]
MODES = ["direct", "mid"]
PACES = [0, 1]
MASK42 = (1 << 42) - 1


def sha_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sha_lines(lines) -> str:
    h = hashlib.sha256()
    h.update("\n".join(lines).encode("ascii"))
    h.update(b"\n")
    return h.hexdigest()


def python_exe() -> str:
    return sys.executable


def wsl(cmd: str, timeout=1800):
    t0 = time.time()
    p = subprocess.run(["wsl.exe", "-e", "bash", "-lc", cmd],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return {"cmd": cmd, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
            "elapsed_s": round(time.time() - t0, 3)}


def encoder_codes_by_sim() -> dict:
    ic = np.load(ROOT / "results" / "codes.npy")
    assert ic.shape == (200, 3, 16, 32)
    out = {"icarus": ic}
    xp = ROOT / "runs" / "xsim" / "enc8" / "sequences" / "actual.txt"
    if xp.is_file():
        xarr = np.array([int(x, 16) for x in xp.read_text().split()], dtype=np.uint8).reshape(ic.shape)
        if not np.array_equal(xarr, ic):
            raise RuntimeError("XSim enc8 sequence output differs from Icarus codes.npy")
        out["xsim"] = xarr
    return out


def sample_inputs(sim: str, module: str, sample_name: str, idx: int, mode: str,
                  codes_by_sim: dict) -> dict:
    codes = codes_by_sim[sim]
    mid = np.load(ROOT / "results" / "mid.npy")
    q = codes[idx, 0]
    k = codes[idx, 1] if mode == "direct" else mid[idx]
    qnan, qv = FP8.decode_e4_array(q)
    knan, kv = FP8.decode_e4_array(k)
    assert not qnan.any() and not knan.any()
    qv = qv.astype(np.int64)
    kv = kv.astype(np.int64)
    exp_mat = qv @ kv.T
    model = np.load(ROOT / "results" / "model.npy")
    mi = 0 if mode == "direct" else 1
    if not np.array_equal(exp_mat, model[mi, idx]):
        raise RuntimeError(f"independent decode-sum mismatch {sample_name} {mode}")
    mode_i = mi
    if module.startswith("dot"):
        nd = 256
        pairs = []
        exp_signed = []
        for r in range(16):
            for c in range(16):
                for f in range(32):
                    pairs.append((int(q[r, f]) << 8) | int(k[c, f]))
                exp_signed.append(int(exp_mat[r, c]))
        return {
            "kind": "dot",
            "pairs_hex": [f"{v:04x}" for v in pairs],
            "exp_hex": [f"{int(v) & MASK42:011x}" for v in exp_signed],
            "inv": ["0"] * nd,
            "exp_signed": np.array(exp_signed, dtype=np.int64),
            "exp_mat": exp_mat,
        }
    N = int(module[-1])
    nblk_side = 16 // N
    nblocks = nblk_side * nblk_side
    in_words = []
    exp_words = []
    for qb in range(nblk_side):
        for kb in range(nblk_side):
            for f in range(32):
                qw = 0
                kw = 0
                for ch in range(N):
                    qw |= int(q[qb * N + ch, f]) << (8 * ch)
                    kw |= int(k[kb * N + ch, f]) << (8 * ch)
                in_words.append((kw << (8 * N)) | qw)
            for r in range(N):
                for c in range(N):
                    exp_words.append(int(exp_mat[qb * N + r, kb * N + c]))
    hexw = 4 * N
    return {
        "kind": "tile", "N": N, "nblocks": nblocks,
        "input_hex": [f"{v:0{hexw}x}" for v in in_words],
        "exp_hex": [f"{int(v) & MASK42:011x}" for v in exp_words],
        "err_hex": ["0"] * (nblocks * N),
        "exp_signed": np.array(exp_words, dtype=np.int64),
        "exp_mat": exp_mat,
    }


def write_inputs(test_dir: Path, vec: dict, pace: int) -> list[Path]:
    test_dir.mkdir(parents=True, exist_ok=True)
    files = []
    if vec["kind"] == "dot":
        specs = [("pairs.txt", vec["pairs_hex"]), ("exp.txt", vec["exp_hex"]),
                 ("inv.txt", vec["inv"])]
    else:
        specs = [("input.txt", vec["input_hex"]), ("expected_sum.txt", vec["exp_hex"]),
                 ("expected_err.txt", vec["err_hex"])]
    for name, lines in specs:
        p = test_dir / name
        p.write_text("\n".join(lines) + "\n", encoding="ascii")
        files.append(p)
    (test_dir / "pace.txt").write_text(str(pace) + "\n", encoding="ascii")
    return files


def parse_trace(kind: str, path: Path, vec: dict):
    """Return canonical trace lines, output rows, first/last output cycles."""
    raw = path.read_text(encoding="ascii", errors="replace").splitlines()
    canon = []
    outputs = []
    first = last = None
    if kind == "dot":
        for ln, line in enumerate(raw):
            toks = line.split()
            if len(toks) != 4:
                raise RuntimeError(f"bad dot trace line {ln}: {line!r}")
            cyc, v, inv, s = int(toks[0]), int(toks[1]), int(toks[2]), int(toks[3], 16)
            canon.append(f"{cyc} {v} {inv} {s & MASK42:011x}")
            if v == 1:
                if first is None:
                    first = cyc
                last = cyc
                outputs.append((cyc, inv, s & MASK42))
        exp_signed = vec["exp_signed"]
        if len(outputs) != len(exp_signed):
            raise RuntimeError(f"dot outputs {len(outputs)} != {len(exp_signed)}")
        for k, (cyc, inv, s) in enumerate(outputs):
            exp_raw = int(exp_signed[k]) & MASK42
            if inv != 0 or s != exp_raw:
                raise RuntimeError(f"dot trace mismatch k={k} cyc={cyc} inv={inv} exp={exp_raw:011x} act={s:011x}")
        out_sig = [f"{k} {inv} {s:011x}" for k, (_, inv, s) in enumerate(outputs)]
    else:
        N = vec["N"]
        for ln, line in enumerate(raw):
            toks = line.split()
            if len(toks) != 4 + N:
                raise RuntimeError(f"bad tile trace line {ln}: {line!r}")
            cyc, v, rid, err = int(toks[0]), int(toks[1]), int(toks[2]), int(toks[3], 16)
            sums = [int(t, 16) & MASK42 for t in toks[4:]]
            canon.append(f"{cyc} {v} {rid} {err:x} " + " ".join(f"{s:011x}" for s in sums))
            if v == 1:
                if first is None:
                    first = cyc
                last = cyc
                outputs.append((cyc, rid, err, sums))
        nblocks = vec["nblocks"]
        if len(outputs) != nblocks * N:
            raise RuntimeError(f"tile rows {len(outputs)} != {nblocks * N}")
        out_sig = []
        exp_signed = vec["exp_signed"]
        for k, (cyc, rid, err, sums) in enumerate(outputs):
            b = k // N
            r = k % N
            if rid != r or err != 0:
                raise RuntimeError(f"tile trace row mismatch k={k} rid={rid} exp_r={r} err={err}")
            for c, s in enumerate(sums):
                e = int(exp_signed[(b * N + r) * N + c]) & MASK42
                if s != e:
                    raise RuntimeError(f"tile trace mismatch k={k} c={c} exp={e:011x} act={s:011x}")
            out_sig.append(f"{k} {rid} {err} " + " ".join(f"{s:011x}" for s in sums))
    return {"canonical_lines": canon, "output_rows": outputs,
            "first_output_cycle": first, "last_output_cycle": last,
            "trace_digest": sha_lines(canon), "output_digest": sha_lines(out_sig),
            "trace_cycles": len(canon), "output_beats": len(outputs)}


def build_icarus(module: str) -> dict:
    build_dir = ROOT / "runs" / "combos" / "build" / "icarus" / module
    build_dir.mkdir(parents=True, exist_ok=True)
    if module.startswith("dot"):
        defs = f"-DDOTMODE={int(module[-1])}"
        tb = TB_DOT; srcs = [TB_DOT, RTL_FP8]
    else:
        defs = f"-DTILEN={int(module[-1])}"
        tb = TB_TILE; srcs = [TB_TILE, RTL_FP8, RTL_TILE]
    wsl_dir = _wsl(build_dir)
    src_txt = " ".join(_wsl(p) for p in srcs)
    c = wsl(f"cd {wsl_dir} && iverilog -g2012 {defs} -o sim_combo {src_txt}")
    (build_dir / "compile.log").write_text(c["stdout"] + c["stderr"], encoding="utf-8")
    info = {"module": module, "cmd": c["cmd"], "rc": c["rc"], "elapsed_s": c["elapsed_s"],
            "sources_sha256": {p.relative_to(ROOT).as_posix(): sha_file(p) for p in srcs},
            "compile_log": (build_dir / "compile.log").relative_to(ROOT).as_posix()}
    (build_dir / "build.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if c["rc"] != 0:
        raise RuntimeError(f"icarus build failed {module}: {c}")
    return info


def run_icarus(module: str, sample: str, mode: str, pace: int, vec: dict) -> dict:
    tagdir = ROOT / "runs" / "icarus" / "combos" / module / f"{sample}_{mode}_pace{pace}"
    if tagdir.exists():
        shutil.rmtree(tagdir)
    test_dir = tagdir
    files = write_inputs(test_dir, vec, pace)
    if vec["kind"] == "dot":
        plus = f"+PAIRS=pairs.txt +EXP=exp.txt +INV=inv.txt +TRACE=trace.txt +PACE={pace}"
    else:
        plus = f"+IN=input.txt +EXP=expected_sum.txt +ERR=expected_err.txt +TRACE=trace.txt +PACE={pace}"
    wsl_dir = _wsl(test_dir)
    exe = _wsl(ROOT / "runs" / "combos" / "build" / "icarus" / module / "sim_combo")
    s = wsl(f"cd {wsl_dir} && vvp {exe} {plus}")
    (test_dir / "sim.log").write_text(s["stdout"] + s["stderr"], encoding="utf-8")
    marker = ("PASS dot_combo mode=%d pace=%d" % (int(module[-1]), pace)
              if vec["kind"] == "dot" else "PASS tile_combo N=%d pace=%d" % (vec["N"], pace))
    ok = bool(s["rc"] == 0 and marker in s["stdout"])
    tr = parse_trace(vec["kind"], test_dir / "trace.txt", vec)
    info = {
        "simulator": "Icarus 12.0", "module": module, "sample": sample, "mode": mode, "pace": pace,
        "ok": ok, "rc": s["rc"], "sim_cmd": s["cmd"], "elapsed_s": s["elapsed_s"],
        "pass_in_log": marker in s["stdout"],
        "input_sha256": {p.name: sha_file(p) for p in files},
        "trace_file_sha256": sha_file(test_dir / "trace.txt"),
        "trace_digest": tr["trace_digest"], "output_digest": tr["output_digest"],
        "first_output_cycle": tr["first_output_cycle"],
        "last_output_cycle": tr["last_output_cycle"],
        "trace_cycles": tr["trace_cycles"], "output_beats": tr["output_beats"],
        "tb_sha256": sha_file(TB_DOT if vec["kind"] == "dot" else TB_TILE),
        "rtl_sha256": sha_file(RTL_FP8),
    }
    (test_dir / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return info


def build_xsim(module: str) -> dict:
    build_out = ROOT / "runs" / "combos" / "build" / "xsim" / module
    build_out.mkdir(parents=True, exist_ok=True)
    work = XR.WORK_ROOT / f"combo_{module}"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    if module.startswith("dot"):
        defs = [f"DOTMODE={int(module[-1])}"]
        tb = TB_DOT; srcs = [TB_DOT, RTL_FP8]
    else:
        defs = [f"TILEN={int(module[-1])}"]
        tb = TB_TILE; srcs = [TB_TILE, RTL_FP8, RTL_TILE]
    staged = []
    lines = []
    for d in defs:
        if "=" in d:
            n, v = d.split("=", 1)
            lines.append(f"`define {n} {v}\n")
        else:
            lines.append(f"`define {d} 1\n")
    (work / "000_xsim_defines.vh").write_text("".join(lines), encoding="ascii")
    staged.append("000_xsim_defines.vh")
    for p in srcs:
        shutil.copy2(p, work / p.name)
        staged.append(p.name)
    c = XR._run(["cmd.exe", "/c", f"{XR.tool('xvlog')} -sv " + " ".join(staged)], work, timeout=600)
    (build_out / "xvlog.log").write_text(f"# rc={c['rc']}\n" + c["stdout"] + c["stderr"], encoding="utf-8")
    if c["rc"] != 0 or "ERROR:" in (c["stdout"] + c["stderr"]):
        raise RuntimeError(f"xsim xvlog failed {module}: {c}")
    top = "tb_dot_combo" if module.startswith("dot") else "tb_tile_combo"
    e = XR._run(["cmd.exe", "/c", f"{XR.tool('xelab')} work.{top} -s sim_combo"], work, timeout=900)
    (build_out / "xelab.log").write_text(f"# rc={e['rc']}\n" + e["stdout"] + e["stderr"], encoding="utf-8")
    if e["rc"] != 0 or "ERROR:" in (e["stdout"] + e["stderr"]):
        raise RuntimeError(f"xsim xelab failed {module}: {e}")
    info = {"module": module, "work": str(work), "top": top,
            "sources_sha256": {p.relative_to(ROOT).as_posix(): sha_file(p) for p in srcs},
            "xvlog_rc": c["rc"], "xelab_rc": e["rc"]}
    (build_out / "build.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return info


def run_xsim(module: str, sample: str, mode: str, pace: int, vec: dict) -> dict:
    tagdir = ROOT / "runs" / "xsim" / "combos" / module / f"{sample}_{mode}_pace{pace}"
    if tagdir.exists():
        shutil.rmtree(tagdir)
    tagdir.mkdir(parents=True, exist_ok=True)
    files = write_inputs(tagdir, vec, pace)
    work = XR.WORK_ROOT / f"combo_{module}"
    for p in files:
        shutil.copy2(p, work / p.name)
    if vec["kind"] == "dot":
        plusargs = [f"PAIRS=pairs.txt", "EXP=exp.txt", "INV=inv.txt", "TRACE=trace.txt", f"PACE={pace}"]
    else:
        plusargs = ["IN=input.txt", "EXP=expected_sum.txt", "ERR=expected_err.txt", "TRACE=trace.txt", f"PACE={pace}"]
    (work / "run.tcl").write_text("run all\nquit\n", encoding="ascii")
    sim_argv = ["cmd.exe", "/c", f"{XR.tool('xsim')} sim_combo -tclbatch run.tcl " +
                " ".join(f'-testplusarg "{p}"' for p in plusargs)]
    s = XR._run(sim_argv, work, timeout=1800)
    (tagdir / "xsim.log").write_text(
        f"# argv: {' '.join(s['argv'])}\n# rc={s['rc']} elapsed_s={s['elapsed_s']}\n" +
        s["stdout"] + s["stderr"], encoding="utf-8")
    tr_path = work / "trace.txt"
    if tr_path.is_file():
        shutil.copy2(tr_path, tagdir / "trace.txt")
    marker = ("PASS dot_combo mode=%d pace=%d" % (int(module[-1]), pace)
              if vec["kind"] == "dot" else "PASS tile_combo N=%d pace=%d" % (vec["N"], pace))
    ok = bool(s["rc"] == 0 and marker in s["stdout"] and tr_path.is_file())
    tr = parse_trace(vec["kind"], tagdir / "trace.txt", vec) if tr_path.is_file() else None
    info = {
        "simulator": "XSim 2018.1", "module": module, "sample": sample, "mode": mode, "pace": pace,
        "ok": ok, "rc": s["rc"], "argv": s["argv"], "elapsed_s": s["elapsed_s"],
        "pass_in_log": marker in s["stdout"],
        "input_sha256": {p.name: sha_file(p) for p in files},
        "trace_file_sha256": sha_file(tagdir / "trace.txt") if tr_path.is_file() else None,
        "trace_digest": tr["trace_digest"] if tr else None,
        "output_digest": tr["output_digest"] if tr else None,
        "first_output_cycle": tr["first_output_cycle"] if tr else None,
        "last_output_cycle": tr["last_output_cycle"] if tr else None,
        "trace_cycles": tr["trace_cycles"] if tr else None,
        "output_beats": tr["output_beats"] if tr else None,
        "tb_sha256": sha_file(TB_DOT if vec["kind"] == "dot" else TB_TILE),
        "rtl_sha256": sha_file(RTL_FP8),
    }
    (tagdir / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    for p in files:
        try:
            (work / p.name).unlink()
        except OSError:
            pass
    try:
        (work / "trace.txt").unlink()
    except OSError:
        pass
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", default="icarus,xsim")
    ap.add_argument("--modules", default=",".join(MODULES))
    ap.add_argument("--samples", default=",".join(n for n, _ in SAMPLES))
    ap.add_argument("--modes", default="direct,mid")
    ap.add_argument("--paces", default="0,1")
    ap.add_argument("--reuse-build", action="store_true")
    args = ap.parse_args()
    sims = [s.strip() for s in args.sims.split(",") if s.strip()]
    modules = [m.strip() for m in args.modules.split(",") if m.strip()]
    sample_names = [s.strip() for s in args.samples.split(",") if s.strip()]
    sample_map = dict(SAMPLES)
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    paces = [int(x) for x in args.paces.split(",")]
    codes_by_sim = encoder_codes_by_sim()
    if "xsim" in sims and "xsim" not in codes_by_sim:
        raise SystemExit("XSim enc8 sequences output missing; run XSim enc8 sequences first")
    builds = {}
    for sim in sims:
        for m in modules:
            if sim == "icarus":
                builds[("icarus", m)] = build_icarus(m)
            else:
                builds[("xsim", m)] = build_xsim(m)
    rows = []
    for mod in modules:
        for sname in sample_names:
            idx = sample_map[sname]
            for mode in modes:
                for sim in sims:
                    vec = sample_inputs(sim, mod, sname, idx, mode, codes_by_sim)
                    for pace in paces:
                        if sim == "icarus":
                            info = run_icarus(mod, sname, mode, pace, vec)
                        else:
                            info = run_xsim(mod, sname, mode, pace, vec)
                        info.update({"sample_idx": idx, "sim": sim})
                        rows.append(info)
                        st = "PASS" if info["ok"] else "FAIL"
                        print(f"{st} {sim:6s} {mod:5s} {sname:14s} {mode:6s} pace{pace} "
                              f"first={info['first_output_cycle']} last={info['last_output_cycle']} "
                              f"cyc={info['trace_cycles']} t={info['elapsed_s']}s", flush=True)
    bykey = {(r["sim"], r["module"], r["sample"], r["mode"], r["pace"]): r for r in rows}
    comparisons = []
    keys = sorted(set((r["module"], r["sample"], r["mode"], r["pace"]) for r in rows))
    for mod, sname, mode, pace in keys:
        ri = bykey.get(("icarus", mod, sname, mode, pace))
        rx = bykey.get(("xsim", mod, sname, mode, pace))
        if ri is None or rx is None:
            continue
        match = {
            "icarus_xsim_trace_match": ri["trace_digest"] == rx["trace_digest"],
            "icarus_xsim_output_match": ri["output_digest"] == rx["output_digest"],
            "first_last_cycle_match": (ri["first_output_cycle"] == rx["first_output_cycle"] and
                                        ri["last_output_cycle"] == rx["last_output_cycle"]),
        }
        comparisons.append({"module": mod, "sample": sname, "mode": mode, "pace": pace,
                            **match,
                            "icarus_trace_digest": ri["trace_digest"], "xsim_trace_digest": rx["trace_digest"],
                            "icarus_output_digest": ri["output_digest"], "xsim_output_digest": rx["output_digest"],
                            "first_output_cycle": ri["first_output_cycle"],
                            "last_output_cycle": ri["last_output_cycle"]})
    out = {
        "samples": [{"case": n, "idx": idx} for n, idx in SAMPLES],
        "pace1_trace": "in_valid=0 when c%11 in {3,4,9} or c%7==2, else 1 (cycle c from reset release)",
        "pace0_trace": "in_valid=1 every cycle",
        "logical_tests_expected": 5 * 5 * 2 * 2,
        "runs": rows, "comparisons": comparisons,
        "all_runs_pass": all(r["ok"] for r in rows),
        "all_icarus_xsim_match": all(c["icarus_xsim_trace_match"] and c["icarus_xsim_output_match"] and
                                     c["first_last_cycle_match"] for c in comparisons) if comparisons else None,
        "builds": {f"{k[0]}:{k[1]}": v for k, v in builds.items()},
        "encoder_codes_xsim_matches_icarus": (("xsim" in codes_by_sim) and
                                              bool(np.array_equal(codes_by_sim["xsim"], codes_by_sim["icarus"]))),
    }
    rr = ROOT / "reports"
    (rr / "xsim_combos.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    with (rr / "xsim_combos.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["module", "sample", "sample_idx", "mode", "pace", "simulator", "status",
                    "first_output_cycle", "last_output_cycle", "trace_cycles", "output_beats",
                    "trace_digest", "output_digest", "elapsed_s", "run_dir"])
        for r in rows:
            w.writerow([r["module"], r["sample"], r["sample_idx"], r["mode"], r["pace"], r["simulator"],
                        "PASS" if r["ok"] else "FAIL", r["first_output_cycle"], r["last_output_cycle"],
                        r["trace_cycles"], r["output_beats"], r["trace_digest"], r["output_digest"],
                        r["elapsed_s"],
                        f"runs/{r['sim']}/combos/{r['module']}/{r['sample']}_{r['mode']}_pace{r['pace']}"])
    (rr / "xsim_combo_matches.csv").write_text(
        "module,sample,mode,pace,icarus_xsim_trace_match,icarus_xsim_output_match,first_last_cycle_match\n" +
        "".join(f"{c['module']},{c['sample']},{c['mode']},{c['pace']},{int(c['icarus_xsim_trace_match'])},"
                f"{int(c['icarus_xsim_output_match'])},{int(c['first_last_cycle_match'])}\n" for c in comparisons),
        encoding="utf-8")
    print(json.dumps({"runs": len(rows), "comparisons": len(comparisons),
                      "all_runs_pass": out["all_runs_pass"],
                      "all_icarus_xsim_match": out["all_icarus_xsim_match"]}, indent=2))
    bad = [r for r in rows if not r["ok"]] + [c for c in comparisons
                                              if not (c["icarus_xsim_trace_match"] and c["icarus_xsim_output_match"] and c["first_last_cycle_match"])]
    if bad:
        print("FAILURES:", json.dumps(bad[:5], indent=2))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
