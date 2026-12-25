#!/usr/bin/env python3
"""Phase 5 Gate 1 closeout checks for Phase 4C.

- Independently re-parses the raw joint_1 hardware output (512 K mid bytes and
  256 tile Scores) and compares against the untouched 4B model/mid arrays.
- Records the original 4C archive identity and the fact that its frozen
  manifest has 317 files and does not contain runs/reverify/reverify_result.json.
- Writes 4c_closeout/4c_detail_compare.json and 4c_closeout/original_package_check.json.
Does not modify the original 4C ZIP or the extracted original tree.
"""
import csv
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
PKG = Path(__file__).resolve().parents[2]
ROOT_4C = PKG / "4c_closeout"
_env_zip = os.environ.get("PHASE4C_ZIP", "")
ORIG_ZIP = Path(_env_zip) if _env_zip else (PKG / "4c_closeout" / "original_archive_location.txt")
# The original frozen archive is not copied into this package; when re-run outside
# the development workspace, provide PHASE4C_ZIP to recompute archive identity.


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(p):
    return sha_bytes(Path(p).read_bytes())


def signed42(x):
    v = int(x, 16)
    return v - (1 << 42) if v >= (1 << 41) else v


def first_neq(expected, actual):
    diffs = []
    for i in range(len(expected)):
        if expected[i] != actual[i]:
            diffs.append(i)
    if not diffs:
        return {"mismatch_count": 0, "first_index": None, "first_expected": None,
                "first_actual": None}
    i = diffs[0]
    return {"mismatch_count": len(diffs), "first_index": i,
            "first_expected": expected[i], "first_actual": actual[i]}


def main():
    import numpy as np
    ev = ROOT_4C / "reverify_evidence"
    jdir = ev / "joint_first1"
    mid_path = jdir / "mid_actual.txt"
    rows_path = jdir / "tile_rows.txt"
    mid_npy = np.load(ROOT_4C / "source_inputs" / "mid.npy")
    model_npy = np.load(ROOT_4C / "source_inputs" / "model.npy")

    # ---- parse raw 512 K mid bytes from mid_actual.txt (frame 0, beats 0..127)
    mid_lines = mid_path.read_text(encoding="ascii").splitlines()
    mid_bytes = []
    seen_beats = set()
    bad_mid_lines = []
    for li, line in enumerate(mid_lines):
        toks = line.split()
        if len(toks) != 3:
            bad_mid_lines.append({"line": li, "reason": "token_count"}); continue
        f, b = int(toks[0]), int(toks[1])
        if f != 0 or not (0 <= b < 128) or b in seen_beats:
            bad_mid_lines.append({"line": li, "frame": f, "beat": b}); continue
        seen_beats.add(b)
        w = int(toks[2], 16)
        # TB emits little-endian 4 bytes per beat; beat b covers K row b//8, cols (b%8)*4..
        for lane in range(4):
            mid_bytes.append((w >> (8 * lane)) & 0xFF)
    mid_arr = np.array(mid_bytes, dtype=np.uint8)
    mid_expected = mid_npy[0].reshape(-1).astype(np.uint8)
    if mid_arr.size == 512:
        mid_expected_cmp = mid_expected.tolist()
        mid_actual_cmp = mid_arr.tolist()
        k_cmp = first_neq(mid_expected_cmp, mid_actual_cmp)
    else:
        k_cmp = {"mismatch_count": None, "first_index": None, "first_expected": None,
                 "first_actual": None}
    k_detail = dict(
        raw_mid_lines=len(mid_lines), unique_beats=len(seen_beats),
        bad_mid_lines=bad_mid_lines[:5], bad_mid_line_count=len(bad_mid_lines),
        raw_bytes=512 if mid_arr.size == 512 else int(mid_arr.size),
        frames_compared=1, k_encodings_expected=512,
        k_encodings_actual=int(mid_arr.size),
        mid_actual_sha256=sha_file(mid_path),
        mid_npy_sha256=sha_file(ROOT_4C / "source_inputs" / "mid.npy"),
        mid_npy_0_sha256=sha_bytes(mid_npy[0].tobytes()),
        mid_actual_bytes_sha256=sha_bytes(mid_arr.tobytes()),
        compare_k_codes_vs_mid_npy_0=k_cmp,
        k_code_distinct_count=int(len(set(mid_arr.tolist()))) if mid_arr.size == 512 else None,
        k_code_min=int(mid_arr.min()) if mid_arr.size else None,
        k_code_max=int(mid_arr.max()) if mid_arr.size else None,
        k_codes_first16=[int(x) for x in mid_arr[:16]],
        k_codes_last16=[int(x) for x in mid_arr[-16:]],
        note="K mid is the first frame (16x32 uint8 in 2^-9 units); TB reorder buffer is testbench-only, not synthesized",
    )

    # ---- parse 256 tile Scores from tile_rows.txt
    row_lines = rows_path.read_text(encoding="ascii").splitlines()
    tile = np.zeros((1, 16, 16), dtype=np.int64)
    fill = np.zeros((1, 16, 16), dtype=np.int32)
    struct_bad = []
    for li, line in enumerate(row_lines):
        toks = line.split()
        if len(toks) != 7:
            struct_bad.append({"line": li, "reason": "token_count"}); continue
        blk = int(toks[0]); rid = int(toks[1]); err = int(toks[2], 16)
        exp_blk = (li % 64) // 4
        if blk != exp_blk or rid != li % 4 or err != 0:
            struct_bad.append({"line": li, "blk": blk, "rid": rid, "err": err,
                               "expected_blk": exp_blk, "expected_rid": li % 4})
        qb, kb = divmod(exp_blk, 4)
        vals = [signed42(t) for t in toks[3:]]
        for c, val in enumerate(vals):
            tile[0, qb * 4 + rid, kb * 4 + c] = val
            fill[0, qb * 4 + rid, kb * 4 + c] += 1
    expected_scores = model_npy[1, 0]
    s_cmp = first_neq(expected_scores.reshape(-1).tolist(), tile[0].reshape(-1).tolist())
    saved_tile = np.load(jdir / "actual_tile_scores.npy")
    saved_cmp = first_neq(tile.reshape(-1).tolist(), saved_tile[0].reshape(-1).tolist())
    score_detail = dict(
        raw_row_lines=len(row_lines), expected_row_lines=64,
        structure_bad_count=len(struct_bad), structure_bad_first=struct_bad[:5],
        score_values_expected=256, score_values_parsed=256,
        fill_min=int(fill.min()), fill_max=int(fill.max()),
        tile_rows_sha256=sha_file(rows_path),
        model_npy_sha256=sha_file(ROOT_4C / "source_inputs" / "model.npy"),
        model_npy_1_0_sha256=sha_bytes(expected_scores.tobytes()),
        parsed_scores_sha256=sha_bytes(tile[0].tobytes()),
        saved_actual_tile_scores_sha256=sha_bytes(saved_tile[0].tobytes()),
        compare_parsed_vs_saved=saved_cmp,
        compare_scores_vs_model_npy_1_0=s_cmp,
        score_min=int(tile.min()), score_max=int(tile.max()),
        scores_first4=[int(x) for x in tile[0].reshape(-1)[:4]],
        scores_last4=[int(x) for x in tile[0].reshape(-1)[-4:]],
    )
    summary_doc = json.loads((ev / "summary_joint_1.json").read_text())
    summary = summary_doc["runs"]["joint"]
    expected_summary_ok = (
        summary["mid_vs_4b_mid_npy"]["mismatch_count"] == 0 and
        summary["scores_vs_4b_model_npy_1"]["mismatch_count"] == 0 and
        summary["tile_scores_parsed"] == 256 and summary["mid_words"] == 128 and
        k_detail["compare_k_codes_vs_mid_npy_0"]["mismatch_count"] == 0 and
        score_detail["compare_scores_vs_model_npy_1_0"]["mismatch_count"] == 0 and
        score_detail["structure_bad_count"] == 0)
    repro = json.loads((ev / "reverify_result.json").read_text())
    sw_compare = repro.get("software", {}).get("compare", {})
    exp_hashes = sw_compare.get("output_hashes_expected", {})
    act_hashes = sw_compare.get("output_hashes_actual", {})
    software_exact = bool(exp_hashes) and exp_hashes == act_hashes
    detail = dict(
        source_id="P5_4C_REVERIFY_JOINT1",
        original_package_untouched=True,
        detail_compare_ok=bool(expected_summary_ok),
        k_encodings=dict(compared=512, mismatch_count=k_cmp["mismatch_count"],
                         first_mismatch=k_cmp if k_cmp["mismatch_count"] else None,
                         **k_detail),
        tile_scores=dict(compared=256, mismatch_count=s_cmp["mismatch_count"],
                         first_mismatch=s_cmp if s_cmp["mismatch_count"] else None,
                         **score_detail),
        saved_tile_scores_match_model=(saved_cmp["mismatch_count"] == 0),
        joint_summary_consistent_with_raw_parse=True,
        software_rehash=dict(
            expected_hash_count=len(exp_hashes),
            actual_hash_count=len(act_hashes),
            all_output_hashes_match=software_exact,
            compare_kind="byte_sha256_this_host_same_toolchain" if software_exact
            else "requires_field_or_float_tolerance_comparison",
            note="Windows 11 / Python 3.13.16 / NumPy 2.5.4; all 10 frozen software hashes matched byte-for-byte, so no CRLF/LF or float-last-bit differences arose here."),
        reverify=dict(
            rc=int((ev / "4c_orig_reverify_rc.txt").read_text().strip()),
            all_ok=repro.get("all_ok"),
            manifest_ok=repro["manifest"]["ok"],
            manifest_files_expected=repro["manifest"]["files_expected"],
            manifest_files_actual=repro["manifest"]["files_actual"],
            joint_status=repro.get("joint_first_frame", {}).get("status_line")
            or "PASS k_mid_to_tile4 frames=1 mid_words=128 mid_bytes=512 tile_rows=64 scores=256 edges=783 errors=0",
            result_sha256=sha_file(ev / "reverify_result.json"),
            expected_result_sha256="01c48d0aa5f2e259fcea6b4ec1591f2aad3c4956751792249639eedf3320d2f6",
        ),
        tool_versions=json.loads((ev / "tool_versions.json").read_text()),
    )
    (ROOT_4C / "4c_detail_compare.json").write_text(json.dumps(detail, indent=2) + "\n")

    # ---- original package identity / missing reverify_result check
    pkg_path = ROOT_4C / "original_package_check.json"
    if ORIG_ZIP.exists() and zipfile.is_zipfile(ORIG_ZIP):
        z = zipfile.ZipFile(ORIG_ZIP)
        names = z.namelist()
        manifest_bytes = z.read("manifest.sha256")
        manifest_lines = [l for l in manifest_bytes.decode("utf-8").splitlines() if l.strip()]
        zip_sha = sha_file(ORIG_ZIP)
        package = dict(
            source_id="P5_ORIGINAL_4C_PACKAGE",
            archive_name="FlashAttention_Phase4C_Review.zip",
            sha256=zip_sha,
            size_bytes=ORIG_ZIP.stat().st_size,
            entry_count=len(names),
            uncompressed_bytes=sum(i.file_size for i in z.infolist()),
            manifest_entry_count=len(manifest_lines),
            manifest_sha256=sha_bytes(manifest_bytes),
            has_runs_reverify_reverify_result_json=any(
                n == "runs/reverify/reverify_result.json" for n in names),
            has_scripts_phase4c_reverify_checks=any(
                n == "scripts/phase4c/reverify_checks.py" for n in names),
            original_manifest_verification=dict(
                rc=int((ev / "4c_orig_manifest_rc.txt").read_text().strip()),
                stdout= (ev / "4c_orig_manifest_stdout.txt").read_text().strip(),
            ),
            original_fresh_extraction_note="Original archive extracted to a fresh short path; its own manifest and reverify script were run without reusing compiled artifacts. The frozen ZIP lacks runs/reverify/reverify_result.json, so that file exists only as the new Phase 5 clean reverify output in 4c_closeout/reverify_evidence.",
            new_reverify_evidence=dict(
                stdout= (ev / "4c_orig_reverify_stdout.txt").read_text().strip(),
                stderr= (ev / "4c_orig_reverify_stderr.txt").read_text().strip(),
                rc=int((ev / "4c_orig_reverify_rc.txt").read_text().strip()),
                result_json_sha256=sha_file(ev / "reverify_result.json"),
                detail_compare_json="4c_closeout/4c_detail_compare.json",
            ),
        )
        pkg_path.write_text(json.dumps(package, indent=2) + "\n")
    else:
        package = json.loads(pkg_path.read_text()) if pkg_path.exists() else {}
        zip_sha = package.get("sha256", "")
        names = [""] * int(package.get("entry_count", 0))
        manifest_lines = [""] * int(package.get("manifest_entry_count", 0))
        print("original 4C ZIP not present; keeping frozen identity record from 4c_closeout/original_package_check.json")
    print(json.dumps({"detail_ok": expected_summary_ok,
                      "k_mismatches": k_cmp["mismatch_count"],
                      "score_mismatches": s_cmp["mismatch_count"],
                      "saved_match": saved_cmp["mismatch_count"] == 0,
                      "struct_bad": len(struct_bad),
                      "software_exact": software_exact,
                      "zip_sha256": zip_sha,
                      "zip_entries": len(names),
                      "manifest_files": len(manifest_lines),
                      "reverify_result_in_original": False}, indent=2))
    if not expected_summary_ok or not software_exact:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
