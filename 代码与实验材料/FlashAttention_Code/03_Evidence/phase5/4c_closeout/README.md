# Phase 5 4C closeout (corrections A/B) — original Phase4C archive untouched

The frozen `FlashAttention_Phase4C_Review.zip` was not modified. Its identity is recorded in
`original_package_check.json` and `original_4c_manifest.sha256`:

- archive SHA-256 `08432b4ee4b7b602f1978c683cf0eaff18b0bc95ca0ab037e1b522c5027b2e41`, 318 entries,
  3,787,857 bytes, uncompressed 12,985,924 bytes;
- internal manifest 317 entries, manifest SHA-256
  `d64fed08f9b280c752090fd669ec4e03804d6459f204471ba58716cd0367efcf`;
- the frozen archive lacks `runs/reverify/reverify_result.json` (required by the Phase4C taskbook).

All files in this directory are Phase 5 additions. Corrected documentation is under
`corrected_docs/`; original package files are never overwritten.

## Correction A — documentation attribution and row diagnostics

`corrected_docs/README.md` and `corrected_docs/software_report.md` fix the wording that wrongly
attributed the `fresh_wide_04` row7 (zero-based case 172) example. The original QKV-derived
diagnostics are in `../results/4c_row_diagnostics.csv` (18 rows: ref, E4-direct, E4-mid, E4-first,
U8, Switch-direct, Switch-mid, and V-fixed-raw Vref paths for cases 170 and 172).

Confirmed facts (no rule, sample, or threshold change):

- Case 172 (`fresh_wide_04`) row7: raw Key8/Key10 scores 623310.3283 / 623308.2307, gap 2.0976,
  Softmax probabilities about 89.067% / 10.933%. Direct FP8 score gap 2878, mid gap 554;
  quantized probabilities almost all on Key8. Both FP8 paths full quantized row MAE 8.9564660249;
  with V fixed raw the row MAE is still 8.3367051670, max error -26.220665 at col31, col28 total
  error +25.775955 (QK-only raw V +18.940018; further replacing V by quantized V adds
  +6.835938). The winner is kept, but the attention-weight distribution is distorted by QK
  quantization; V quantization is not the main cause. MAE is not linearly additive; only
  per-element signed differences are decomposable.
- Case 170 (`fresh_wide_02`) row9 is the true winner-flip comparison (ref top1 Key15; E4-mid /
  E4-first / mid-Vref top1 Key7; direct remains Key15 with row MAE 2.365234). Full top2/all16
  scores, probabilities, per-column Vref/Vq outputs and diffs are in the CSV.

Interpretation in the reports distinguishes "ranking changed" from "ranking kept but weights
distorted". 4C is not advertised as a chip benefit: all-200 mean MAE mid 0.703906 vs direct
0.957179; stress96 mid 2.893133 vs direct 3.179113; max absolute error is larger; Switch stress
mid 2.179581 is slightly worse than direct 2.165353. Mid/direct K payload is both 4096 bit/frame;
independent hardware local cycles 260 vs 128, LUT 2264 vs 207, FF 1332 vs 114, BRAM36 1 vs 0.
TB reorder is testbench-only and not synthesized. Only attribution was fixed; experiment
conclusions are unchanged.

## Correction B — clean reverify of the original package

The original archive was extracted to a fresh short path (`C:/fa5_4c_orig`), its original manifest
was verified first (317/317 OK, rc 0), and `scripts/phase4c/reverify_checks.py` was run without
reusing compiled artifacts. Real stdout/stderr/rc are saved under `reverify_evidence/` and `runs/`:

- `4c_orig_manifest_stdout.txt` / `4c_orig_manifest_rc.txt` (manifest PASS);
- `4c_orig_reverify_stdout.txt` / `4c_orig_reverify_stderr.txt` / `4c_orig_reverify_rc.txt` (rc 0,
  `REVERIFY PASS`); the original run wrote `runs/reverify/reverify_result.json` inside the fresh
  extraction; its saved copy here is `reverify_evidence/reverify_result.json` with SHA-256
  `01c48d0aa5f2e259fcea6b4ec1591f2aad3c4956751792249639eedf3320d2f6`. No result.json was faked
  into the original archive;
- software re-hash: 10/10 frozen output hashes matched byte-for-byte on this Windows 11 /
  Python 3.13.16 / NumPy 2.5.4 host; this is recorded as same-toolchain byte match, not claimed
  as cross-system hash match. Tool versions are in `reverify_evidence/tool_versions.json`;
- real `joint_1` compile/sim logs produced by the clean run: `PASS k_mid_to_tile4 frames=1
  mid_words=128 mid_bytes=512 tile_rows=64 scores=256 edges=783 errors=0`; 512 K encodings and
  256 score details compared independently in `4c_detail_compare.json` with 0 mismatches
  (`detail_compare_ok=true`).

The corrected-file hashes are archived separately in this directory's `manifest.sha256`, generated
over this closeout directory only, so they never overwrite the original 4C manifest.

## Provenance and phases

Original inputs copied for diagnostics are under `source_inputs/` (`cases.csv`, `fresh.csv`,
`codes.npy`, `mid.npy`, `model.npy`, `qkv.npy`, `fresh.npy`, `digests.json`). Original package
identity and clean-reverify checks are in `original_package_check.json` and
`reverify_evidence/`. The frozen Phase4C ZIP and all frozen project trees remain untouched.
