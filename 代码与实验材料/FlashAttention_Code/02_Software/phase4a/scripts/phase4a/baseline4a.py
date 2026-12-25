#!/usr/bin/env python3
"""Phase 4A baseline/environment checks (no changes to frozen inputs)."""
from __future__ import annotations

import argparse
import csv
import platform
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
sys.path.insert(0, str(C.MODEL_DIR))
import model4a as M
sys.path.insert(0, str(C.ROOT / "model" / "phase2"))
import golden  # type: ignore
sys.path.insert(0, str(Path(__file__).resolve().parent))
import xsim4a

HANDOFF_QA_SHA = {
    "cases.csv": "95aab8bed80bb34d3baadf4e6867d7e5476f54f018d47aba0f20c16a031a55a4",
    "check4a.py": "9c73e2b20750d3bbfe10166bb62d189ccdaaf021d73dedc3d1784038b7c7896f",
    "configs.csv": "30244bc067f298968e98c40da4f980a0bd82c8b15b4037797088bf2185024750",
    "freeze.py": "adeb8c75d0bde1bb04dea7326c6fc03223ed3aeb0ad9f228bf70cb605f4715cf",
    "integration.csv": "ba1b8d51fd9f9b4d68087ccf5da1683ab9ebb0e84beccbec4cae0f798e5766fe",
    "matrix_header.csv": "7710484271143656b1d3292a21858b07ca85bcef57ee7bc364badf69bea9828a",
    "qkv.npy": "6bc6a20ac7562db7a7430ab81d9b84a0b1d1112327b4933b6a7f27ee17874c80",
    "reference.csv": "254fcb4c0fa0cdbf8e7611086624faecfdb943ca5c7ecc7a8e544504307ab295",
    "reference.py": "2cf245135f13fc4f996d8dfac12acd5ba5cc62b2e5b3bde312b104442e772b9f",
    "signatures.csv": "00c8008eeaece92b5e0ce8e7d9b5286c53855d58b1a49f6f4f242335860b4e47",
    "v4rh.sha256": "d18e919f8723228ee5bdb8e3cbaae1caec2faff83499f8bf7d3b7bd0b6f376f1",
}
PHASE36_REVIEW_SHA = "3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae"


def o64_all(a):
    x, k, v = (a.astype(np.float64) / 256.0).transpose(1, 0, 2, 3)
    s = x @ k.swapaxes(1, 2)
    w = np.exp(s - s.max(2, keepdims=True))
    return (w / w.sum(2, keepdims=True)) @ v


def baseline(args) -> dict:
    out_dir = C.RUNS / "baseline"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {"started": C.now_iso(), "root": C.rel(C.ROOT), "checks": {}}
    qa_ok = True
    rows = []
    for fn, want in HANDOFF_QA_SHA.items():
        got = C.sha256_file(C.QA / fn)
        ok = got == want
        qa_ok &= ok
        rows.append([f"qa4a/{fn}", want, got, "PASS" if ok else "FAIL"])
    res["checks"]["qa4a_hashes"] = {"ok": qa_ok, "files": len(rows)}
    C.write_csv(out_dir / "qa4a_hashes.csv", ["path", "expected_sha256", "actual_sha256", "status"], rows)

    # v4rh.sha256: 16 RTL + golden + 2 ROM + SRAM + TB + manifest
    v4_rows = []
    v4_ok = True
    v4_entries = []
    for ln in (C.QA / "v4rh.sha256").read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        h, p = ln.split(None, 1)
        p = p.strip()
        v4_entries.append((h, p))
        fp = C.ROOT / p
        got = C.sha256_file(fp) if fp.is_file() else ""
        ok = got == h
        v4_ok &= ok
        v4_rows.append([p, h, got, "PASS" if ok else "FAIL"])
    res["checks"]["v4rh_hashes"] = {"ok": v4_ok, "files": len(v4_rows)}
    C.write_csv(out_dir / "v4rh_hashes.csv", ["path", "expected_sha256", "actual_sha256", "status"], v4_rows)

    # manifest build id and exact source list overlap
    man = __import__("json").loads((C.ROOT / "manifests" / "V4-RH.json").read_text(encoding="utf-8"))
    res["manifest"] = {"version": man["version"], "build_id": man["build_id"],
                       "formal_top": man["formal_top"], "rtl_count": len(man["rtl_sources"])}
    # canonical LF comparison against extracted frozen Phase36 tree when supplied
    canon = None
    if args.phase36_root:
        p36 = Path(args.phase36_root).resolve()
        p36_label = p36.name
        if p36.is_dir():
            mism = []
            checked = 0
            for _, p in v4_entries:
                a = C.ROOT / p
                b = p36 / p
                if not b.is_file():
                    mism.append([p, "missing_in_phase36"])
                    continue
                checked += 1
                ca = a.read_bytes().replace(b"\r\n", b"\n")
                cb = b.read_bytes().replace(b"\r\n", b"\n")
                if ca != cb:
                    mism.append([p, "lf_content_diff"])
            canon = {"phase36_root": p36_label, "checked": checked, "mismatches": mism,
                     "ok": len(mism) == 0}
        else:
            canon = {"phase36_root": Path(args.phase36_root).name, "ok": False, "error": "not a directory"}
    res["checks"]["phase36_working_tree_lf_canonical"] = canon

    # Phase36 review archive hash if provided
    zip_chk = None
    if args.phase36_zip:
        zp = Path(args.phase36_zip).resolve()
        zip_label = zp.name
        if zp.is_file():
            got = C.sha256_file(zp)
            zip_chk = {"path": zip_label, "expected_sha256": PHASE36_REVIEW_SHA,
                       "actual_sha256": got, "ok": got == PHASE36_REVIEW_SHA}
        else:
            zip_chk = {"path": zip_label, "ok": False, "error": "missing"}
    res["checks"]["phase36_review_zip"] = zip_chk

    # reference baseline: golden dual path, shared expected files, reference.csv
    cs, a = M.load_cases()
    roms = M.load_roms()
    roms_l = M.roms_lists(roms)
    configs_csv = C.read_csv(C.QA / "configs.csv")
    cfgs = [M.parse_config(r) for r in configs_csv]
    refcfg = next(c for c in cfgs if c["config"] == "REF")
    ref_rows = C.read_csv(C.QA / "reference.csv")
    ref_map = {(int(r["exp"]), r["case"]): r for r in ref_rows}
    o64 = o64_all(a)
    legacy = [c for c in cs if c["group"] == "legacy"]
    shared_ok = True
    expected_files = 0
    for name in ("q", "k", "v"):
        for j, c in enumerate(cs):
            if c["group"] != "legacy":
                continue
            p = C.ROOT / "runs" / "shared" / c["case"] / f"{name}.mem"
            if not p.is_file():
                shared_ok = False
                continue
            words = C.words_from_mem(p)
            if list(a[j, {"q": 0, "k": 1, "v": 2}[name]].ravel()) != words:
                shared_ok = False
    golden_ok = True
    scalar_ok = True
    ref_csv_ok = True
    ref_model_ok = True
    max_metric_diff = 0.0
    err_rows = []
    for e, mode in enumerate(("lut", "base2")):
        for j, c in enumerate(cs):
            y = golden.attention_golden(*a[j].astype(np.int64), mode)["output"]
            ys = golden.attention_scalar(*a[j].astype(np.int64), mode)
            if not np.array_equal(y, ys):
                scalar_ok = False
            if c["group"] == "legacy":
                fp = C.ROOT / "runs" / "shared" / c["case"] / f"expected_e{e}.mem"
                words = C.words_from_mem(fp)
                expected_files += 1
                if list(y.ravel()) != words:
                    golden_ok = False
            err = np.abs(y.astype(np.float64) / 256.0 - o64[j])
            mae, mx = float(err.mean()), float(err.max())
            r = ref_map.get((e, c["case"]))
            if r is None:
                ref_csv_ok = False
                continue
            if C.words_digest(list(y.ravel())) != r["output_sha"]:
                ref_csv_ok = False
            d = max(abs(mae - float(r["mae"])), abs(mx - float(r["max_abs"])))
            max_metric_diff = max(max_metric_diff, d)
            if d > 1e-12 or M.sha_matrix(y) != r["output_sha"]:
                ref_csv_ok = False
            m = M.attention4a(*a[j].astype(np.int64), refcfg, mode, roms)
            if not np.array_equal(m["output"], y) or m["site_sat"] != 0 or m["output_sat"] != 0:
                ref_model_ok = False
            err_rows.append([e, c["case"], c["group"], r["output_sha"], f"{mae:.17g}", f"{mx:.17g}"])
    res["checks"].update({
        "shared_qkv_legacy_matches_qkv_npy": {"ok": shared_ok, "cases": len(legacy)},
        "golden_dual_path_304": {"ok": scalar_ok and golden_ok, "golden_ok": golden_ok,
                                 "scalar_ok": scalar_ok, "expected_files": expected_files, "cases": len(cs)},
        "reference_csv_304": {"ok": ref_csv_ok, "max_metric_abs_diff": max_metric_diff},
        "ref_model_matches_golden_304": {"ok": ref_model_ok},
    })
    C.write_csv(out_dir / "reference_recompute.csv",
                ["exp", "case", "group", "output_sha", "mae", "max_abs"], err_rows)

    # legacy 3.6 V4-RH Icarus normal evidence cross-check
    p36ev = None
    if args.phase36_root:
        base = Path(args.phase36_root) / "runs" / "matrix"
        ev = {}
        for e, mode in enumerate(("lut", "base2")):
            key = f"V4-RH_icarus_sample_e{e}p1c1_normal"
            rp = base / key / "row_result.json"
            if rp.is_file():
                obj = __import__("json").loads(rp.read_text(encoding="utf-8"))
                rr = obj.get("result", {})
                out = base / key / "build" / "rtl_output.mem"
                got_sha = C.words_digest(out) if out.is_file() else ""
                want_sha = ref_map[(e, "sample")]["output_sha"]
                ev[key] = {"status": rr.get("status"), "cycles": rr.get("cycles"),
                           "mismatches": rr.get("mismatches"), "output_sha": got_sha,
                           "reference_sha": want_sha, "ok": rr.get("status") == "PASS"
                           and str(rr.get("cycles")) == "1059" and got_sha == want_sha}
                dst = out_dir / "phase36_reference" / key
                dst.mkdir(parents=True, exist_ok=True)
                (dst / "row_result.json").write_text(__import__("json").dumps(
                    {"source": f"phase36/runs/matrix/{key}/row_result.json",
                     "result": rr, "output_sha_recomputed": got_sha}, indent=2) + "\n", encoding="utf-8")
        p36ev = {"rows": ev, "ok": len(ev) == 2 and all(x["ok"] for x in ev.values())}
    res["checks"]["phase36_v4rh_icarus_normal_crosscheck"] = p36ev

    # tool versions and small smoke test
    tools = {
        "python": sys.version,
        "numpy": np.__version__,
        "platform": platform.platform(),
    }
    try:
        import matplotlib
        tools["matplotlib"] = matplotlib.__version__
    except Exception as exc:
        tools["matplotlib"] = f"missing: {exc}"
    r_iv = C.run_wsl("iverilog -V | head -2 && yosys -V")
    tools["iverilog_yosys"] = (r_iv["stdout"] + r_iv["stderr"]).strip()
    tools["xsim_version"] = xsim4a.version()
    r_viv = C.run_cmd([C.VIVADO_BIN / "vivado.bat", "-version"], timeout=90)
    tools["vivado_version"] = {"rc": r_viv["rc"],
                               "text": " | ".join(x.strip() for x in r_viv["stdout"].splitlines() if x.strip())[:500]}
    smoke_dir = out_dir / "tool_smoke"
    smoke_dir.mkdir(parents=True, exist_ok=True)
    tb = C.VERIF / "tb_tool_smoke.sv"
    work = C.short_work("smoke")
    iv_cmd = f'iverilog -g2012 -s tb_tool_smoke -o "{C.wsl_abs(work / "smoke.vvp")}" "{C.wsl_abs(tb)}"'
    iv_c = C.run_wsl(iv_cmd, log_path=smoke_dir / "iverilog_compile.log")
    iv_r = C.run_wsl(f'vvp "{C.wsl_abs(work / "smoke.vvp")}"', cwd=smoke_dir, log_path=smoke_dir / "iverilog_sim.log")
    xs_dir = smoke_dir / "xsim_case"
    (xs_dir / "build").mkdir(parents=True, exist_ok=True)
    xs = xsim4a.run_case(xs_dir, [tb], "tb_tool_smoke", short_root=C.SHORT_ROOT)
    smoke = {
        "icarus": {"compile_rc": iv_c["rc"], "sim_rc": iv_r["rc"],
                   "pass": "PASS: tool_smoke mul/add errors=0" in iv_r["stdout"]},
        "xsim": {"compile_rc": xs["compile"]["rc"], "sim_rc": xs["sim"]["rc"],
                 "pass": "PASS: tool_smoke mul/add errors=0" in xs["sim_text"]},
    }
    res["tools"] = tools
    res["checks"]["tool_smoke"] = smoke
    res["finished"] = C.now_iso()
    all_ok = (qa_ok and v4_ok and scalar_ok and golden_ok and ref_csv_ok and ref_model_ok and shared_ok
              and smoke["icarus"]["pass"] and smoke["xsim"]["pass"]
              and (canon is None or canon["ok"]) and (zip_chk is None or zip_chk["ok"])
              and (p36ev is None or p36ev["ok"]))
    res["overall_ok"] = bool(all_ok)
    C.write_json(C.REPORTS / "baseline_checks.json", res)
    print(__import__("json").dumps({"overall_ok": res["overall_ok"], "checks": {
        k: (v if not isinstance(v, dict) or "ok" not in v else {"ok": v["ok"]})
        for k, v in res["checks"].items()}, "tools": tools}, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase36-root", default=None)
    ap.add_argument("--phase36-zip", default=None)
    args = ap.parse_args()
    return baseline(args)


if __name__ == "__main__":
    raise SystemExit(main())
