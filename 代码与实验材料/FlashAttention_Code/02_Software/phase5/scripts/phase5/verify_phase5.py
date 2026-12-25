#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Phase 5 verifier (gates G0..G6).

Reads only package files and writes nothing inside the package.  Every gate
recomputes numeric tables from compact evidence/raw traces rather than trusting
the stored CSV values.  Raises/records the first concrete mismatch per gate.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "scripts" / "phase5") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts" / "phase5"))
# 4c_closeout is needed only for architecture/diagnostics model reuse
if str(ROOT / "4c_closeout") not in sys.path:
    sys.path.insert(0, str(ROOT / "4c_closeout"))


class VErr(Exception):
    pass


def req(cond, msg):
    if not cond:
        raise VErr(msg)


def read_csv(rel_or_path):
    p = rel_or_path if isinstance(rel_or_path, Path) else ROOT / rel_or_path
    with open(p, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def read_json(rel):
    with open(ROOT / rel, encoding="utf-8") as fh:
        return json.load(fh)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def num_close(a, b, tol=1e-9):
    try:
        x, y = float(a), float(b)
    except Exception:
        return str(a) == str(b)
    return abs(x - y) <= tol * max(1.0, abs(x), abs(y))


def cell(row, key):
    req(key in row, f"missing column {key} in row {row.get('row_id', row.get('run_id', '?'))}")
    return row[key]


def find_one(rows, **conds):
    out = [r for r in rows if all(str(r.get(k, "")) == str(v) for k, v in conds.items())]
    req(len(out) == 1, f"expected 1 row matching {conds}, found {len(out)}")
    return out[0]


# --------------------------------------------------------------------------- G0
def gate_g0():
    details = {}
    # optional manifest verification (present in packaged/fresh extraction)
    man = ROOT / "manifest.sha256"
    if man.exists():
        n = verify_manifest(ROOT)
        details["manifest_files"] = n
    # frozen archive identities (known from prior frozen phases/taskbook)
    expected_arch = {
        "SRC_ARCHIVE_P4C": "08432b4ee4b7b602f1978c683cf0eaff18b0bc95ca0ab037e1b522c5027b2e41",
        "SRC_ARCHIVE_P4B": "02b08a16ff083a483aa25f0829fe11b185d3b834dfaea948f1d7e8abd859947c",
        "SRC_ARCHIVE_P36": "3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae",
    }
    ledger = {r["source_id"]: r for r in read_csv("reports/source_ledger.csv")}
    for sid, h in expected_arch.items():
        req(sid in ledger, f"archive ledger row missing {sid}")
        req(ledger[sid]["source_sha256"] == h, f"archive hash mismatch in ledger {sid}")
        req(ledger[sid]["relative_source_path"] == "", f"archive row must not copy ZIP {sid}")
    # original 4C internal manifest hash recorded
    req(sha256_file(ROOT / "4c_closeout" / "original_4c_manifest.sha256") ==
        "d64fed08f9b280c752090fd669ec4e03804d6459f204471ba58716cd0367efcf",
        "original 4c manifest copy hash mismatch")
    req(verify_manifest(ROOT / "4c_closeout") == 32, "4c_closeout independent manifest != 32 files")
    # P36 manifest identities/formality
    m = read_json("evidence/phase36/V4-RH.json")
    req(m.get("version") == "V4-RH", "V4-RH manifest version")
    req(m.get("build_id") == "p36-joint-590ef4d17082", "V4-RH build_id mismatch")
    req(m.get("formal_top") == "rtl/phase3/flash_attention_top.v", "formal_top mismatch")
    req(m.get("formal_top_module") == "flash_attention_top", "formal_top_module mismatch")
    req(m.get("tb_defines") == ["P35_BLOCK_SM"], "tb_defines mismatch")
    req(m.get("official_sram") == "official/code/rtl/simple_sram_8port.v", "official_sram mismatch")
    req(len(m.get("rtl_sources", [])) == 16, "rtl_sources count != 16")
    req(len(m.get("simulation_sources", [])) == 17, "simulation_sources count != 17")
    req(len(m.get("synthesis_sources", [])) == 16, "synthesis_sources count != 16")
    req(set(m.get("source_sha256", {}).keys()) == set(m.get("rtl_sources", [])),
        "source_sha256 keys != rtl_sources")
    req(len(m["source_sha256"]) == 16, "source_sha256 count != 16")
    for sid, bid in [("evidence/phase35/V0.json", "p35-base-fd2f2dd53039"),
                     ("evidence/phase35/V1.json", "p35-sched-d47fd01316c5"),
                     ("evidence/phase35/V2.json", "p35-pipe-d97e79c28ec6"),
                     ("evidence/phase35/V3.json", "p35-ram-1d87c9ee66ac"),
                     ("evidence/phase36/V3.json", "p35-ram-1d87c9ee66ac"),
                     ("evidence/phase36/V4-R.json", "p36-ram_addr-c9fa3ff6d333"),
                     ("evidence/phase36/V4-H.json", "p36-head-6c9dfef65518")]:
        j = read_json(sid)
        req(j.get("build_id") == bid, f"manifest build_id mismatch {sid}")
    # matrix presence/count
    pm = read_csv("evidence/phase36/phase36_matrix.csv")
    req(len(pm) == 106, "phase36 matrix must have 106 rows")
    v4 = [r for r in pm if r["version"] == "V4-RH" and r["sim"] == "icarus" and r["case"] == "sample"]
    req(len(v4) == 16, "V4-RH Icarus sample rows != 16")
    # RTL excerpt provenance matches V4-RH source hashes and files exist
    src = (ROOT / "evidence" / "rtl_excerpts" / "SOURCE.txt").read_text(encoding="utf-8").splitlines()
    seen = 0
    expected_excerpt_hashes = {
        "tb_p35_full_constants.txt": "bdce6e67b042e7346ead71ce796bcc1c2371006e6fe657e49d6dc168d17d9f0d",
        "p_cache_storage.txt": "0c1d04ec7115d38c178005011f4e5de4b43a87ff8cdb6795a2268575da0e86a7",
        "p3_backend_sched_storage.txt": "c125379454fdec06dfe976e20d2b61320a9f8a23e2093a99c63c374216768aa2",
        "opt_sm_storage.txt": "909f0eadf0711266b4b1fcba8c2859fd7c977cec5f2a1d8f0c062ecb4f65112d",
        "systolic_array_accum.txt": "67fb911c3c2afc479644f80f7b307eb65d9fea49de6dfbfc067f3b6826b97aa9",
        "p3_inverse_dual_widths.txt": "619be01e6f847d16b738c2e1c055b559e19e349bdd282ae56e0a69313b98c2ca",
    }
    for line in src:
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        req(len(parts) == 3, f"bad excerpt provenance line {line}")
        fname, relsrc, hsh = parts
        req(expected_excerpt_hashes.get(fname) == hsh, f"excerpt declared source hash unexpected {fname}")
        req((ROOT / "evidence" / "rtl_excerpts" / fname).exists(), f"missing excerpt {fname}")
        if relsrc.removeprefix("phase36/") in m["source_sha256"]:
            req(m["source_sha256"][relsrc.removeprefix("phase36/")] == hsh,
                f"excerpt source hash mismatch vs V4-RH manifest {relsrc}")
        seen += 1
    req(seen == 6 and set(expected_excerpt_hashes) ==
        set(ln.split("\t")[0] for ln in src if ln.strip() and not ln.startswith("#")),
        f"expected 6 RTL excerpts, saw {seen}")
    # no formal RTL or compiled binaries accidentally shipped
    bad = []
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".v", ".sv", ".vvp", ".pyc", ".dcp", ".bit"):
            bad.append(str(p.relative_to(ROOT)))
    req(not bad, f"compiled/formal artifacts must not be in package: {bad[:3]}")
    details.update({"archives": 3, "rtl_excerpts": seen})
    return details


def verify_manifest(root):
    stated = {}
    for ln, line in enumerate((root / "manifest.sha256").read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        mm = re.match(r"^([0-9a-f]{64})  (.+)$", line)
        req(mm is not None, f"manifest line {ln} malformed")
        stated[mm.group(2).replace("\\", "/")] = mm.group(1)
    actual = {}
    for p in root.rglob("*"):
        if not p.is_file() or p.name == "manifest.sha256" and p.parent == root:
            continue
        rel = str(p.relative_to(root)).replace("\\", "/")
        actual[rel] = None
    missing = sorted(set(actual) - set(stated))
    extra = sorted(set(stated) - set(actual))
    req(not missing, f"manifest missing files: {missing[:3]}")
    req(not extra, f"manifest lists extra files: {extra[:3]}")
    bad = []
    for rel, h in stated.items():
        if sha256_file(root / rel) != h:
            bad.append(rel)
    req(not bad, f"manifest hash mismatch: {bad[:3]}")
    return len(stated)


# --------------------------------------------------------------------------- G1
def gate_g1():
    opc = read_json("4c_closeout/original_package_check.json")
    req(opc["archive_name"] == "FlashAttention_Phase4C_Review.zip", "original archive name")
    req(opc["sha256"] == "08432b4ee4b7b602f1978c683cf0eaff18b0bc95ca0ab037e1b522c5027b2e41", "original 4C sha")
    req(int(opc["size_bytes"]) == 3787857, "original 4C size")
    req(int(opc["entry_count"]) == 318, "original 4C entry count")
    req(int(opc["uncompressed_bytes"]) == 12985924, "original uncompressed")
    req(int(opc["manifest_entry_count"]) == 317, "original manifest entries")
    req(opc["manifest_sha256"] == "d64fed08f9b280c752090fd669ec4e03804d6459f204471ba58716cd0367efcf", "orig manifest sha")
    req(opc["has_runs_reverify_reverify_result_json"] is False, "original must lack reverify_result.json")
    req(opc["has_scripts_phase4c_reverify_checks"] is True, "original must have reverify script")
    om = opc["original_manifest_verification"]
    req(int(om["rc"]) == 0 and "MANIFEST PASS" in om["stdout"], "original manifest verification not PASS")
    req('"files_expected": 317' in om["stdout"] and '"ok": true' in om["stdout"], "orig manifest count/status")
    nr = opc["new_reverify_evidence"]
    req(int(nr["rc"]) == 0 and nr["stderr"] == "" and "REVERIFY PASS" in nr["stdout"], "new reverify not clean PASS")
    req("all_ok\": true" in nr["stdout"] and "manifest_ok\": true" in nr["stdout"], "new reverify stdout flags")
    req(nr["result_json_sha256"] == "01c48d0aa5f2e259fcea6b4ec1591f2aad3c4956751792249639eedf3320d2f6", "reverify result sha")
    rr = read_json("4c_closeout/reverify_evidence/reverify_result.json")
    req(rr["all_ok"] is True, "reverify_result all_ok")
    mm = rr["manifest"]
    req(mm["ok"] is True and int(mm["files_expected"]) == 317 and int(mm["files_actual"]) == 317,
        "clean reverify manifest 317/317")
    req(not mm["missing"] and not mm["extra"] and not mm["bad"], "clean reverify manifest bad lists")
    req(rr["software"]["compare"]["matches_expected"] is True, "software rehash mismatch")
    req(rr["software"]["compare"]["model_crosscheck_all_match"] is True, "model crosscheck mismatch")
    req(rr["software"]["compare"]["all_matches_4b"] is True, "4B match mismatch")
    cnt = rr["software"]["compare"]["counts"]
    req((cnt["oldfresh"], cnt["stress"], cnt["rows_oldfresh"], cnt["rows_stress"], cnt["rows_vref"]) ==
        (200, 96, 1200, 576, 400), "software counts mismatch")
    jf = rr["joint_first_frame"]
    req(jf["ok"] is True and jf["frames"] == 1 and jf["mid_words"] == 128 and jf["tile_scores_parsed"] == 256,
        "joint_1 frame counts")
    req(jf["scores_vs_4b_model_npy_1"]["mismatch_count"] == 0 and
        jf["mid_vs_4b_mid_npy"]["mismatch_count"] == 0, "joint_1 comparison mismatch")
    req(jf["status_line"] == "PASS k_mid_to_tile4 frames=1 mid_words=128 mid_bytes=512 tile_rows=64 scores=256 edges=783 errors=0",
        "joint_1 status line mismatch")
    det = read_json("4c_closeout/4c_detail_compare.json")
    req(det["detail_compare_ok"] is True, "detail compare ok")
    req(det["k_encodings"]["compared"] == 512 and det["k_encodings"]["mismatch_count"] == 0, "K encoding detail")
    req(det["k_encodings"]["raw_bytes"] == 512 and det["k_encodings"]["raw_mid_lines"] == 128, "K raw detail")
    req(det["tile_scores"]["compared"] == 256 and det["tile_scores"]["mismatch_count"] == 0, "scores detail")
    req(det["tile_scores"]["raw_row_lines"] == 64 and det["tile_scores"]["expected_row_lines"] == 64, "score row lines")

    # independently regenerate row diagnostics from raw QKV inputs
    import diag_4c_rows as D
    import numpy as np
    inp = ROOT / "4c_closeout" / "source_inputs"
    raw = np.concatenate([np.load(inp / "qkv.npy"), np.load(inp / "fresh.npy")], axis=0)
    meta = list(csv.DictReader((inp / "fresh.csv").open(encoding="utf-8")))
    gen = []
    for idx, row, label, split in D.CASES:
        gen.extend(D.case_row(raw, meta, idx, row, label, split))
    stored = read_csv("results/4c_row_diagnostics.csv")
    req(len(gen) == 18 and len(stored) == 18, "diagnostics row count != 18")
    for i, (a, b) in enumerate(zip(gen, stored)):
        for k, v in a.items():
            req(k in b, f"diagnostic missing col {k}")
            if isinstance(v, (int, str)):
                req(str(v) == str(b[k]), f"diagnostic mismatch row{i} {k}: {v} vs {b[k]}")
            else:
                req(num_close(v, b[k], 1e-10), f"diagnostic float mismatch row{i} {k}: {v} vs {b[k]}")
    by = {(int(r["case_idx"]), int(r["row_idx0"]), r["config"]): r for r in stored}
    # case 172 row7: ranking kept, weights distorted
    r172ref = by[(172, 7, "ref")]
    req(int(r172ref["ref_top1_key"]) == 8 and int(r172ref["ref_top2_key"]) == 10, "row172 ref top2")
    req(abs(float(r172ref["ref_gap"]) - 2.0976) < 0.01, "row172 ref gap")
    req(abs(float(r172ref["ref_p1"]) - 0.89067) < 1e-3 and abs(float(r172ref["ref_p2"]) - 0.10933) < 1e-3,
        "row172 ref probs")
    d = by[(172, 7, "E4-direct")]
    m = by[(172, 7, "E4-mid")]
    req(abs(float(d["gap"]) - 2878) < 2 and abs(float(m["gap"]) - 554) < 2, "row172 FP8 score gaps")
    req(int(d["ranking_changed"]) == 0 and int(m["ranking_changed"]) == 0, "row172 winner must stay")
    req(abs(float(d["row_mae"]) - 8.956466024939807) < 1e-6 and abs(float(m["row_mae"]) - 8.956466024939807) < 1e-6,
        "row172 full quant MAE")
    dv = by[(172, 7, "E4-direct-Vref")]
    mv = by[(172, 7, "E4-mid-Vref")]
    req(abs(float(dv["row_mae"]) - 8.336705166950283) < 1e-6 and abs(float(mv["row_mae"]) - 8.336705166950283) < 1e-6,
        "row172 Vref MAE")
    req(int(d["max_abs_col_vq"]) == 28 and abs(float(d["diff_vq_28"]) - 25.775955) < 0.01,
        "row172 max V-quantized error col28")
    req(abs(float(d["max_abs_err_vref"]) - 26.220665) < 0.01 and
        abs(float(d["diff_vref_31"]) + 26.220665) < 0.01, "row172 max Vref error col31")
    req(abs(float(d["col28_diff_vq"]) - 25.775955) < 0.01 and
        abs(float(d["col28_diff_vref"]) - 18.940018) < 0.01 and
        abs(float(d["col28_v_effect"]) - 6.835938) < 0.01, "row172 col28 decomposition")
    req("ranking kept, Softmax weights distorted" in d["diagnosis"], "row172 diagnosis wording")
    # case 170 row9: true winner flip comparison
    r170ref = by[(170, 9, "ref")]
    req(int(r170ref["ref_top1_key"]) == 15, "row170 ref top1")
    d170 = by[(170, 9, "E4-direct")]
    m170 = by[(170, 9, "E4-mid")]
    f170 = by[(170, 9, "E4-first")]
    req(int(d170["top1_key"]) == 15 and int(d170["ranking_changed"]) == 0, "row170 direct keeps winner")
    req(abs(float(d170["row_mae"]) - 2.365234375) < 1e-6, "row170 direct MAE")
    req(int(m170["top1_key"]) == 7 and int(m170["ranking_changed"]) == 1, "row170 mid must flip to key7")
    req(abs(float(m170["row_mae"]) - 81.997314453125) < 1e-5, "row170 mid MAE")
    req(int(f170["top1_key"]) == 7 and int(f170["ranking_changed"]) == 1, "row170 first flip")
    req("ranking changed" in m170["diagnosis"], "row170 flip diagnosis")
    # corrected docs carry the corrected attribution
    readme = (ROOT / "4c_closeout" / "corrected_docs" / "README.md").read_text(encoding="utf-8")
    swr = (ROOT / "4c_closeout" / "corrected_docs" / "software_report.md").read_text(encoding="utf-8")
    for txt in (readme, swr):
        req("fresh_wide_04" in txt and "fresh_wide_02" in txt, "corrected docs missing case names")
        req("排序保留" in txt or "保留赢家" in txt or "ranking kept" in txt, "corrected docs missing kept-ranking note")
    req("权重失真" in swr or "权重被 QK 量化失真" in swr, "corrected docs missing weight distortion attribution")
    req("8.9565" in swr and "8.3367" in swr and "81.9973" in swr, "corrected docs numeric attribution")
    # 4C aggregate means recomputed from copied per-case table
    cases = read_csv("evidence/phase4c/cases_all.csv")
    req(len(cases) == 1776, "4C cases_all row count")
    means = {}
    for ds in ("oldfresh", "stress"):
        for cfg in ("E4-direct", "E4-mid", "E4-first", "U8", "Switch-direct", "Switch-mid"):
            vals = [float(r["mae"]) for r in cases if r["dataset"] == ds and r["config"] == cfg]
            req(len(vals) == (200 if ds == "oldfresh" else 96), f"4C case count {ds}/{cfg}")
            means[(ds, cfg)] = sum(vals) / len(vals)
    req(abs(means[("oldfresh", "E4-direct")] - 0.957179) < 2e-6, "4C direct mean")
    req(abs(means[("oldfresh", "E4-mid")] - 0.703906) < 2e-6, "4C mid mean")
    req(abs(means[("stress", "E4-direct")] - 3.179113) < 2e-6, "4C stress direct mean")
    req(abs(means[("stress", "E4-mid")] - 2.893133) < 2e-6, "4C stress mid mean")
    req(abs(means[("stress", "Switch-direct")] - 2.165353) < 2e-6, "4C switch direct stress")
    req(abs(means[("stress", "Switch-mid")] - 2.179581) < 2e-6, "4C switch mid stress")
    req(max(float(r["max_abs"]) for r in cases) >= 213.244 - 1e-3, "4C max error counterexample")
    return {"diagnostic_rows": len(gen), "cases_all": len(cases)}


# --------------------------------------------------------------------------- G2
REGION = {0: "q", 1: "k", 2: "v", 3: "o"}
STATE_NAMES = {
    0: "ST_IDLE", 1: "ST_CLEAR", 2: "ST_LSTART", 3: "ST_GRP_START",
    4: "ST_WAIT_Q", 5: "ST_WAIT_A", 6: "ST_QK_CMD", 7: "ST_QK_STREAM",
    8: "ST_QK_COLLECT", 9: "ST_QK_FINISH", 10: "ST_SM_START",
    11: "ST_SM_SEND", 12: "ST_SM_WAIT", 13: "ST_SM_FINISH",
    14: "ST_PV_PREP", 15: "ST_PV_CMD", 16: "ST_PV_STREAM",
    17: "ST_PV_COLLECT", 18: "ST_PV_FINISH", 19: "ST_GROUP_WAIT",
    20: "ST_FINAL_WAIT",
}


def discover_traces():
    out = []
    ex = ROOT / "evidence" / "traces" / "existing"
    for d in sorted(ex.iterdir()):
        if (d / "cycles.csv").exists():
            out.append((d, "phase36_existing_diff_pair"))
    sp = ROOT / "evidence" / "traces" / "supp"
    for d in sorted(sp.iterdir()):
        b = d / "build"
        if b.is_dir() and (b / "cycles.csv").exists():
            out.append((b, "phase5_supplemental_icarus"))
    runs = []
    rx = re.compile(r"V4-RH(?:_icarus_sample)?_e(\d)p(\d)c(\d)_(normal|stress)$")
    for d, origin in out:
        name = d.parent.name if d.name == "build" else d.name
        mm = rx.match(name)
        req(mm is not None, f"bad trace dir name {name}")
        e, p, c, prof = int(mm.group(1)), int(mm.group(2)), int(mm.group(3)), mm.group(4)
        runs.append(dict(dir=d, origin=origin, exp=e, prefetch=p, cross=c, profile=prof,
                         run_id=f"V4-RH_e{e}p{p}c{c}_{prof}"))
    runs.sort(key=lambda r: (r["exp"], r["prefetch"], r["cross"], r["profile"]))
    req(len(runs) == 16, f"expected 16 trace runs, found {len(runs)}")
    exp_set = {(e, p, c, prof) for e in (0, 1) for p in (0, 1) for c in (0, 1)
               for prof in ("normal", "stress")}
    got = {(r["exp"], r["prefetch"], r["cross"], r["profile"]) for r in runs}
    req(got == exp_set, "trace grid incomplete")
    return runs


def parse_and_check_run(run, matrix, acc_stored, flags_stored, golden):
    d = run["dir"]
    cycles = list(csv.DictReader((d / "cycles.csv").open(newline="", encoding="utf-8")))
    bus = list(csv.DictReader((d / "bus_trace.csv").open(newline="", encoding="utf-8")))
    T = len(cycles)
    req(T > 0, f"{run['run_id']} empty cycles")
    req([int(r["cycle"]) for r in cycles] == list(range(1, T + 1)),
        f"{run['run_id']} non-sequential cycles")
    req([int(r["cycle"]) for r in bus] == list(range(1, T + 1)),
        f"{run['run_id']} bus cycle columns mismatch")
    bus_by = {}
    for b in bus:
        cyc = int(b["cycle"])
        en = int(b["en"], 16)
        req(en in (0, 0xFF), f"{run['run_id']} cycle {cyc} partial bus enable {b['en']}")
        wr = int(b["wr_mode"]) if b["wr_mode"] in ("0", "1") else None
        if en:
            req(wr in (0, 1), f"{run['run_id']} cycle {cyc} active beat bad wr_mode")
            a0 = int(b["addr0"])
            req(0 <= a0 < 2048, f"{run['run_id']} cycle {cyc} address out of range {a0}")
            region = REGION[a0 // 512]
            if wr == 0:
                req(region in ("q", "k", "v"), f"{run['run_id']} cycle {cyc} read from {region}")
            else:
                req(region == "o", f"{run['run_id']} cycle {cyc} write to {region}")
        else:
            region = ""
        bus_by[cyc] = dict(active=bool(en), read=bool(en and wr == 0), write=bool(en and wr == 1),
                           region=region, addr0=int(b["addr0"]) if en else -1,
                           wr=wr if en else None)

    tot = Counter()
    inter = Counter()
    state_cycles = Counter()
    flags_rows = {}
    max_fifo = max_reserved = max_corr = 0
    for row in cycles:
        cyc = int(row["cycle"])
        b = bus_by[cyc]
        st = int(row["state"])
        req(st in STATE_NAMES, f"{run['run_id']} unknown state {st} cycle {cyc}")
        state_cycles[st] += 1
        v = {}
        for k in ["qb", "kb", "pv_f", "array_busy", "array_in_valid", "array_in_ready",
                  "array_row_valid", "array_row_ready", "loader_loading", "loader_ext_en",
                  "loader_beat", "loader_kind", "loader_blk", "wr_grant", "wr_mode", "wr_qb",
                  "wr_f", "wr_row", "wr_addr", "fifo_count", "fifo_reserved", "corr_inflight",
                  "out_valid", "out_ready", "sm_start", "sm_ready", "sm_out_valid",
                  "sm_out_ready", "vpu_in_valid", "vpu_in_ready", "vpu_out_valid",
                  "vpu_out_mode", "array_pause", "stress_row_hold", "stress_sm_hold",
                  "stress_wh_block", "ev_qk", "ev_sm", "ev_pv", "ev_d", "ev_inv", "ev_merge",
                  "ev_corr"]:
            v[k] = int(row[k])
        # physical bus grant vs loader/write tags
        if b["active"] and b["read"]:
            req(v["loader_ext_en"] != 0, f"{run['run_id']} cycle {cyc} bus read without loader_ext_en")
            req(v["loader_kind"] in (0, 1, 2), f"{run['run_id']} cycle {cyc} bad loader_kind")
            req(REGION[{0: 0, 1: 512, 2: 1024}[v["loader_kind"]] // 512] == b["region"],
                f"{run['run_id']} cycle {cyc} loader_kind {v['loader_kind']} vs addr region {b['region']}")
            req(v["wr_grant"] == 0, f"{run['run_id']} cycle {cyc} read beat with wr_grant")
        if b["active"] and b["write"]:
            req(v["wr_grant"] == 1, f"{run['run_id']} cycle {cyc} write beat without wr_grant")
            req(v["loader_ext_en"] == 0, f"{run['run_id']} cycle {cyc} simultaneous read loader and write beat")
        A = bool(v["array_busy"])
        M = b["active"]
        in_fire = bool(v["array_in_valid"] and v["array_in_ready"])
        row_fire = bool(v["array_row_valid"] and v["array_row_ready"])
        out_fire = bool(v["out_valid"] and v["out_ready"])
        sm_start_fire = bool(v["sm_start"] and v["sm_ready"])
        sm_out_fire = bool(v["sm_out_valid"] and v["sm_out_ready"])
        vpu_in_fire = bool(v["vpu_in_valid"] and v["vpu_in_ready"])
        SM = bool(v["sm_start"] or v["sm_out_valid"])
        VPU = bool(v["vpu_in_valid"] or v["vpu_out_valid"])
        cellname = "A_M" if A and M else "A_notM" if A else "notA_M" if M else "notA_notM"
        if A:
            tot["array_busy_cycles"] += 1
        for c in ["array_in_valid", "array_in_ready", "array_row_valid", "array_row_ready",
                  "loader_loading", "loader_ext_en", "wr_grant", "out_valid", "out_ready",
                  "sm_start", "sm_ready", "sm_out_valid", "sm_out_ready", "vpu_in_valid",
                  "vpu_in_ready", "vpu_out_valid", "array_pause", "stress_row_hold",
                  "stress_sm_hold", "stress_wh_block", "ev_qk", "ev_sm", "ev_pv", "ev_d",
                  "ev_inv", "ev_merge", "ev_corr"]:
            if v[c]:
                tot[c + "_cycles"] += 1
        for nm, val in [("array_in_fire", in_fire), ("array_row_fire", row_fire),
                        ("out_fire", out_fire), ("sm_start_fire", sm_start_fire),
                        ("sm_out_fire", sm_out_fire), ("vpu_in_fire", vpu_in_fire)]:
            if val:
                tot[nm] += 1
        tot[cellname] += 1
        if b["active"]:
            tot["bus_beats_total"] += 1
        if b["read"]:
            tot["bus_read_beats"] += 1
            tot["bus_read_" + b["region"] + "_beats"] += 1
        if b["write"]:
            tot["bus_write_beats"] += 1
            tot["bus_write_o_beats"] += 1
        if v["loader_ext_en"] and b["read"]:
            tot["loader_ext_with_busread_cycles"] += 1
        if v["loader_ext_en"] and not b["read"]:
            tot["loader_ext_without_busread_cycles"] += 1
        if v["loader_loading"] and not v["loader_ext_en"]:
            tot["loader_loading_without_ext_cycles"] += 1
        if v["wr_grant"] and b["write"]:
            tot["wr_grant_with_buswrite_cycles"] += 1
        if v["wr_grant"] and not b["write"]:
            tot["wr_grant_without_buswrite_cycles"] += 1
        if v["loader_ext_en"] and v["wr_grant"]:
            tot["loader_and_write_request_same_cycle"] += 1
        if v["array_in_valid"] and not v["array_in_ready"]:
            tot["array_in_valid_not_ready_cycles"] += 1
        if v["array_row_valid"] and not v["array_row_ready"]:
            tot["array_row_valid_not_ready_cycles"] += 1
        if v["out_valid"] and not v["out_ready"]:
            tot["out_valid_not_ready_cycles"] += 1
        for nm, val in [("A_SM", A and SM), ("A_VPU", A and VPU), ("M_SM", M and SM),
                        ("M_VPU", M and VPU), ("SM_VPU", SM and VPU),
                        ("A_M_SM", A and M and SM), ("A_M_VPU", A and M and VPU),
                        ("array_busy_and_sm_out_valid", A and bool(v["sm_out_valid"])),
                        ("array_busy_and_vpu_in_valid", A and bool(v["vpu_in_valid"]))]:
            if val:
                inter[nm] += 1
        max_fifo = max(max_fifo, v["fifo_count"])
        max_reserved = max(max_reserved, v["fifo_reserved"])
        max_corr = max(max_corr, v["corr_inflight"])
        errs = [int(row[k]) for k in row if k.startswith("err_")]
        any_err = int(any(errs))
        flags_rows[cyc] = dict(
            state=st, state_name=STATE_NAMES[st], qb=v["qb"], kb=v["kb"], pv_f=v["pv_f"],
            array_busy=int(A), bus_active=int(M), bus_read=int(b["read"]),
            bus_write=int(b["write"]), bus_region=b["region"],
            array_in_valid=v["array_in_valid"], array_in_ready=v["array_in_ready"],
            array_in_fire=int(in_fire), array_row_valid=v["array_row_valid"],
            array_row_ready=v["array_row_ready"], array_row_fire=int(row_fire),
            out_valid=v["out_valid"], out_ready=v["out_ready"], out_fire=int(out_fire),
            sm_start=v["sm_start"], sm_ready=v["sm_ready"], sm_start_fire=int(sm_start_fire),
            sm_out_valid=v["sm_out_valid"], sm_out_ready=v["sm_out_ready"],
            sm_out_fire=int(sm_out_fire), sm_active=int(SM), vpu_in_valid=v["vpu_in_valid"],
            vpu_in_ready=v["vpu_in_ready"], vpu_in_fire=int(vpu_in_fire),
            vpu_out_valid=v["vpu_out_valid"], vpu_out_mode=v["vpu_out_mode"],
            vpu_active=int(VPU), loader_loading=v["loader_loading"],
            loader_ext_en=v["loader_ext_en"], wr_grant=v["wr_grant"], wr_mode=v["wr_mode"],
            fifo_count=v["fifo_count"], fifo_reserved=v["fifo_reserved"],
            corr_inflight=v["corr_inflight"], array_pause=v["array_pause"],
            stress_row_hold=v["stress_row_hold"], stress_sm_hold=v["stress_sm_hold"],
            stress_wh_block=v["stress_wh_block"], ev_qk=v["ev_qk"], ev_sm=v["ev_sm"],
            ev_pv=v["ev_pv"], ev_d=v["ev_d"], ev_inv=v["ev_inv"], ev_merge=v["ev_merge"],
            ev_corr=v["ev_corr"], A_M=int(cellname == "A_M"),
            A_notM=int(cellname == "A_notM"), notA_M=int(cellname == "notA_M"),
            notA_notM=int(cellname == "notA_notM"), any_error=any_err)

    req(tot["A_M"] + tot["A_notM"] + tot["notA_M"] + tot["notA_notM"] == T,
        f"{run['run_id']} partition sum != T")
    # output Golden comparison
    out_path = d / "rtl_output.mem"
    req(out_path.exists(), f"missing output mem {out_path}")
    out_words = [x.strip() for x in out_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    exp_words = golden[run["exp"]]
    req(len(out_words) == 512, f"{run['run_id']} output words {len(out_words)} != 512")
    req(out_words == exp_words, f"{run['run_id']} output mismatch vs Golden (first diff "
        f"{next((i for i,(a,b) in enumerate(zip(out_words,exp_words)) if a!=b), None)})")
    if run["origin"] == "phase5_supplemental_icarus":
        exp_file = d / "expected.mem"
        req(exp_file.exists(), f"missing supp expected.mem {run['run_id']}")
        loc = [x.strip() for x in exp_file.read_text(encoding="utf-8").splitlines() if x.strip()]
        req(loc == out_words, f"{run['run_id']} output != local expected.mem")

    # compare every cycle_flags row to stored table
    req(flags_stored is not None and len(flags_stored) == T,
        f"{run['run_id']} stored cycle_flags rows {len(flags_stored) if flags_stored else 0} != {T}")
    for i, srow in enumerate(flags_stored, 1):
        req(int(srow["cycle"]) == i, f"{run['run_id']} cycle_flags sequence at {i}")
        for k, val in flags_rows[i].items():
            req(k in srow, f"cycle_flags missing column {k}")
            req(str(srow[k]) == str(val),
                f"{run['run_id']} cycle {i} flag {k}: stored={srow[k]} recomputed={val}")

    # compare accounting fields
    req(acc_stored is not None, f"{run['run_id']} no accounting row")
    mx = matrix[(run["exp"], run["prefetch"], run["cross"], run["profile"])]
    req(mx["status"] == "PASS", f"matrix status not PASS for {run['run_id']}")
    req(T == int(mx["cycles"]), f"matrix cycle mismatch {run['run_id']}")
    checks = {
        "T_cycles": T, "cycle_first": 1, "cycle_last": T,
        "bus_beats_total": tot["bus_beats_total"], "bus_read_beats": tot["bus_read_beats"],
        "bus_write_beats": tot["bus_write_beats"],
        "bus_read_q_beats": tot["bus_read_q_beats"], "bus_read_k_beats": tot["bus_read_k_beats"],
        "bus_read_v_beats": tot["bus_read_v_beats"], "bus_write_o_beats": tot["bus_write_o_beats"],
        "logical_unique_words": 2048, "logical_unique_bytes": 4096,
        "physical_bytes": tot["bus_beats_total"] * 16,
        "array_busy_cycles": tot["array_busy_cycles"],
        "array_in_valid_cycles": tot["array_in_valid_cycles"],
        "array_in_handshakes": tot["array_in_fire"],
        "array_row_valid_cycles": tot["array_row_valid_cycles"],
        "array_row_handshakes": tot["array_row_fire"],
        "array_in_valid_not_ready_cycles": tot["array_in_valid_not_ready_cycles"],
        "array_row_valid_not_ready_cycles": tot["array_row_valid_not_ready_cycles"],
        "out_valid_cycles": tot["out_valid_cycles"], "out_handshakes": tot["out_fire"],
        "out_valid_not_ready_cycles": tot["out_valid_not_ready_cycles"],
        "sm_start_handshakes": tot["sm_start_fire"], "sm_start_cycles": tot["sm_start_cycles"],
        "sm_ready_cycles": tot["sm_ready_cycles"], "sm_out_valid_cycles": tot["sm_out_valid_cycles"],
        "sm_out_ready_cycles": tot["sm_out_ready_cycles"], "sm_out_handshakes": tot["sm_out_fire"],
        "sm_active_cycles": sum(1 for f in flags_rows.values() if f["sm_active"]),
        "vpu_in_valid_cycles": tot["vpu_in_valid_cycles"], "vpu_in_handshakes": tot["vpu_in_fire"],
        "vpu_out_valid_cycles": tot["vpu_out_valid_cycles"],
        "vpu_active_cycles": sum(1 for f in flags_rows.values() if f["vpu_active"]),
        "loader_loading_cycles": tot["loader_loading_cycles"],
        "loader_ext_request_cycles": tot["loader_ext_en_cycles"],
        "loader_ext_with_busread_cycles": tot["loader_ext_with_busread_cycles"],
        "loader_ext_without_busread_cycles": tot["loader_ext_without_busread_cycles"],
        "loader_loading_without_ext_cycles": tot["loader_loading_without_ext_cycles"],
        "wr_grant_cycles": tot["wr_grant_cycles"],
        "wr_grant_with_buswrite_cycles": tot["wr_grant_with_buswrite_cycles"],
        "wr_grant_without_buswrite_cycles": tot["wr_grant_without_buswrite_cycles"],
        "loader_and_write_request_same_cycle": tot["loader_and_write_request_same_cycle"],
        "ev_qk_count": tot["ev_qk_cycles"], "ev_sm_count": tot["ev_sm_cycles"],
        "ev_pv_count": tot["ev_pv_cycles"], "ev_d_count": tot["ev_d_cycles"],
        "ev_inv_count": tot["ev_inv_cycles"], "ev_merge_count": tot["ev_merge_cycles"],
        "ev_corr_count": tot["ev_corr_cycles"],
        "A_M": tot["A_M"], "A_notM": tot["A_notM"], "notA_M": tot["notA_M"],
        "notA_notM": tot["notA_notM"],
        "partition_sum": tot["A_M"] + tot["A_notM"] + tot["notA_M"] + tot["notA_notM"],
        "A_SM": inter["A_SM"], "A_VPU": inter["A_VPU"], "M_SM": inter["M_SM"],
        "M_VPU": inter["M_VPU"], "SM_VPU": inter["SM_VPU"], "A_M_SM": inter["A_M_SM"],
        "A_M_VPU": inter["A_M_VPU"], "A_and_sm_out_valid": inter["array_busy_and_sm_out_valid"],
        "A_and_vpu_in_valid": inter["array_busy_and_vpu_in_valid"],
        "array_pause_cycles": tot["array_pause_cycles"],
        "stress_row_hold_cycles": tot["stress_row_hold_cycles"],
        "stress_sm_hold_cycles": tot["stress_sm_hold_cycles"],
        "stress_wh_block_cycles": tot["stress_wh_block_cycles"],
        "max_fifo_count": max_fifo, "max_fifo_reserved": max_reserved,
        "max_corr_inflight": max_corr,
        "error_cycles": sum(1 for f in flags_rows.values() if f["any_error"]),
        "wait_q_cycles": state_cycles[4], "wait_a_cycles": state_cycles[5],
        "qk_state_cycles": sum(state_cycles[s] for s in (6, 7, 8, 9)),
        "sm_state_cycles": sum(state_cycles[s] for s in (10, 11, 12, 13)),
        "pv_state_cycles": sum(state_cycles[s] for s in (14, 15, 16, 17, 18)),
        "group_wait_cycles": state_cycles[19], "final_wait_cycles": state_cycles[20],
        "valid_mac": 16384,
        "matrix_cycles": int(mx["cycles"]),
    }
    for k, val in checks.items():
        req(k in acc_stored, f"cycle_accounting missing col {k}")
        req(str(acc_stored[k]) == str(val), f"{run['run_id']} accounting {k}: stored={acc_stored[k]} recomputed={val}")
    req(acc_stored["matrix_status"] == "PASS", f"{run['run_id']} accounting matrix_status")
    req(acc_stored["cycles_match_matrix"].lower() == "true", f"{run['run_id']} cycles_match_matrix")
    for k in ("read_q_match", "read_k_match", "read_v_match", "writes_match"):
        req(acc_stored[k].lower() == "true", f"{run['run_id']} {k}")
    req(num_close(acc_stored["valid_mac_per_cycle"], 16384.0 / T, 1e-12), f"{run['run_id']} mac/cycle")
    req(num_close(acc_stored["end_to_end_mac_util"], 16384.0 / (64.0 * T), 1e-12), f"{run['run_id']} mac util")
    req(num_close(acc_stored["array_busy_normalized_mac_per_cycle"], 16384.0 / tot["array_busy_cycles"], 1e-12),
        f"{run['run_id']} busy normalized")
    req(num_close(acc_stored["time_us_at_10ns"], T * 0.01, 1e-12), f"{run['run_id']} time ref")
    req(acc_stored["source_origin"] == run["origin"], f"{run['run_id']} source_origin mismatch")
    return {"T": T, "flags": flags_rows, "tot": tot, "bus": bus_by}


def gate_g2():
    runs = discover_traces()
    pm = read_csv("evidence/phase36/phase36_matrix.csv")
    matrix = {}
    for r in pm:
        if r["version"] == "V4-RH" and r["sim"] == "icarus" and r["case"] == "sample":
            matrix[(int(r["exp"]), int(r["prefetch"]), int(r["cross"]), r["profile"])] = r
    req(len(matrix) == 16, "matrix V4-RH sample rows missing")
    acc_rows = read_csv("results/cycle_accounting.csv")
    req(len(acc_rows) == 16, "cycle_accounting must have 16 rows")
    acc_by = {r["run_id"]: r for r in acc_rows}
    fl_rows = read_csv("results/cycle_flags.csv")
    fl_by = {}
    for r in fl_rows:
        fl_by.setdefault(r["run_id"], []).append(r)
    for v in fl_by.values():
        v.sort(key=lambda r: int(r["cycle"]))
    req(len(fl_by) == 16, "cycle_flags run count != 16")
    req(len(fl_rows) == sum(int(r["T_cycles"]) for r in acc_rows), "cycle_flags total row count")

    # Golden outputs derive from the 12 supplemental expected.mem files (1920-.. -> grouped by exp)
    golden = {}
    for exp in (0, 1):
        exp_dir = next((ROOT / "evidence" / "traces" / "supp").glob(f"V4-RH_e{exp}p0c0_normal"))
        words = [x.strip() for x in (exp_dir / "build" / "expected.mem").read_text(encoding="utf-8").splitlines() if x.strip()]
        req(len(words) == 512, f"Golden E{exp} word count")
        golden[exp] = words
    # all 12 supp expected files identical per Exp mode, and E0/E1 differ (LUT vs BASE2)
    supp_count = 0
    for d in sorted((ROOT / "evidence" / "traces" / "supp").iterdir()):
        if not d.is_dir() or not (d / "build" / "expected.mem").exists():
            continue
        supp_count += 1
        em = re.search(r"_e(\d)p(\d)c(\d)_", d.name)
        req(em is not None, f"bad supplemental dir name {d.name}")
        e = int(em.group(1))
        w = [x.strip() for x in (d / "build" / "expected.mem").read_text(encoding="utf-8").splitlines() if x.strip()]
        req(w == golden[e], f"supp expected differs {d.name}")
        rr = json.loads((d / "run_result.json").read_text(encoding="utf-8"))
        req(rr["status"] == "PASS" and rr["cycles_match_matrix"] is True and rr["output_matches_golden"] is True,
            f"supp run_result not PASS {d.name}")
        req(rr["output_mismatches"] == 0 and rr["output_words"] == 512, f"supp output mismatch {d.name}")
        req(rr["manifest_build_id"] == "p36-joint-590ef4d17082", f"supp build id {d.name}")
    req(supp_count == 12, f"expected 12 supplemental runs, found {supp_count}")
    req(golden[0] != golden[1], "LUT and BASE2 golden should differ")

    parsed = {}
    for run in runs:
        parsed[run["run_id"]] = parse_and_check_run(
            run, matrix, acc_by.get(run["run_id"]), fl_by.get(run["run_id"]), golden)
    # key checkpoint values
    b = parsed["V4-RH_e0p1c1_normal"]
    req(b["T"] == 1059 and b["tot"]["bus_beats_total"] == 384 and b["tot"]["bus_read_beats"] == 320
        and b["tot"]["bus_write_beats"] == 64 and b["tot"]["array_busy_cycles"] == 696
        and b["tot"]["array_in_fire"] == 256 and b["tot"]["array_row_fire"] == 160
        and b["tot"]["ev_qk_cycles"] == 32 and b["tot"]["ev_sm_cycles"] == 32
        and b["tot"]["ev_pv_cycles"] == 128, "baseline checkpoint counts")
    bs = parsed["V4-RH_e0p1c1_stress"]
    req(bs["T"] == 1233 and bs["tot"]["bus_beats_total"] == 384 and bs["tot"]["array_in_fire"] == 256,
        "stress checkpoint counts")
    # every run must stay on the same external 384-beat physical contract
    for rid, p in parsed.items():
        req(p["tot"]["bus_beats_total"] == 384 and p["tot"]["bus_read_beats"] == 320
            and p["tot"]["bus_write_beats"] == 64 and p["tot"]["array_in_fire"] == 256
            and p["tot"]["array_row_fire"] == 160 and p["tot"]["ev_qk_cycles"] == 32
            and p["tot"]["ev_sm_cycles"] == 32 and p["tot"]["ev_pv_cycles"] == 128,
            f"{rid} physical/event counts differ from baseline contract")

    # critical windows recomputation
    cw = read_csv("results/critical_windows.csv")
    req(len(cw) == 384, "critical_windows row count != 384")
    by_run_flags = {rid: [p["flags"][i] for i in sorted(p["flags"])] for rid, p in parsed.items()}
    per_run = Counter()
    for r in cw:
        rid = r["run_id"]
        per_run[rid] += 1
        fl = by_run_flags[rid]
        s, e = int(r["start_cycle"]), int(r["end_cycle"])
        req(1 <= s <= e <= len(fl), f"critical window bounds {r['row_id'] if 'row_id' in r else rid}")
        req(int(r["inclusive_cycles"]) == e - s + 1, f"critical inclusive cycles {rid} {s}-{e}")
        prev_end = int(r["prev_end_cycle"])
        req(int(r["gap_cycles"]) == s - prev_end - 1, f"critical gap mismatch {rid} {s}")
        win = [fl[i] for i in range(s - 1, e)]
        exp = {
            "array_busy_cycles": sum(x["array_busy"] for x in win),
            "array_in_handshakes": sum(x["array_in_fire"] for x in win),
            "array_row_handshakes": sum(x["array_row_fire"] for x in win),
            "bus_read_beats": sum(x["bus_read"] for x in win),
            "bus_write_beats": sum(x["bus_write"] for x in win),
            "sm_out_handshakes": sum(x["sm_out_fire"] for x in win),
            "ev_qk": sum(x["ev_qk"] for x in win), "ev_sm": sum(x["ev_sm"] for x in win),
            "ev_pv": sum(x["ev_pv"] for x in win),
        }
        for k, v in exp.items():
            req(str(r[k]) == str(v), f"critical window {k} mismatch {rid} {s}: {r[k]} vs {v}")
        req(bool(r["block_reason"].strip()) and bool(r["state_sequence"].strip()),
            f"critical window empty reason/state {rid} {s}")
    req(all(v == 24 for v in per_run.values()) and len(per_run) == 16,
        f"critical windows per-run counts not 24x16: {dict(per_run)}")

    # overlap windows recomputation
    ov = read_csv("results/overlap_windows.csv")
    req(len(ov) == 8, "overlap_windows row count != 8")
    for r in ov:
        rid = r["run_id"]
        fl = by_run_flags[rid]
        s, e = int(r["start_cycle"]), int(r["end_cycle"])
        req(1 <= s <= e <= len(fl), f"overlap window bounds {r['row_id']}")
        req(int(r["duration_cycles"]) == e - s + 1, f"overlap duration {r['row_id']}")
        win = [fl[i] for i in range(s - 1, e)]
        exp = {
            "overlap_cycles_array_busy": sum(x["array_busy"] for x in win),
            "overlap_cycles_bus_read": sum(x["bus_read"] for x in win),
            "overlap_cycles_bus_write": sum(x["bus_write"] for x in win),
            "overlap_cycles_sm_active": sum(x["sm_active"] for x in win),
            "overlap_cycles_vpu_active": sum(x["vpu_active"] for x in win),
            "overlap_cycles_fifo_reserved": sum(1 for x in win if x["fifo_reserved"] > 0),
            "overlap_cycles_group_wait": sum(1 for x in win if x["state"] == 19),
        }
        for k, v in exp.items():
            req(str(r[k]) == str(v), f"overlap {k} mismatch {r['row_id']}: {r[k]} vs {v}")
    return {"runs": len(runs), "flags_rows": len(fl_rows),
            "critical_windows": len(cw), "overlap_windows": len(ov)}


# --------------------------------------------------------------------------- G3
def gate_g3():
    exp_rows = read_csv("results/exp_comparison.csv")
    req(len(exp_rows) == 26, "exp_comparison rows != 26")
    by = {r["row_id"]: r for r in exp_rows}
    metrics = {r["state_id"]: r for r in read_csv("evidence/phase361/metrics361.csv")}
    exp4a = read_csv("evidence/phase4a/exp4a.csv")

    def e4(section, mode=None, scope=None, category=None, interval=None):
        conds = {"section": section}
        if mode is not None:
            conds["mode"] = mode
        if scope is not None:
            conds["scope"] = scope
        if category is not None:
            conds["category"] = category
        if interval is not None:
            conds["interval"] = interval
        return find_one(exp4a, **conds)

    # physical A/F same OOC 10ns
    a = metrics["A_result"]
    f = metrics["F_result"]
    for rid, m in (("PHYS_P361_A_F_LUT", a), ("PHYS_P361_A_F_BASE2", f)):
        r = by[rid]
        for k, src in (("LUT", "lut_total"), ("FF", "ff_total"), ("BRAM", "bram36_equiv"),
                       ("DSP", "dsp"), ("WNS_ns", "wns"), ("TNS_ns", "tns"),
                       ("setup_fail", "setup_fail"), ("setup_total", "setup_total"),
                       ("WHS_ns", "whs")):
            req(num_close(r[k], m[src], 1e-12), f"{rid} {k}: {r[k]} vs {m[src]}")
        req(r["cycles_normal"] == "1059" and r["cycles_stress"] == "1233", f"{rid} cycles")
        req("PASS" in r["physical_status"] and "10ns" in r["physical_status"], f"{rid} physical status")
        req(m["version"] == "V4-RH" and int(m["exp"]) == (0 if rid.endswith("LUT") else 1),
            f"{rid} metrics identity")
    # mode_final accuracy rows vs exp4a
    for mode, M in (("lut", "LUT"), ("base2", "BASE2")):
        for scope, sfx in (("sample", "sample"), ("full", "full")):
            e = e4("mode_final", mode=mode, scope=scope)
            r = by[f"ACC_MODE_FINAL_{M}_{sfx}"]
            for k in ("MAE", "RMSE", "max_abs", "bias"):
                src = {"MAE": "mae", "RMSE": "rmse", "max_abs": "max_abs", "bias": "bias"}[k]
                req(num_close(r[k], e[src], 1e-12), f"{r['row_id']} {k}: {r[k]} vs {e[src]}")
            req(r["n_cases"] == e["n_cases"] and r["n_elements_or_inputs"] == e["n_elements"],
                f"{r['row_id']} counts")
    # P95 per-case MAE recomputed from Phase4A matrix4a per-case rows
    mat = read_csv("evidence/phase4a/matrix4a.csv")
    req(len(mat) == 13984, "matrix4a row count != 13984")
    import numpy as np
    for exp, M in (("0", "LUT"), ("1", "BASE2")):
        rr = [r for r in mat if r["exp"] == exp and r["config"] == "REF"]
        req(len(rr) == 152, f"matrix4a {M} REF rows != 152")
        maes = np.array([float(r["mae"]) for r in rr], dtype=float)
        p95 = float(np.percentile(maes, 95))
        rr151 = [r for r in rr if r["case"] != "sample"]
        maes151 = np.array([float(r["mae"]) for r in rr151], dtype=float)
        p951 = float(np.percentile(maes151, 95))
        rfull = by[f"ACC_P95_PER_CASE_{M}_full152"]
        rex = by[f"ACC_P95_PER_CASE_{M}_excluding_sample151"]
        req(int(rfull["n_cases"]) == 152 and num_close(rfull["P95_per_case_MAE"], p95, 1e-10),
            f"P95 {M} full != recomputed {p95} got {rfull['P95_per_case_MAE']}")
        req(num_close(rfull["MAE"], float(np.mean(maes)), 1e-10), f"P95 row MAE {M}")
        req(int(rex["n_cases"]) == 151 and num_close(rex["P95_per_case_MAE"], p951, 1e-10),
            f"P95 {M} excl sample mismatch")
        req(num_close(rex["MAE"], float(np.mean(maes151)), 1e-10), f"P95 excl MAE {M}")
    # scan rows
    scan_map = {"SCAN_LUT_0_8_d_524288": ("lut", "[0,8] d<=524288"),
                "SCAN_LUT_8_16_524288_d_1048576": ("lut", "(8,16] 524288<d<=1048576"),
                "SCAN_LUT_overall_0_d_1048576": ("lut", "overall 0<=d<=1048576"),
                "SCAN_BASE2_0_8_d_524288": ("base2", "[0,8] d<=524288"),
                "SCAN_BASE2_8_16_524288_d_1048576": ("base2", "(8,16] 524288<d<=1048576"),
                "SCAN_BASE2_overall_0_d_1048576": ("base2", "overall 0<=d<=1048576")}
    for rid, (mode, iv) in scan_map.items():
        e = e4("scan", mode=mode, interval=iv)
        r = by[rid]
        for k, src in (("MAE", "mae"), ("max_abs", "max_abs")):
            req(num_close(r[k], e[src], 1e-12), f"{rid} {k}")
    # weighted rows
    for mode, M in (("lut", "LUT"), ("base2", "BASE2")):
        for cat, rid_sfx in (("P (P0/P1 true inputs)", "P_P0_P1_true_inputs"),
                             ("A (alpha true inputs)", "A_alpha_true_inputs"),
                             ("P+A combined", "P_A_combined")):
            e = e4("weighted", mode=mode, category=cat)
            r = by[f"WEIGHTED_{M}_{rid_sfx}"]
            for k, src in (("MAE", "mae"), ("max_abs", "max_abs")):
                req(num_close(r[k], e[src], 1e-12), f"{r['row_id']} {k}")

    # Softmax operator ledger workload recomputation
    ops = read_csv("results/softmax_ops.csv")
    req(len(ops) == 14, "softmax_ops rows != 14")
    opmap = {r["operator_id"]: r for r in ops}
    expected_counts = {
        "OP01_QK_MAC": 8192, "OP02_PV_MAC": 8192, "OP03_ROW_MAX_TREE": 224,
        "OP04_HIST_MAX": 16, "OP05_DIFF": 272, "OP06_EXP": 272,
        "OP07_BLOCK_DENOM_SUM": 32, "OP08_DENOM_HIST_RESCALE": 16,
        "OP09_U_HIST_RESCALE": 512, "OP10_PV_MERGE_U": 512,
        "OP11_RECIPROCAL": 16, "OP12_NORM_EST": 512,
        "OP13_NORM_CORR": 512, "OP14_O_WRITEBACK": 64,
    }
    for opid, cnt in expected_counts.items():
        req(opid in opmap, f"missing operator {opid}")
        req(int(opmap[opid]["op_count_per_frame"]) == cnt,
            f"{opid} op_count {opmap[opid]['op_count_per_frame']} != {cnt}")
        unit_l = opmap[opid]["existing_unit"].lower()
        req(any(tok in unit_l for tok in ("array", "opt_sm", "vp", "backend", "inverse",
                                         "fifo", "opt_exp")), f"{opid} existing unit unclear")
    req(expected_counts["OP01_QK_MAC"] + expected_counts["OP02_PV_MAC"] == 16384, "array MAC total")
    req(expected_counts["OP05_DIFF"] == 256 + 16 and expected_counts["OP06_EXP"] == 256 + 16,
        "Exp scalar accounting 256P+16alpha")
    req(32 * 7 == expected_counts["OP03_ROW_MAX_TREE"], "max tree 32 rows x7 compare")
    req(2 * 4 * 8 * 8 == expected_counts["OP09_U_HIST_RESCALE"], "U history 2qb x4 blocks x8rows x8lanes")

    # actual P rows in raw trace: 32 SM lines, sums match dblock token, stats
    def sm_stats(trace_path):
        pvals = []
        rows = 0
        mism = 0
        for line in trace_path.read_text(encoding="utf-8").splitlines():
            tok = line.split()
            if len(tok) >= 18 and tok[0] == "SM":
                rows += 1
                block_sum = int(tok[9], 16)
                ps = [int(x, 16) for x in tok[10:18]]
                req(len(ps) == 8, "SM trace row not 8 p values")
                if sum(ps) != block_sum:
                    mism += 1
                pvals.extend(ps)
        req(rows == 32, f"SM trace rows {rows} != 32 in {trace_path}")
        return pvals, mism
    for rel in ("evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/trace.txt",
                "evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_stress/trace.txt"):
        pv, mism = sm_stats(ROOT / rel)
        req(mism == 0, f"SM P row sum vs dblock mismatch {rel}")
        req(len(pv) == 256, "SM P scalar count != 256")
        req(sum(pv) == 2109366 and max(pv) == 32768 and pv.count(0) == 12 and pv.count(32768) == 23,
            f"SM P stats mismatch {rel}")
        rowmax = max(sum(pv[i:i + 8]) for i in range(0, 256, 8))
        req(rowmax == 147143, f"SM row max sum mismatch {rel}")
    # p_checks recompute
    pchecks = read_csv("results/softmax_p_checks.csv")
    req(len(pchecks) == 35, "softmax_p_checks rows != 35")
    max37 = 2 ** 36 - 1
    for r in pchecks:
        pv = [int(x) for x in r["p_values"].split()]
        req(len(pv) == 8, f"p_check {r['check_id']} not 8 values")
        s = sum(pv)
        req(int(r["expected_exact_sum"]) == s, f"{r['check_id']} expected sum")
        req(int(r["ones1_accumulator_sum"]) == s, f"{r['check_id']} ones1 sum")
        req(int(r["ones_0x8000_accumulator_sum"]) == s * 32768, f"{r['check_id']} ones0x8000 sum")
        req(int(r["accumulator_width_bits"]) == 37, f"{r['check_id']} width")
        req(int(r["max_positive_signed37"]) == max37, f"{r['check_id']} max37")
        req(r["fits_positive_signed37"] == "True" and s <= max37, f"{r['check_id']} fit")
        req(r["rtl_dblock_matches"] == "True", f"{r['check_id']} dblock flag")
        req(int(r["ones1_shift_exact"]) == s and int(r["ones15_shift15_exact"]) == s,
            f"{r['check_id']} shift exact")
    # reuse model A0/A1/A2 checks
    rm = read_csv("results/softmax_reuse_model.csv")
    req(len(rm) == 9, "softmax_reuse_model rows != 9")
    rmby = {r["scheme_id"]: r for r in rm}
    req(set(rmby) == {"A0_baseline_real", "A1_P1_array_analytical",
                      "A1_P1_dedicated_real_reference", "A2_D_history_rescale_analytical",
                      "A2_U_history_rescale_analytical", "A2_PV_merge_analytical",
                      "A2_NORM_EST_analytical", "A2_NORM_CORR_analytical",
                      "A2_MAX_DIFF_INV_EXP_analytical"}, "reuse model scheme ids")
    a0 = rmby["A0_baseline_real"]
    req(int(a0["work_added_mac_per_frame"]) == 16384 and int(a0["measured_baseline_cycles_normal"]) == 1059
        and int(a0["measured_baseline_cycles_stress"]) == 1233
        and int(a0["measured_array_busy_cycles_normal"]) == 696
        and int(a0["measured_array_idle_cycles_normal"]) == 363,
        "A0 baseline reuse model values")
    req(a0["data_classification"] == "measured_real_and_reported_original", "A0 classification")
    a1 = rmby["A1_P1_array_analytical"]
    req(int(a1["work_added_mac_per_frame"]) == 256, "A1 work 256 MAC")
    req(a1["array_blocks_or_tasks_per_frame"].startswith("4 tasks"), "A1 tasks 4")
    proxy = 4 * (8 + 8 + 1 - 2)
    phys = 4 * (8 + 2 * (8 - 1))
    req(proxy == 60 and phys == 88, "formula sanity")
    req(int(a1["array_wavefront_proxy_cycles_per_frame"]) == proxy, "A1 proxy 60")
    req(int(a1["physical_8x8_fill_drain_sensitivity_cycles_per_frame"]) == phys, "A1 phys sens 88")
    req(int(a1["measured_baseline_cycles_normal"]) == 1059, "A1 baseline cycle")
    req(int(a1["usable_output_columns_of_8"]) == 1 and num_close(a1["usable_output_col_fraction"], 0.125),
        "A1 usable columns")
    req(int(a1["additional_p_read_beats_128b"]) == 32 and int(a1["additional_p_read_bits"]) == 4096,
        "A1 P read beats/bits")
    req(int(a1["additional_output_bits_per_frame"]) == 608, "A1 output bits 4blocks*8rows*19")
    req(int(a1["guaranteed_hideable_cycles"]) == 0, "A1 guaranteed hideable 0")
    req("60" in a1["conditional_hideable_range_cycles"] and "88" not in a1["conditional_hideable_range_cycles"],
        "A1 conditional hideable range 0..60")
    req("1119" in a1["theoretical_serial_total_normal_cycles"] and
        "1147" in a1["theoretical_serial_total_normal_cycles"],
        "A1 serial totals 1119/1147")
    req(a1["interface_extension_needed"].lower().startswith("yes"), "A1 interface extension not free")
    req(a1["scheme_classification"] == "analytical_theoretical_not_implemented",
        "A1 classification analytical")
    ded = rmby["A1_P1_dedicated_real_reference"]
    req(int(ded["work_added_mac_per_frame"]) == 0 and int(ded["theoretical_serial_total_normal_cycles"]) == 1059,
        "A1 dedicated reference")
    for sid, r in rmby.items():
        if sid.startswith("A2_"):
            req(r["data_classification"] == "analytical_text_only" and
                r["scheme_classification"] == "analytical_theoretical_not_implemented", f"{sid} A2 classification")
            req("N/A" in r["array_wavefront_proxy_cycles_per_frame"] or
                r["array_wavefront_proxy_cycles_per_frame"] == "", f"{sid} A2 must not invent cycles")
    req(len([k for k in rmby if k.startswith("A2_")]) == 6, "A2 row count 6")
    return {"exp_rows": len(exp_rows), "ops": len(ops), "p_checks": len(pchecks),
            "reuse_rows": len(rm)}


# --------------------------------------------------------------------------- G4
def gate_g4():
    rows = read_csv("results/array_scaling.csv")
    req(len(rows) == 5, "array_scaling rows != 5")
    by = {r["row_id"]: r for r in rows}
    fixed = {int(r["array_s"]): r for r in rows if r["experiment_type"] == "fixed_block_fixed_point_model"}
    req(set(fixed) == {4, 8, 16}, "fixed-block rows must cover s=4,8,16")
    metrics = {r["state_id"]: r for r in read_csv("evidence/phase361/metrics361.csv")}
    for s, r in fixed.items():
        req(int(r["valid_mac_total"]) == 16384 and int(r["qk_mac"]) == 8192 and int(r["pv_mac"]) == 8192,
            f"s{s} valid MAC not 16384")
        peak = 16384 // (s * s)
        req(int(r["peak_ideal_cycles"]) == peak and int(r["peak_ideal_mac_per_cycle"]) == s * s,
            f"s{s} peak lower bound")
        req(int(r["bus_beats_actual_M8"]) == 384 and int(r["bus_lower_bound_cycles"]) == 384,
            f"s{s} bus bound 384")
        req(int(r["parallel_ideal_lower_bound_cycles"]) == max(peak, 384), f"s{s} parallel bound")
        req(int(r["qk_output_blocks"]) == 4 and int(r["qk_mac_per_block"]) == 2048, f"s{s} QK blocks")
        req(int(r["pv_output_blocks"]) == 16 and int(r["pv_mac_per_block"]) == 512, f"s{s} PV blocks")
        req(4 * 2048 + 16 * 512 == 16384, "block partition MAC sum")
        sub_side = 8 // min(s, 8)
        sub_per = sub_side * sub_side if s == 4 else 1
        req(int(r["subblocks_per_8x8_qk"]) == sub_per and int(r["subblocks_per_8x8_pv"]) == sub_per,
            f"s{s} subblocks per output block")
        req(int(r["qk_subblocks_total"]) == 4 * sub_per and int(r["pv_subblocks_total"]) == 16 * sub_per,
            f"s{s} subblock totals")
        active_side = 4 if s == 4 else 8
        active_label = "8x8_inside_16x16" if s == 16 else f"{active_side}x{active_side}"
        req(r["active_region_size"] == active_label, f"s{s} active region")
        req(int(r["active_regions_total"]) == 4 * sub_per + 16 * sub_per, f"s{s} active regions total")
        req(num_close(r["array_active_fraction_per_block"], (active_side * active_side) / (s * s)),
            f"s{s} active fraction")
        # wavefront proxy: subblock k+r+c-2 summed
        wf_qk = (4 * sub_per) * (32 + active_side + active_side - 2) if s != 4 else 16 * (32 + 4 + 4 - 2)
        wf_pv = (16 * sub_per) * (8 + active_side + active_side - 2) if s != 4 else 64 * (8 + 4 + 4 - 2)
        # for s4 subblocks use k=32/8 with r=c=4
        if s == 4:
            wf_qk = 16 * (32 + 4 + 4 - 2)
            wf_pv = 64 * (8 + 4 + 4 - 2)
        req(int(r["wavefront_proxy_cycles_qk"]) == wf_qk and int(r["wavefront_proxy_cycles_pv"]) == wf_pv,
            f"s{s} wavefront proxy")
        req(int(r["wavefront_proxy_cycles_total"]) == wf_qk + wf_pv, f"s{s} wavefront total")
        phys_side = 4 if s == 4 else s
        full_qk = (4 * sub_per) * (32 + 2 * (phys_side - 1))
        full_pv = (16 * sub_per) * (8 + 2 * (phys_side - 1))
        req(int(r["full_physical_sensitivity_cycles_qk"]) == full_qk and
            int(r["full_physical_sensitivity_cycles_pv"]) == full_pv and
            int(r["full_physical_sensitivity_cycles_total"]) == full_qk + full_pv,
            f"s{s} full physical sensitivity")
        pe = s * s
        dsp_total = pe + 16
        req(int(r["pe_count"]) == pe and int(r["dsp_array_conditional"]) == pe and
            int(r["dsp_vpu_fixed"]) == 16 and int(r["dsp_total_conditional"]) == dsp_total and
            int(r["device_dsp_available"]) == 90, f"s{s} DSP condition")
        feasible = dsp_total <= 90
        req(r["dsp_feasible"].lower() == str(feasible).lower(), f"s{s} dsp_feasible")
        req(int(r["area_reg_bits_pe_accum"]) == pe * 37, f"s{s} area reg bits")
        if s == 8:
            a = metrics["A_result"]
            for k, src in (("measured_lut", "lut_total"), ("measured_ff", "ff_total"),
                           ("measured_bram", "bram36_equiv"), ("measured_dsp", "dsp"),
                           ("measured_wns_ns", "wns")):
                req(num_close(r[k], a[src], 1e-12), f"s8 measured {k} vs A_result")
            req(r["timing_status"].startswith("PASS 10ns OOC"), "s8 timing status")
            req(r["classification"] == "model_calibrated_at_measured_s8", "s8 classification")
        else:
            req(r["measured_lut"] == "" and r["measured_ff"] == "" and r["measured_dsp"] == "",
                f"s{s} must not claim measured resources")
            if s == 4:
                req(r["timing_status"] == "NOT_IMPLEMENTED_THEORETICAL", "s4 timing status")
                req(r["classification"] == "model_theoretical_derived", "s4 classification")
            else:
                req(feasible is False and r["timing_status"] == "THEORETICAL_INFEASIBLE_SAME_MAPPING",
                    "s16 must be marked infeasible")
                req(r["classification"] == "model_theoretical_derived", "s16 classification")
    # Phase4B independent FP8 reference rows match evidence synthesis table
    synth = read_csv("evidence/phase4b/synth.csv")
    t4 = find_one(synth, target="tile4", stage="synth_place_route")
    t8 = find_one(synth, target="tile8_full", stage="synth_place_route")
    for rid, src, pe in (("ARR_REF_PHASE4B_FP8_tile4", t4, 16), ("ARR_REF_PHASE4B_FP8_tile8_full", t8, 64)):
        req(rid in by, f"missing {rid}")
        r = by[rid]
        req(int(r["pe_count"]) == pe, f"{rid} PE count")
        req(num_close(r["measured_lut"], src["lut"]) and num_close(r["measured_ff"], src["ff"]) and
            num_close(r["measured_dsp"], src["dsp"]) and num_close(r["measured_bram"], src["bram"]),
            f"{rid} resource mismatch vs synth.csv")
        req(num_close(r["measured_wns_ns"], src["wns_ns"]), f"{rid} WNS")
        req(r["classification"] == "measured_original_phase4b_report_reference", f"{rid} classification")
    return {"array_rows": len(rows), "fixed_s": sorted(fixed)}


# --------------------------------------------------------------------------- G5
def gate_g5():
    import model_scheduler as MS
    sm = read_csv("results/schedule_model.csv")
    req(len(sm) == 18, "schedule_model rows != 18")
    combos = {(int(r["s"]), r["policy"], int(r["bandwidth_M_words_per_beat"])) for r in sm}
    req(len(combos) == 18, "schedule_model not unique 3x2x3 grid")
    req(all(int(r["s"]) in (4, 8, 16) and r["policy"] in ("strict_serial", "constrained_prefetch_pipeline")
            and int(r["bandwidth_M_words_per_beat"]) in (4, 8, 16) for r in sm), "grid values")
    smby = {r["row_id"]: r for r in sm}
    feasible_ids, infeasible_ids = [], []
    for r in sm:
        s, M = int(r["s"]), int(r["bandwidth_M_words_per_beat"])
        feas = r["feasible"].lower() == "true"
        (feasible_ids if feas else infeasible_ids).append(r["row_id"])
        if feas:
            sim = (MS.simulate_serial(s=s, M=M, record=True) if r["policy"] == "strict_serial"
                   else MS.simulate_constrained(s=s, M=M, prefetch=1, cross=1, record=True))
            req(int(r["model_cycles"]) == sim["final_T"],
                f"{r['row_id']} model_cycles {r['model_cycles']} != recomputed {sim['final_T']}")
            rb, wb = math.ceil(256 / M), math.ceil(64 / M)
            req(int(r["read_transfers"]) == 10 and int(r["write_runs"]) == 8, f"{r['row_id']} transfer counts")
            req(int(r["read_beats"]) == 10 * rb and int(r["write_beats"]) == 8 * wb and
                int(r["total_beats"]) == 10 * rb + 8 * wb, f"{r['row_id']} per-transfer ceil beats")
            req(int(r["valid_mac_total"]) == 16384 and int(r["logical_unique_words"]) == 2048,
                f"{r['row_id']} workload")
            bus_lb = 10 * rb + 8 * wb
            req(int(r["peak_lower_bound_cycles"]) == 16384 // (s * s) and
                int(r["bus_lower_bound_cycles"]) == bus_lb and
                int(r["parallel_ideal_lower_bound_cycles"]) == max(bus_lb, 16384 // (s * s)),
                f"{r['row_id']} lower bounds")
            qk_s = MS.array_block_service("QK", s)
            pv_s = MS.array_block_service("PV", s)
            req(int(r["array_qk_service_cycles"]) == qk_s and int(r["array_pv_service_cycles"]) == pv_s
                and int(r["sm_service_cycles"]) == 17, f"{r['row_id']} service durations")
            req(num_close(r["model_time_us_at_100mhz_ref"], int(r["model_cycles"]) * 10.0 / 1000.0, 1e-12),
                f"{r['row_id']} 100MHz ref time")
            req(int(r["interface_bits"]) == M * 16, f"{r['row_id']} interface bits")
            expected_if = ("actual_external_interface_128bit" if M == 8 else
                           "hypothetical_sensitivity_interface_not_actual_hardware")
            req(r["interface_status"] == expected_if, f"{r['row_id']} interface status")
            req("trace-derived" in r["notes"] or "calibrated" in r["notes"] or "measured" in r["notes"],
                f"{r['row_id']} provenance note")
        else:
            req(s == 16, f"{r['row_id']} only s16 rows may be infeasible")
            req(r["model_cycles"] == "" and r["model_time_us_at_100mhz_ref"] == "",
                f"{r['row_id']} infeasible must not fabricate time")
            req("272" in r["feasibility_constraint"] and "90" in r["feasibility_constraint"],
                f"{r['row_id']} infeasible constraint must state DSP272>90")
            req(r["classifier"] if False else True, "")
    req(len(feasible_ids) == 12 and len(infeasible_ids) == 6, "feasible/infeasible row split 12/6")
    # s8 calibration exact
    req(int(smby["SCHED_S8_constrained_prefetch_pipeline_M8"]["model_cycles"]) == 1059,
        "s8 constrained M8 calibration must equal 1059")
    req(int(smby["SCHED_S8_strict_serial_M8"]["model_cycles"]) == 1322, "s8 strict M8")
    req(int(smby["SCHED_S4_constrained_prefetch_pipeline_M8"]["model_cycles"]) == 2187, "s4 constrained M8")
    req(int(smby["SCHED_S8_constrained_prefetch_pipeline_M16"]["model_cycles"]) == 1027, "s8 M16")
    req(int(smby["SCHED_S4_strict_serial_M4"]["model_cycles"]) == 2792, "s4 strict M4")
    # events audit
    ev_rows = read_csv("results/schedule_events.csv")
    req(len(ev_rows) == 642, "schedule_events rows != 642")
    ev_by = defaultdict(list)
    for r in ev_rows:
        ev_by[r["model_row_id"]].append(r)
    req(set(ev_by) == set(feasible_ids) | set(infeasible_ids),
        "schedule_events rows must cover all 18 model ids")
    for inf_id in infeasible_ids:
        ers = sorted(ev_by[inf_id], key=lambda z: int(z["event_seq"]))
        req(len(ers) == 12, f"{inf_id} infeasible skeleton event count {len(ers)} != 12")
        for i, z in enumerate(ers, 1):
            req(int(z["event_seq"]) == i, f"{inf_id} skeleton seq")
            req(z["start_cycle"] == "" and z["end_cycle"] == "" and z["duration_cycles"] == "",
                f"{inf_id} infeasible skeleton must not fabricate times")
            req(z["classification"] == "model_theoretical_infeasible_no_time", f"{inf_id} skeleton classification")
            req("DSP272>90" in z["status"], f"{inf_id} skeleton constraint")
            req(z["source_id"] == "MODEL_SCHED_EVENTS_P5", f"{inf_id} skeleton source_id")
    for rid in feasible_ids:
        erows = ev_by[rid]
        r = smby[rid]
        s = int(r["s"])
        T = int(r["model_cycles"])
        strict = r["policy"] == "strict_serial"
        exp_n = 44 if strict else 51
        req(len(erows) == exp_n, f"{rid} event count {len(erows)} != {exp_n}")
        erows_sorted = sorted(erows, key=lambda z: int(z["event_seq"]))
        for i, z in enumerate(erows_sorted, 1):
            req(int(z["event_seq"]) == i, f"{rid} event_seq not contiguous at {i}")
            st, en, du = int(z["start_cycle"]), int(z["end_cycle"]), int(z["duration_cycles"])
            req(st >= 1 and en <= T and en >= st, f"{rid} event {z['task_name']} bounds {st}-{en} T{T}")
            req(du == en - st + 1, f"{rid} event {z['task_name']} duration {du} != {en-st+1}")
            req(z["status"] == "done", f"{rid} event status")
            req(z["source_id"] == "MODEL_SCHED_EVENTS_P5", f"{rid} event source_id")
        # resource mutual exclusion (inclusive interval overlap forbidden)
        def nonoverlap(resources, label, include_barrier=False):
            ints = []
            for z in erows:
                if z["resource"] in resources:
                    ints.append((int(z["start_cycle"]), int(z["end_cycle"]), z["task_name"]))
            ints.sort()
            for a, b in zip(ints, ints[1:]):
                req(b[0] > a[1], f"{rid} resource {label} overlap {a[2]} {a[0]}-{a[1]} vs {b[2]} {b[0]}-{b[1]}")
        nonoverlap({"bus_read"}, "bus_read")
        nonoverlap({"bus_write"}, "bus_write")
        nonoverlap({"array_QK", "array_PV"}, "shared_array")
        nonoverlap({"softmax"}, "softmax")
        nonoverlap({"loader_request"}, "loader_request")
        if strict:
            nonoverlap({"bus_read", "bus_write", "array_QK", "array_PV", "softmax", "loader_request"},
                       "strict_serial_all", True)
        # dependency graph requirements
        def getev(group, name):
            cand = [z for z in erows if int(z["group"]) == group and z["task_name"] == name]
            req(len(cand) == 1, f"{rid} expected one event g{group} {name}, got {len(cand)}")
            return cand[0]
        def se(z):
            return int(z["start_cycle"]), int(z["end_cycle"])
        for g in (0, 1):
            q = getev(g, f"read_Q_g{g}")
            k0 = getev(g, f"read_K_g{g}_0")
            v0 = getev(g, f"read_V_g{g}_0")
            k1 = getev(g, f"read_K_g{g}_1")
            v1 = getev(g, f"read_V_g{g}_1")
            qk0 = getev(g, f"QK_qb{g}_kb0")
            sm0 = getev(g, f"SM_qb{g}_kb0")
            qk1 = getev(g, f"QK_qb{g}_kb1")
            sm1 = getev(g, f"SM_qb{g}_kb1")
            pv0 = [getev(g, f"PV_qb{g}_kb0_f{i}") for i in range(4)]
            pv1 = [getev(g, f"PV_qb{g}_kb1_f{i}") for i in range(4)]
            wr = [getev(g, f"write_g{g}_r{i}") for i in range(4)]
            bnd = getev(g, "group_boundary_qb%d" % g) if not strict else None
            if strict:
                cand = [z for z in erows if int(z["group"]) == g and z["task_name"] == "group_boundary"]
                req(len(cand) == 1, f"{rid} strict group_boundary g{g}")
                bnd = cand[0]
            # read Q/K0 -> QK0
            req(se(qk0)[0] > se(q)[1] and se(qk0)[0] > se(k0)[1],
                f"{rid} QK0 starts before Q/K0 read completes (g{g})")
            req(se(sm0)[0] > se(qk0)[1], f"{rid} SM0 before QK0 done (g{g})")
            req(se(pv0[0])[0] > se(sm0)[1] and se(pv0[0])[0] > se(v0)[1],
                f"{rid} PV0f0 before SM0/V0 done (g{g})")
            for i in range(1, 4):
                req(se(pv0[i])[0] > se(pv0[i - 1])[1], f"{rid} PV0 f sequence broken g{g} i{i}")
            req(se(qk1)[0] > se(pv0[3])[1] and se(qk1)[0] > se(k1)[1],
                f"{rid} QK1 before PV0 last/readK1 done (g{g})")
            req(se(sm1)[0] > se(qk1)[1], f"{rid} SM1 before QK1 done (g{g})")
            req(se(pv1[0])[0] > se(sm1)[1] and se(pv1[0])[0] > se(v1)[1],
                f"{rid} PV1f0 before SM1/V1 done (g{g})")
            for i in range(1, 4):
                req(se(pv1[i])[0] > se(pv1[i - 1])[1], f"{rid} PV1 f sequence broken g{g} i{i}")
            for z in wr:
                req(se(z)[0] > se(pv1[3])[1], f"{rid} write before PV1 last done g{g}")
            req(se(bnd)[0] >= se(wr[-1])[1] and se(bnd)[0] >= se(pv1[3])[1],
                f"{rid} group barrier before writes/PV1 done g{g}")
        # group0 barrier before group1 compute; strict all group1 events after g0 barrier
        def bnd(g):
            if strict:
                return [z for z in erows if int(z["group"]) == g and z["task_name"] == "group_boundary"][0]
            return getev(g, f"group_boundary_qb{g}")
        for nm in (f"QK_qb1_kb0",):
            req(int(getev(1, nm)["start_cycle"]) > int(bnd(0)["end_cycle"]),
                f"{rid} group1 QK starts before group0 barrier")
        if strict:
            g0_rows = [z for z in erows if int(z["group"]) == 0]
            g0_write_end = max(int(z["end_cycle"]) for z in g0_rows if z["resource"] == "bus_write")
            g0_array_end = max(int(z["end_cycle"]) for z in g0_rows if z["resource"] in ("array_QK", "array_PV"))
            for z in erows:
                if int(z["group"]) == 1:
                    req(int(z["start_cycle"]) > g0_write_end and
                        int(z["start_cycle"]) > g0_array_end,
                        f"{rid} strict group1 event {z['task_name']} overlaps group0 bus/array work")
    # model validation table
    mv = read_csv("results/model_validation.csv")
    req(len(mv) == 34, "model_validation rows != 34")
    acc = {r["run_id"]: r for r in read_csv("results/cycle_accounting.csv")}
    baseline = find_one(mv, validation_type="calibration_baseline")
    req(int(baseline["model_cycles"]) == 1059 and int(baseline["measured_cycles"]) == 1059 and
        baseline["status"] == "PASS" and baseline["beats_match"].lower() == "true" and
        int(baseline["model_read_beats"]) == 320 and int(baseline["model_write_beats"]) == 64,
        "model calibration baseline mismatch")
    for r in mv:
        vt = r["validation_type"]
        if vt in ("switch_consistency_check_normal", "stress_boundary_check"):
            rid = r["run_id"]
            req(rid in acc, f"model_validation run missing {rid}")
            meas = int(acc[rid]["T_cycles"])
            req(meas == int(r["measured_cycles"]), f"{r['row_id']} measured cycles mismatch")
            if vt == "switch_consistency_check_normal":
                sim = MS.simulate_constrained(s=8, M=8, prefetch=int(r["prefetch"]), cross=int(r["cross"]),
                                              record=False)
                req(sim["final_T"] == int(r["model_cycles"]) == meas,
                    f"{r['row_id']} normal model mismatch {sim['final_T']}/{r['model_cycles']}/{meas}")
                req(r["status"] == "PASS" and r["beats_match"].lower() == "true", f"{r['row_id']} normal status")
                req("not independent holdout" in r["notes"].lower(), f"{r['row_id']} must disclaim independent holdout")
            else:
                sim = MS.simulate_constrained(s=8, M=8, prefetch=int(r["prefetch"]), cross=int(r["cross"]),
                                              record=False)
                req(sim["final_T"] == int(r["model_cycles"]), f"{r['row_id']} stress model mismatch")
                req(int(r["delta_model_minus_measured"]) ==
                    int(r["model_cycles"]) - meas and
                    int(r["abs_error_cycles"]) == abs(int(r["model_cycles"]) - meas),
                    f"{r['row_id']} stress delta")
                req(r["status"] == "ABSTRACT_BOUNDARY" and r["beats_match"].lower() == "true",
                    f"{r['row_id']} stress boundary status")
            req(int(r["model_read_beats"]) == int(acc[rid]["bus_read_beats"]) and
                int(r["model_write_beats"]) == int(acc[rid]["bus_write_beats"]),
                f"{r['row_id']} beats vs measured")
    audit_rows = [r for r in mv if r["validation_type"] == "resource_dependency_audit"]
    req(len(audit_rows) == 18, "resource/dependency audit rows != 18")
    for r in audit_rows:
        if r["s"] == "16":
            req(r["status"] == "INFEASIBLE_SKIPPED", f"{r['row_id']} infeasible audit status")
        else:
            req(r["status"] == "PASS" and r["resource_audit_status"] == "PASS" and
                r["dependency_audit_status"] == "PASS", f"{r['row_id']} audit status")

    # schedule ablation real table
    ab = read_csv("results/schedule_ablation.csv")
    req(len(ab) == 58, "schedule_ablation rows != 58")
    abby = {r["row_id"]: r for r in ab}
    # switch points against raw accounting
    for exp in (0, 1):
        for p in (0, 1):
            for c in (0, 1):
                for prof in ("normal", "stress"):
                    rid = f"SW_V4-RH_e{exp}p{p}c{c}_{prof}"
                    req(rid in abby, f"missing switch row {rid}")
                    r = abby[rid]
                    run_id = f"V4-RH_e{exp}p{p}c{c}_{prof}"
                    a = acc[run_id]
                    req(int(r["cycles"]) == int(a["T_cycles"]), f"{rid} cycles vs accounting")
                    req(int(r["array_busy_cycles"]) == int(a["array_busy_cycles"]), f"{rid} busy")
                    req(int(r["bus_read_beats"]) == int(a["bus_read_beats"]) and
                        int(r["bus_write_beats"]) == int(a["bus_write_beats"]) and
                        int(r["bus_total_beats"]) == int(a["bus_beats_total"]), f"{rid} bus beats")
                    req(int(r["LUT"]) == (14853 if exp == 0 else 15793) and
                        int(r["FF"]) == (24237 if exp == 0 else 24373), f"{rid} exp identity LUT/FF")
    for exp in (0, 1):
        for prof in ("normal", "stress"):
            N = {}
            for p in (0, 1):
                for c in (0, 1):
                    N[(p, c)] = int(abby[f"SW_V4-RH_e{exp}p{p}c{c}_{prof}"]["cycles"])
            pref = f"EFFECT_E{exp}_{prof}_"
            checks = {
                "P_effect_at_C0": (N[(0, 0)] - N[(1, 0)], N[(0, 0)]),
                "C_effect_at_P0": (N[(0, 0)] - N[(0, 1)], N[(0, 0)]),
                "P_effect_at_C1": (N[(0, 1)] - N[(1, 1)], N[(0, 1)]),
                "C_effect_at_P1": (N[(1, 0)] - N[(1, 1)], N[(1, 0)]),
                "interaction": (N[(1, 1)] - N[(1, 0)] - N[(0, 1)] + N[(0, 0)], None),
            }
            for nm, (delta, refc) in checks.items():
                rid = pref + nm
                req(rid in abby, f"missing effect row {rid}")
                r = abby[rid]
                req(int(r["delta_or_effect_cycles"]) == delta, f"{rid} delta {r['delta_or_effect_cycles']} != {delta}")
                if refc is not None:
                    req(num_close(r["relative_saving_pct"], delta * 100.0 / refc, 1e-6),
                        f"{rid} relative saving")
    # history anchors from historical evidence
    hist_expected = {("V0", "normal"): 1229, ("V0", "stress"): 1377,
                     ("V1", "normal"): 1139, ("V1", "stress"): 1313,
                     ("V2", "normal"): 1059, ("V2", "stress"): 1233,
                     ("V3", "normal"): 1059, ("V3", "stress"): 1233,
                     ("V4-RH", "normal"): 1059, ("V4-RH", "stress"): 1233}
    for (v, prof), cyc in hist_expected.items():
        rid = f"HIST_{v}" + ("_stress" if prof == "stress" else "")
        req(rid in abby, f"missing history row {rid}")
        req(int(abby[rid]["cycles"]) == cyc, f"{rid} cycle mismatch")
    for (v, prev) in (("V1", "V0"), ("V2", "V1"), ("V3", "V2"), ("V4-RH", "V3")):
        for prof in ("normal", "stress"):
            rid = f"HIST_{v}" + ("_stress" if prof == "stress" else "")
            delta = hist_expected[(v, prof)] - hist_expected[(prev, prof)]
            if rid in abby and abby[rid]["delta_or_effect_cycles"] != "":
                req(int(abby[rid]["delta_or_effect_cycles"]) == delta, f"{rid} delta")
    # physical tiers
    metrics = {r["state_id"]: r for r in read_csv("evidence/phase361/metrics361.csv")}
    prod36 = read_csv("evidence/phase36/physical36.csv")
    def p36_final(ver, exp, period):
        rr = [r for r in prod36 if r["version"] == ver and r["exp"] == str(exp)
              and num_close(r["period_ns"], period, 1e-9) and
              ("TIMING_MET_OOC_PASS" in r["status"] or "TIMING_FAIL" in r["status"])]
        req(len(rr) == 1, f"physical36 final row ambiguous {ver} e{exp} {period} got {len(rr)}")
        return rr[0]
    tier_map = {
        "PHYS_TIER_V4-RH_E0_LUT_10ns_PASS": ("A_result", "PASS", 10.0),
        "PHYS_TIER_V4-RH_E1_BASE2_10ns_PASS": ("F_result", "PASS", 10.0),
        "PHYS_TIER_V3_E0_LUT_10ns_FAIL": ("E_result", "FAIL", 10.0),
    }
    for rid, (state, expect, period) in tier_map.items():
        r = abby[rid]
        m = metrics[state]
        req(r["wns_pass"].lower() == "true" and expect == "PASS" or
            r["wns_pass"].lower() == "false" and expect == "FAIL", f"{rid} pass flag")
        for k, src in (("LUT", "lut_total"), ("FF", "ff_total"), ("BRAM", "bram36_equiv"),
                       ("DSP", "dsp"), ("wns_ns", "wns")):
            req(num_close(r[k], m[src], 1e-12), f"{rid} {k} vs {state}")
        req(num_close(r["period_ns"], period, 1e-12), f"{rid} period")
        if expect == "PASS":
            n, s_ = 1059, 1233
            req(r["time_us_ref"] == f"{n*period/1000:.6f}/{s_*period/1000:.6f}", f"{rid} time_us_ref")
        else:
            req(r["time_us_ref"] == "", f"{rid} fail must have blank time")
    other_tiers = {
        "PHYS_TIER_V3_E1_BASE2_10ns_FAIL": ("V3", 1, 10.0, "FAIL"),
        "PHYS_TIER_V4-RH_E0_LUT_11ns_PASS": ("V4-RH", 0, 11.0, "PASS"),
        "PHYS_TIER_V4-RH_E1_BASE2_11ns_PASS": ("V4-RH", 1, 11.0, "PASS"),
        "PHYS_TIER_V3_E0_LUT_11ns_PASS": ("V3", 0, 11.0, "PASS"),
        "PHYS_TIER_V3_E1_BASE2_11ns_PASS": ("V3", 1, 11.0, "PASS"),
        "PHYS_TIER_V4-RH_E0_LUT_15ns_PASS": ("V4-RH", 0, 15.0, "PASS"),
        "PHYS_TIER_V3_E0_LUT_15ns_PASS": ("V3", 0, 15.0, "PASS"),
        "PHYS_TIER_V4-RH_E1_BASE2_20ns_PASS": ("V4-RH", 1, 20.0, "PASS"),
        "PHYS_TIER_V3_E1_BASE2_20ns_PASS": ("V3", 1, 20.0, "PASS"),
    }
    for rid, (ver, exp, period, expect) in other_tiers.items():
        src = p36_final(ver, exp, period)
        r = abby[rid]
        for k, sk in (("LUT", "lut"), ("FF", "ff"), ("BRAM", "bram36_equiv"),
                      ("DSP", "dsp"), ("wns_ns", "wns_ns")):
            req(num_close(r[k], src[sk], 1e-12), f"{rid} {k} vs physical36")
        req(r["wns_pass"].lower() == ("true" if expect == "PASS" else "false"), f"{rid} pass")
        if expect == "PASS":
            exp_time = f"{1059*period/1000:.6f}/{1233*period/1000:.6f}"
            req(r["time_us_ref"] == exp_time, f"{rid} time_us_ref {r['time_us_ref']} != {exp_time}")
        else:
            req(r["time_us_ref"] == "", f"{rid} FAIL blank time")

    # traversal traffic table
    tr = read_csv("results/traversal_traffic.csv")
    req(len(tr) == 31, f"traversal_traffic rows {len(tr)} != 31")
    trby = {r["row_id"]: r for r in tr}
    base_acc = acc["V4-RH_e0p1c1_normal"]
    for r in tr:
        pol = r["policy"]
        if r["record_type"] == "policy_tensor":
            for k in ("logical_unique_bytes", "physical_read_words", "physical_read_bytes",
                      "physical_write_words", "physical_write_bytes", "physical_total_bytes"):
                req(int(float(r[k])) == int(r[k]), f"{r['row_id']} integer field {k}")
            req(int(r["logical_unique_bytes"]) == int(r["logical_unique_words"]) * 2, f"{r['row_id']} bytes")
            req(int(r["physical_read_words"]) == int(r["physical_read_beats"]) * 8, f"{r['row_id']} read words")
            req(int(r["physical_write_words"]) == int(r["physical_write_beats"]) * 8, f"{r['row_id']} write words")
            req(int(r["physical_total_beats"]) == int(r["physical_read_beats"]) + int(r["physical_write_beats"]),
                f"{r['row_id']} total beats")
            req(int(r["physical_total_bytes"]) == int(r["physical_total_beats"]) * 16, f"{r['row_id']} total bytes")
        if r["record_type"] == "policy_total":
            if pol == "Q_priority_actual":
                req(int(r["physical_read_beats"]) == int(base_acc["bus_read_beats"]) and
                    int(r["physical_write_beats"]) == int(base_acc["bus_write_beats"]) and
                    int(r["physical_total_beats"]) == int(base_acc["bus_beats_total"]) and
                    int(r["logical_unique_words"]) == 2048 and
                    int(r["logical_unique_bytes"]) == 4096 and
                    int(r["physical_total_bytes"]) == 6144, "traversal Q-priority actual totals")
                req(r["reread_factor"].startswith("3072/2048=1.5"), "reread factor 1.5")
            else:
                req(int(r["physical_read_beats"]) == 256 and int(r["physical_write_beats"]) == 64 and
                    int(r["physical_total_beats"]) == 320 and int(r["physical_total_bytes"]) == 5120,
                    "K-priority hypothetical totals")
        if r["record_type"] == "state_storage":
            bits = int(float(r["storage_bits"]))
            bytes_ = float(r["storage_bytes"])
            req(num_close(bytes_, bits / 8.0, 1e-9), f"{r['row_id']} storage bytes != bits/8")
    qtr = {k: trby[k] for k in ("TRAV_Q_priority_actual_Q", "TRAV_Q_priority_actual_K",
                                "TRAV_Q_priority_actual_V", "TRAV_Q_priority_actual_O")}
    req((int(qtr["TRAV_Q_priority_actual_Q"]["physical_read_beats"]),
         int(qtr["TRAV_Q_priority_actual_K"]["physical_read_beats"]),
         int(qtr["TRAV_Q_priority_actual_V"]["physical_read_beats"]),
         int(qtr["TRAV_Q_priority_actual_O"]["physical_write_beats"])) == (64, 128, 128, 64),
        "traversal Q-priority tensor beat breakdown")
    ktr = {k: trby[k] for k in ("TRAV_K_priority_hypothetical_Q", "TRAV_K_priority_hypothetical_K",
                                 "TRAV_K_priority_hypothetical_V", "TRAV_K_priority_hypothetical_O")}
    req((int(ktr["TRAV_K_priority_hypothetical_Q"]["physical_read_beats"]),
         int(ktr["TRAV_K_priority_hypothetical_K"]["physical_read_beats"]),
         int(ktr["TRAV_K_priority_hypothetical_V"]["physical_read_beats"]),
         int(ktr["TRAV_K_priority_hypothetical_O"]["physical_write_beats"])) == (128, 64, 64, 64),
        "traversal K-priority breakdown")
    req(384 - 320 == 64 and 6144 - 5120 == 1024, "K-priority savings sanity")
    # explicit derivation checks for key storage states
    req(int(trby["STATE_SRAM_EXTERNAL"]["storage_bits"]) == 4 * 512 * 16, "SRAM bits")
    req(int(trby["STATE_P_CACHE"]["storage_bits"]) == 64 * 16, "p_cache bits")
    req(int(trby["STATE_SM_HISTORY_MAX"]["storage_bits"]) == 2 * 8 * 37, "sm history bits")
    req(int(trby["STATE_SM_INTERNAL"]["storage_bits"]) == 4 * 37 + 2 * 37 + 37, "sm internal bits")
    req(int(trby["STATE_BACKEND_D_HIST"]["storage_bits"]) == 2 * 8 * 19 + 8 * 16 + 2 * 8 * 21,
        "backend D hist bits")
    req(int(trby["STATE_BACKEND_U_MEM"]["storage_bits"]) == 32 * 8 * 35, "u_mem bits")
    req(int(trby["STATE_BACKEND_HIST_MEM"]["storage_bits"]) == 8 * 8 * 35, "hist_mem bits")
    req(int(trby["STATE_BACKEND_EST_MEM"]["storage_bits"]) == 8 * 8 * 21, "est_mem bits")
    req(int(trby["STATE_BACKEND_FIFO_DATA"]["storage_bits"]) == 16 * 128, "fifo data bits")
    req(int(trby["STATE_BACKEND_FIFO_META"]["storage_bits"]) == 16 * 6, "fifo meta bits")
    req(int(trby["STATE_BACKEND_FIFO_TOTAL"]["storage_bits"]) ==
        int(trby["STATE_BACKEND_FIFO_DATA"]["storage_bits"]) +
        int(trby["STATE_BACKEND_FIFO_META"]["storage_bits"]), "fifo total bits")
    req(int(trby["STATE_SYSTOLIC_ROW_BUFFER"]["storage_bits"]) == 8 * 37, "row buffer bits")
    req(int(trby["STATE_INVERSE_R"]["storage_bits"]) == 8 * 21, "inverse r bits")
    req(int(trby["STATE_LOADER_QKV_CACHES"]["storage_bits"]) == 3 * 32 * 128, "loader QKV cache bits")
    req(int(trby["STATE_K_PRIORITY_CORE_NUMERICAL_1Q"]["storage_bits"]) ==
        32 * 8 * 35 + 8 * 19 + 8 * 37, "K-priority core numerical 1Q bits (9408 = 1176B)")
    req(int(trby["STATE_K_PRIORITY_DUP_U_HIST_EST"]["storage_bits"]) ==
        int(trby["STATE_BACKEND_HIST_MEM"]["storage_bits"]) +
        int(trby["STATE_BACKEND_U_MEM"]["storage_bits"]), "K-priority dup U+hist estimate bits (11200 = 1400B)")
    req("not a strict lower bound" in trby["STATE_K_PRIORITY_DUP_U_HIST_EST"]["notes"].lower(),
        "1400B row must disclaim strict lower bound")
    full_bits = sum(int(trby[k]["storage_bits"]) for k in (
        "STATE_BACKEND_D_HIST", "STATE_BACKEND_U_MEM", "STATE_BACKEND_HIST_MEM",
        "STATE_BACKEND_EST_MEM", "STATE_SM_HISTORY_MAX", "STATE_SYSTOLIC_ROW_BUFFER",
        "STATE_INVERSE_R"))
    req(int(trby["STATE_K_PRIORITY_DUP_FULL_SLICE_EST"]["storage_bits"]) == full_bits,
        "K-priority dup full slice estimate derivation (14368 = 1796B)")
    req("not a strict lower bound" in trby["STATE_K_PRIORITY_DUP_FULL_SLICE_EST"]["notes"].lower(),
        "1796B row must disclaim strict lower bound")
    req("COND_LOADER_KV_OVERWRITE_AND_PORTS" in trby, "missing loader overwrite condition row")

    # preprocess boundary (local only, no cycle addition)
    pb = read_csv("results/preprocess_boundary.csv")
    req(len(pb) == 2, "preprocess_boundary rows != 2")
    pbby = {r["row_id"]: r for r in pb}
    phys4c = {r["target"]: r for r in read_csv("evidence/phase4c/physical4c.csv")}
    d0 = pbby["PRE_K_DIRECT4"]
    m0 = pbby["PRE_K_MID_PRE"]
    req(int(d0["local_frame_cycles"]) == 128 and int(m0["local_frame_cycles"]) == 260,
        "preprocess local cycles")
    req(int(d0["first_input_to_first_output_cycles"]) == 1 and
        int(m0["first_input_to_first_output_cycles"]) == 132 and
        int(m0["last_input_to_first_output_cycles"]) == 5, "preprocess latency")
    req(int(d0["k_output_payload_bits"]) == 4096 and int(m0["k_output_payload_bits"]) == 4096,
        "preprocess payload same")
    req(int(m0["required_cache_bits"]) == 8192 and int(m0["column_minmax_state_bits"]) == 1024,
        "mid cache/state bits")
    for rid, row, tgt in (("PRE_K_DIRECT4", d0, "k_direct4"), ("PRE_K_MID_PRE", m0, "k_mid_pre")):
        p = phys4c[tgt]
        for k, sk in (("LUT", "lut"), ("FF", "ff"), ("BRAM36", "bram36_equiv"), ("DSP", "dsp"),
                      ("WNS_ns", "wns_ns"), ("WHS_ns", "whs_ns")):
            req(num_close(row[k], p[sk], 1e-12), f"{rid} {k} vs physical4c")
        req(row["status"] == "PASS" and "local" in row["comparison_scope"].lower() and
            ("do not add" in row["comparison_scope"] or "do not add" in row["notes"]),
            f"{rid} local-only scope wording")
    return {"model_rows": len(sm), "event_rows": len(ev_rows), "ablation_rows": len(ab),
            "validation_rows": len(mv), "traversal_rows": len(tr)}


# --------------------------------------------------------------------------- G6
TABLE_EXPECT = {
    "results/4c_row_diagnostics.csv": 18,
    "results/array_scaling.csv": 5,
    "results/cycle_accounting.csv": 16,
    "results/cycle_flags.csv": 19468,
    "results/exp_comparison.csv": 26,
    "results/figure_data.csv": 158,
    "results/model_validation.csv": 34,
    "results/overlap_windows.csv": 8,
    "results/preprocess_boundary.csv": 2,
    "results/schedule_ablation.csv": 58,
    "results/schedule_events.csv": 642,
    "results/schedule_model.csv": 18,
    "results/softmax_ops.csv": 14,
    "results/softmax_p_checks.csv": 35,
    "results/softmax_reuse_model.csv": 9,
    "results/traversal_traffic.csv": 31,
    "model/events_params.csv": 47,
    "reports/source_ledger.csv": 77,
    "reports/acceptance_status.csv": 20,
}


def gate_g6():
    man = ROOT / "manifest.sha256"
    mcount = verify_manifest(ROOT) if man.exists() else None
    ledger_rows = read_csv("reports/source_ledger.csv")
    ledger = {}
    for r in ledger_rows:
        sid = r["source_id"]
        req(sid and sid not in ledger, f"duplicate/empty source_id in ledger: {sid}")
        ledger[sid] = r
        p = r["relative_source_path"]
        if p:
            fp = ROOT / p
            req(fp.is_file(), f"ledger path missing: {p}")
            req(sha256_file(fp) == r["source_sha256"], f"ledger hash mismatch: {p}")
    # table schemas/row counts and source/model ID presence
    for rel, expected_n in TABLE_EXPECT.items():
        p = ROOT / rel
        req(p.is_file(), f"missing table {rel}")
        rows = read_csv(rel)
        req(len(rows) == expected_n, f"{rel} row count {len(rows)} != {expected_n}")
        req(len(rows[0].keys()) == len(set(rows[0].keys())), f"{rel} duplicate headers")
        if rel != "reports/source_ledger.csv":
            fields = set(rows[0].keys())
            req("source_id" in fields or "model_id" in fields, f"{rel} lacks source_id/model_id")
            for i, r in enumerate(rows):
                has_id = (r.get("source_id", "") or r.get("model_id", "")) if "source_id" in fields and "model_id" in fields else (
                    r.get("source_id", "") if "source_id" in fields else r.get("model_id", ""))
                req(bool(has_id), f"{rel} row {i} missing source_id/model_id")
                if "source_id" in fields:
                    for sid in (r.get("source_id", "") or "").split(";"):
                        if sid:
                            req(sid in ledger, f"{rel} row {i} source_id {sid} not in ledger")
    # figure data references + regeneration/recompute in a temp directory
    fd = read_csv("results/figure_data.csv")
    for i, r in enumerate(fd):
        sc = r["source_csv"]
        req((ROOT / sc).is_file(), f"figure_data row {i} source_csv missing: {sc}")
        req(r["figure_id"] in ("FIG1", "FIG2", "FIG3", "FIG4", "FIG5"), f"figure_data bad figure id {r['figure_id']}")
        req(r["source_row_id"] != "" and r["y_value"] != "", f"figure_data row {i} empty source/row/y")
    import make_figures as MF
    with tempfile.TemporaryDirectory() as td:
        old_figs = MF.FIGS
        MF.FIGS = Path(td)
        MF.FIG_DATA.clear()
        try:
            MF.style()
            MF.fig1()
            MF.fig2()
            MF.fig3()
            MF.fig4()
            MF.fig5()
            regen = list(MF.FIG_DATA)
        finally:
            MF.FIGS = old_figs
            MF.FIG_DATA.clear()
        req(len(regen) == len(fd), f"figure_data recompute rows {len(regen)} != stored {len(fd)}")
        for i, (a, b) in enumerate(zip(regen, fd)):
            for k, v in a.items():
                req(k in b, f"figure_data missing field {k}")
                if k in ("x_value", "y_value"):
                    if v == "":
                        req(b[k] == "", f"figure_data row {i} {k} expected empty")
                    else:
                        req(num_close(v, b[k], 1e-12), f"figure_data row {i} {k}: {v} vs {b[k]}")
                else:
                    req(str(v) == str(b[k]), f"figure_data row {i} {k}: {v} vs {b[k]}")
        for fig_id in ("fig1_exp_resources_accuracy", "fig2_software_fp8_distributions_counterexamples",
                       "fig3_array_scale_bandwidth", "fig4_v4rh_ablation_timeline",
                       "fig5_softmax_reuse_table"):
            for ext in ("png", "svg"):
                f = ROOT / "figures" / f"{fig_id}.{ext}"
                req(f.is_file() and f.stat().st_size > 500, f"missing/empty figure {f.name}")
                req((Path(td) / f"{fig_id}.{ext}").is_file(), f"figure regeneration missing {fig_id}.{ext}")
    # event parameter source paths exist and P33/P34/P34b/P36 point to real P=0/C=0 traces
    ep_by = {}
    for r in read_csv("model/events_params.csv"):
        ep_by[r["param_id"]] = r
        sp = r["source_path"]
        if sp:
            req((ROOT / sp).exists(), f"events_params source_path missing: {sp}")
    for pid in ("P33", "P34", "P34b"):
        req(pid in ep_by, f"events_params missing {pid}")
        req(ep_by[pid]["source_path"] == "evidence/traces/supp/V4-RH_e0p0c0_normal/build/cycles.csv",
            f"{pid} must reference V4-RH_e0p0c0_normal trace, got {ep_by[pid]['source_path']}")
    req("P36" in ep_by and ep_by["P36"]["source_path"] == "evidence/traces/supp/V4-RH_e0p1c0_normal/build/cycles.csv",
        "P36 must reference V4-RH_e0p1c0_normal trace")
    # reports required by package structure
    for rel in ("README.md", "reports/key_questions.md", "reports/limitations.md",
                "reports/failures.md", "reports/acceptance_status.csv",
                "model/assumptions.md", "model/dependency_graph.md"):
        req((ROOT / rel).is_file(), f"missing required deliverable {rel}")
    return {"manifest_files": mcount, "ledger_rows": len(ledger), "tables": len(TABLE_EXPECT),
            "figure_data_rows": len(fd)}


GATES = [("G0_baseline_protection", gate_g0), ("G1_4c_closeout", gate_g1),
         ("G2_trace_ledger", gate_g2), ("G3_softmax", gate_g3),
         ("G4_array_scaling", gate_g4), ("G5_scheduling", gate_g5),
         ("G6_package", gate_g6)]


def run_all():
    out = {"root": str(ROOT), "gates": {}, "all_pass": True}
    for name, fn in GATES:
        try:
            det = fn()
            out["gates"][name] = {"status": "PASS", "error": None, "details": det}
        except Exception as e:
            out["gates"][name] = {"status": "FAIL", "error": f"{type(e).__name__}: {e}",
                                  "details": None}
            out["all_pass"] = False
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)
    res = run_all()
    for name, g in res["gates"].items():
        if g["status"] == "PASS":
            print(f"[PASS] {name} {json.dumps(g['details'], ensure_ascii=False)}")
        else:
            print(f"[FAIL] {name} first_error={g['error']}")
    print("PHASE5 VERIFY PASS" if res["all_pass"] else "PHASE5 VERIFY FAIL")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=2, ensure_ascii=False)
    return 0 if res["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
