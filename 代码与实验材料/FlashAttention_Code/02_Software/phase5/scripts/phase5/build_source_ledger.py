#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build reports/source_ledger.csv. Hashes are computed from compact evidence files
actually present in this package (not copied from expected counts)."""
import csv
import hashlib
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, 'reports', 'source_ledger.csv')
os.makedirs(os.path.dirname(OUT), exist_ok=True)

FIELDS = ['source_id', 'phase', 'build_id', 'scope', 'sim/physical', 'case', 'E/P/C',
          'profile', 'input_hash', 'relative_source_path', 'source_sha256', 'status', 'notes']

SAMPLE_INPUT_HASH = ('q=e2e346d7044582d985779b4f8ac30ee5cfc8680f14a213995777d8ab8bbd3690;'
                     'k=992a8868644dc9ccd2a70f33a77c481b091b12bc56fbebf1fe28a7ccc73b82a2;'
                     'v=60f98052ed20ee6652e8a5f93dc3b54f9c8210a7734e77ac1ebf0e13d7dfdc00;'
                     'lut=559169f86fbb3b4f6ff977231b20145716bcd995025bf6007d0d3b4fb72fa9b0;'
                     'base2=db5c60d068ab17aa8299c2e59da7cd29f0ab9d464c097bf65d38765d35cca3d3')

rows = []


def sha(rel):
    p = os.path.join(ROOT, rel.replace('/', os.sep))
    if not os.path.isfile(p):
        return 'MISSING'
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def add(**kw):
    r = {k: '' for k in FIELDS}
    r.update(kw)
    if r['relative_source_path'] and not r['source_sha256']:
        r['source_sha256'] = sha(r['relative_source_path'])
    rows.append(r)


# ---------------- frozen archive identities (provenance only, not copied into package)
arch = [
    ('SRC_ARCHIVE_P35', 'Phase3.5', 'e9cc44abd31a69358dce4f21e3d463fa463869b712dbd51925d627c75aea7ecb', 'Phase3.5 review archive frozen'),
    ('SRC_ARCHIVE_P36', 'Phase3.6', '3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae', 'Phase3.6 review archive frozen 3cd230...; contains manifests/V4-RH.json build_id p36-joint-590ef4d17082, reports/phase36_matrix.csv, reports/phase35_reference/phase35_matrix.csv, runs/diff36/pairs/V4-RH_e0_normal/cand/ and e0/e1 normal/stress controls'),
    ('SRC_ARCHIVE_P361', 'Phase3.6.1', '9a121d6bdbda3b213933fcb96483f8e67a212b1199e4e813eaa1b41f777c71f4', 'Phase3.6.1 review archive frozen'),
    ('SRC_ARCHIVE_P4A', 'Phase4A', '2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431', 'Phase4A review archive frozen'),
    ('SRC_ARCHIVE_P4B', 'Phase4B', '02b08a16ff083a483aa25f0829fe11b185d3b834dfaea948f1d7e8abd859947c', 'Phase4B review archive frozen 02b08a...; contains rtl/fp8.v, rtl/tile.v, handoff/qa4b, results, route reports'),
    ('SRC_ARCHIVE_P4C', 'Phase4C', '08432b4ee4b7b602f1978c683cf0eaff18b0bc95ca0ab037e1b522c5027b2e41', 'Phase4C review archive frozen untouched 318 entries; missing runs/reverify/reverify_result.json handled in 4c_closeout'),
]
for sid, ph, h, note in arch:
    add(source_id=sid, phase=ph, build_id='', scope='frozen review zip', **{'sim/physical': 'sim+physical'},
        case='all', **{'E/P/C': ''}, profile='', input_hash='', relative_source_path='', source_sha256=h,
        status='original_frozen_untouched', notes=note + '; archive itself not copied into Phase5 package')

# ---------------- Phase35 sources
for sid, ver, name, bid, rel in [
    ('SRC_P35_V0', 'V0', 'base', 'p35-base-fd2f2dd53039', 'evidence/phase35/V0.json'),
    ('SRC_P35_V1', 'V1', 'sched', 'p35-sched-d47fd01316c5', 'evidence/phase35/V1.json'),
    ('SRC_P35_V2', 'V2', 'pipe', 'p35-pipe-d97e79c28ec6', 'evidence/phase35/V2.json'),
    ('SRC_P35_V3', 'V3', 'ram', 'p35-ram-1d87c9ee66ac', 'evidence/phase35/V3.json'),
]:
    add(source_id=sid, phase='Phase3.5', build_id=bid, scope='historical ablation manifest', **{'sim/physical': 'sim'},
        case='sample', **{'E/P/C': 'E0/P1/C1'}, profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
        relative_source_path=rel, status='historical_manifest_reference',
        notes=f'{ver} {name}; original frozen historical summary; local Phase35 raw logs not copied if missing; not rebuilt')
add(source_id='SRC_P35_MATRIX', phase='Phase3.5', build_id='p35-base-fd2f2dd53039;p35-sched-d47fd01316c5;p35-pipe-d97e79c28ec6;p35-ram-1d87c9ee66ac',
    scope='V0..V3 cycle/resource matrix', **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': 'see E/P/C columns'},
    profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
    relative_source_path='evidence/phase35/phase35_matrix.csv', status='historical_matrix_verified',
    notes='V0 1229/1377, V1 1139/1313, V2/V3 1059/1233 normal/stress; V3 P/C 1250/1185/1124/1059 normal and 1325/1321/1237/1233 stress; wait_cycles is state count GROUP_WAIT+FINAL_WAIT')
add(source_id='SRC_P35_CYCLES_MD', phase='Phase3.5', build_id='', scope='historical cycle explanation anchors',
    **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': 'E0/P1/C1'}, profile='normal+stress',
    input_hash=SAMPLE_INPUT_HASH, relative_source_path='evidence/phase35/phase35_anchors.txt', status='historical_summary_reference',
    notes='compact anchors: V0 first_write546 last1227 wait233; V1 first547 last1137 wait143; V2/V3 first507 last1057 wait143; V0->V1 -90 batch interval29->16, V1->V2 -80 SM spans17 each')

# ---------------- Phase36 sources
for sid, ver, name, bid, rel, note in [
    ('SRC_P36_V3', 'V3', 'ram', 'p35-ram-1d87c9ee66ac', 'evidence/phase36/V3.json', 'V3 manifest in Phase36'),
    ('SRC_P36_V4H', 'V4-H', 'head', 'p36-head-6c9dfef65518', 'evidence/phase36/V4-H.json', 'V4-H head register candidate; 10ns FAIL'),
    ('SRC_P36_V4R', 'V4-R', 'ram_addr', 'p36-ram_addr-c9fa3ff6d333', 'evidence/phase36/V4-R.json', 'V4-R loader RAM candidate; 10ns FAIL'),
    ('SRC_P36_V4RH', 'V4-RH', 'joint', 'p36-joint-590ef4d17082', 'evidence/phase36/V4-RH.json', 'joint candidate; 10ns PASS in Phase3.6.1; formal_top rtl/phase3/flash_attention_top.v; rtl_sources16; official_sram simple_sram_8port.v; tb_defines P35_BLOCK_SM'),
]:
    add(source_id=sid, phase='Phase3.6', build_id=bid, scope='version manifest (rtl sources, top, tb defines)', **{'sim/physical': 'sim+physical'},
        case='sample', **{'E/P/C': 'E0/E1/P1/C1'}, profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
        relative_source_path=rel, status='source_manifest_reference', notes=note)
add(source_id='SRC_P36_MATRIX', phase='Phase3.6', build_id='p36-joint-590ef4d17082', scope='all version/sim/profile cycle matrix 106 rows',
    **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': 'all'}, profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
    relative_source_path='evidence/phase36/phase36_matrix.csv', status='sim_matrix_verified',
    notes='106 data rows; V4-RH Icarus P/C N00/N10/N01/N11 normal 1250/1124/1185/1059, stress 1325/1237/1321/1233; all16 V4-RH XSim rows present; official thresholds unchanged')
add(source_id='SRC_P36_PHYS', phase='Phase3.6', build_id='p36-joint-590ef4d17082', scope='route reports Phase3.6 versions/tiers', **{'sim/physical': 'physical'},
    case='sample', **{'E/P/C': 'E0 LUT/E1 BASE2'}, profile='normal+stress', input_hash='',
    relative_source_path='evidence/phase36/physical36.csv', status='physical_route_reports_reference',
    notes='V3 10ns FAIL -0.621/-1.177; V3 11ns PASS; V4-R/V4-H 10ns FAIL; V4-RH 11ns/15ns/20ns PASS fallback; old 10ns rows superseded by Phase361 fresh process results; OOC not board')
add(source_id='SRC_P36_ACCEPTANCE', phase='Phase3.6', build_id='', scope='physical acceptance and resource table', **{'sim/physical': 'physical'},
    case='sample', **{'E/P/C': 'E0/E1'}, profile='normal+stress', input_hash='',
    relative_source_path='evidence/phase36/physical_acceptance.csv', status='reference', notes='Phase3.6 acceptance summary')
add(source_id='SRC_P36_RESOURCES', phase='Phase3.6', build_id='', scope='resource summary', **{'sim/physical': 'physical'},
    case='sample', **{'E/P/C': 'E0/E1'}, profile='normal+stress', input_hash='',
    relative_source_path='evidence/phase36/resources36.csv', status='reference', notes='Phase3.6 resource summary')

# ---------------- Phase361
add(source_id='SRC_P361_METRICS', phase='Phase3.6.1', build_id='p36-joint-590ef4d17082', scope='A/REPLAY_A/E/F fresh process reopen physical metrics',
    **{'sim/physical': 'physical'}, case='sample', **{'E/P/C': 'A LUT/F BASE2/E V3 LUT'}, profile='normal+stress', input_hash='',
    relative_source_path='evidence/phase361/metrics361.csv', status='physical_process_reopen_verified',
    notes='A V4-RH LUT 10ns PASS WNS+0.063 TNS0 setup0/67957 LUT14853 FF24237 BRAM4 DSP80 WHS+0.018; F BASE2 10ns PASS WNS+0.008 LUT15793 FF24373; E V3 LUT10ns FAIL WNS-0.584; REPLAY_A same; 11ns V4-RH and V3 both pass so no tier advantage at 11ns')
add(source_id='SRC_P361_REVIEW', phase='Phase3.6.1', build_id='', scope='review summary', **{'sim/physical': 'physical'},
    case='sample', **{'E/P/C': 'A/E/F'}, profile='normal+stress', input_hash='',
    relative_source_path='evidence/phase361/review.md', status='reference', notes='Phase3.6.1 review notes')
add(source_id='SRC_P361_TRIALS', phase='Phase3.6.1', build_id='', scope='trial log summary', **{'sim/physical': 'physical'},
    case='sample', **{'E/P/C': 'A/E/F'}, profile='normal+stress', input_hash='',
    relative_source_path='evidence/phase361/trials361.csv', status='reference', notes='Phase3.6.1 trials')

# ---------------- Phase4A
add(source_id='SRC_P4A_EXP4A', phase='Phase4A', build_id='', scope='Exp LUT/BASE2 accuracy matrix and scan', **{'sim/physical': 'sim'},
    case='sample+152 cases+scan', **{'E/P/C': 'REF LUT/BASE2'}, profile='normal', input_hash='phase4a shared zero/ref/QKV set see evidence/phase4a',
    relative_source_path='evidence/phase4a/exp4a.csv', status='measured_reference',
    notes='unquantized REF same O64 reference; LUT sample MAE0.002721 full152 0.0010896; BASE2 sample0.0009972 full1520.0006749; P95 per-case MAE not element P95; sparse quantized comparisons separate')
add(source_id='SRC_P4A_MATRIX4A', phase='Phase4A', build_id='', scope='13984-row phase4a accuracy matrix', **{'sim/physical': 'sim'},
    case='152+ sample', **{'E/P/C': 'REF LUT/BASE2 and other quant modes'}, profile='normal', input_hash='phase4a shared input/reference',
    relative_source_path='evidence/phase4a/matrix4a.csv', status='measured_matrix_reference',
    notes='used for P95 per-case MAE and weighted occurrence stats; original vs quantized separate table')
add(source_id='SRC_P4A_P361_TABLE', phase='Phase4A', build_id='p36-joint-590ef4d17082', scope='Phase361 A/F physical rows reused in Gate3 comparison', **{'sim/physical': 'physical'},
    case='sample', **{'E/P/C': 'A/F'}, profile='normal+stress', input_hash='',
    relative_source_path='evidence/phase361/metrics361.csv', status='physical_reference',
    notes='Exp mode physical rows sourced from Phase361 A/F same OOC 10ns condition')
add(source_id='SRC_P4A_SUMMARY', phase='Phase4A', build_id='', scope='summary4a tables', **{'sim/physical': 'sim'}, case='sample+152',
    **{'E/P/C': 'REF'}, profile='normal', input_hash='', relative_source_path='evidence/phase4a/summary4a.csv', status='reference', notes='Phase4A summary reference')
add(source_id='SRC_P4A_SYNTH', phase='Phase4A', build_id='', scope='Phase4A synthesis summary', **{'sim/physical': 'physical'}, case='sample',
    **{'E/P/C': 'REF'}, profile='normal', input_hash='', relative_source_path='evidence/phase4a/synth4a.csv', status='reference', notes='Phase4A synth summary')
add(source_id='SRC_P4A_WORST', phase='Phase4A', build_id='', scope='worst cases', **{'sim/physical': 'sim'}, case='sample+152',
    **{'E/P/C': 'REF'}, profile='normal', input_hash='', relative_source_path='evidence/phase4a/worst_cases.csv', status='reference', notes='Phase4A counterexamples')

# ---------------- Phase4B
add(source_id='SRC_P4B_SYNTH', phase='Phase4B', build_id='', scope='FP8 floating tile4/tile8 independent synthesis OOC 10ns', **{'sim/physical': 'physical'},
    case='qa4b', **{'E/P/C': 'tile4/tile8_full'}, profile='normal', input_hash='phase4b qa4b vectors see evidence/phase4b',
    relative_source_path='evidence/phase4b/synth.csv', status='measured_independent_floating_reference',
    notes='tile4 LUT2085 FF2898 DSP0 BRAM0 WNS3.864 PASS10ns PE16; tile8_full LUT7998 FF11232 DSP0 BRAM0 WNS1.683 PASS PE64; no DSP floating experiment, NOT fixed-point s4/s8 resource evidence; preserved tools/constraints/clock/scope')
add(source_id='SRC_P4B_SUMMARY', phase='Phase4B', build_id='', scope='FP8 summary/rtl/xsim combos', **{'sim/physical': 'sim+physical'},
    case='qa4b', **{'E/P/C': 'FP8 modes'}, profile='normal', input_hash='',
    relative_source_path='evidence/phase4b/summary4b.json', status='reference', notes='Phase4B independent FP8 experiment summary')

# ---------------- Phase4C
add(source_id='SRC_P4C_PHYS', phase='Phase4C', build_id='', scope='k_mid_pre/k_direct4 physical OOC 10ns', **{'sim/physical': 'physical'},
    case='K preprocessing', **{'E/P/C': 'mid/direct'}, profile='normal', input_hash='',
    relative_source_path='evidence/phase4c/physical4c.csv', status='measured_original_phase4c_reference',
    notes='k_mid_pre LUT2264 FF1332 BRAM36 1 DSP0 WNS+0.399 TNS0 setup0/2850 WHS+0.056; k_direct4 LUT207 FF114 BRAM0 DSP0 WNS+4.317 WHS+0.144; both route complete errors0 DRC blocking0; switch mid vs direct only accuracy vs cost, no chip benefit claim')
add(source_id='SRC_P4C_SUMMARY', phase='Phase4C', build_id='', scope='4C summary/groups/counterexamples', **{'sim/physical': 'sim+physical'},
    case='200 all + stress96', **{'E/P/C': 'mid/direct/first/U8/Switch'}, profile='all/stress', input_hash='4c_closeout/source_inputs/digests.json',
    relative_source_path='evidence/phase4c/summary4c.json', status='original_frozen_summary',
    notes='200 mean MAE direct0.957179 mid0.703906 U8 0.412331; stress96 direct3.179113 mid2.893133 Switch stress mid2.179581 slightly worse direct2.165353; max abs error increases; not chip benefit')
add(source_id='SRC_P4C_CASES_ALL', phase='Phase4C', build_id='', scope='per-case software 4C result table 1776 rows (200 all +96 stress x6 configs)', **{'sim/physical': 'sim'},
    case='200 all fresh_wide+stress96', **{'E/P/C': 'E4-direct,E4-mid,E4-first,U8,Switch-direct,Switch-mid'}, profile='all/stress',
    input_hash='same as original 4C summary inputs', relative_source_path='evidence/phase4c/cases_all.csv', status='copied_compact_original_result',
    notes='compact per-case MAE/max_abs source for figure2 distributions; original 4C outputs not modified')
add(source_id='SRC_P4C_GROUPS', phase='Phase4C', build_id='', scope='grouped software results', **{'sim/physical': 'sim'}, case='200/96', **{'E/P/C': 'all'},
    profile='all/stress', input_hash='', relative_source_path='evidence/phase4c/summary_groups.csv', status='reference', notes='group averages')
add(source_id='SRC_P4C_COUNTEREX', phase='Phase4C', build_id='', scope='counterexamples', **{'sim/physical': 'sim'}, case='200/96', **{'E/P/C': 'all'},
    profile='all/stress', input_hash='', relative_source_path='evidence/phase4c/counterexamples.json', status='reference', notes='winner flip and distortion examples')
add(source_id='SRC4C_CASES', phase='Phase4C', build_id='', scope='software 200-case matrix rows and per-case data', **{'sim/physical': 'sim'},
    case='200 all fresh_wide/stress', **{'E/P/C': 'ref,E4-direct,E4-mid,E4-first,U8,Switch'}, profile='all/stress',
    input_hash='codes sha fdfe87a9a0f0ec763d6195de9bcde215c3f3c286515bf0c59e1a42bf723896c0; mid sha 0f0cb830925904a59314af002d4ed45020772fed0c26f12a0c5276493afd54a3; model sha 4892065139f3d1701f797a1db18d4089741834502b7d2a1ec0ddc52d82e154c3',
    relative_source_path='4c_closeout/source_inputs/cases.csv', status='copied_original_input_evidence',
    notes='compact originals extracted from frozen Phase4C archive; row diagnostics generated from qkv.npy/codes.npy/original rows')
add(source_id='SRC_P4C_CORRECTED_DOCS', phase='Phase4C', build_id='', scope='corrected 4C report wording for fresh_wide_04 row7 and derived explanations', **{'sim/physical': 'sim+physical'},
    case='fresh_wide_04 row7 zero-based', **{'E/P/C': 'E4-direct/E4-mid/Vref'}, profile='all', input_hash='',
    relative_source_path='4c_closeout/corrected_docs/README.md', status='corrected_phase5_closeout_not_original_archive',
    notes='original Phase4C archive untouched; corrected README+software_report attribution: fresh_wide_04 row7 keeps winner but QK quantization distorts weights; true flip comparison fresh_wide_02 row9; full quantized row MAE both FP8 paths8.956466, V fixed raw8.336705')
add(source_id='SRC_P4C_CLOSEOUT', phase='Phase5', build_id='', scope='clean reverify of original 4C package from fresh extraction', **{'sim/physical': 'sim'},
    case='joint_1 + software200', **{'E/P/C': 'mid/direct'}, profile='all', input_hash='original 4C manifest SHA d64fed08f9b280c752090fd669ec4e03804d6459f204471ba58716cd0367efcf',
    relative_source_path='4c_closeout/reverify_evidence/reverify_result.json', status='PASS_clean_reverify',
    notes='original archive extracted fresh short path C:/fa5_4c_orig; manifest 317/317 ok; original lacking runs/reverify/reverify_result.json saved; clean reverify stdout/rc real; 512 K encodings+256 score detail compare0 mismatch; original package check in 4c_closeout/original_package_check.json')
add(source_id='SRC_P4C_DETAIL', phase='Phase5', build_id='', scope='independent 512K+256score detail compare', **{'sim/physical': 'sim'},
    case='joint_1 first frame', **{'E/P/C': 'mid->tile4'}, profile='all', input_hash='', relative_source_path='4c_closeout/4c_detail_compare.json',
    status='PASS', notes='K encodings512 mismatch0; tile scores256 mismatch0; raw bytes512B; mid_npy sha0abe30...')
add(source_id='SRC_P4C_ORIG_PACKAGE', phase='Phase4C', build_id='', scope='original ZIP check', **{'sim/physical': 'archive'},
    case='all', **{'E/P/C': ''}, profile='', input_hash='', relative_source_path='4c_closeout/original_package_check.json',
    status='frozen_original_untouched', notes='318 entries, 3787857 bytes, uncompressed12985924, manifest317 lines SHA d64fed...; lacks runs/reverify/reverify_result.json')

# ---------------- Phase5 RTL excerpts
add(source_id='SRC_P36_RTL_EXCERPTS', phase='Phase5', build_id='p36-joint-590ef4d17082', scope='compact frozen RTL excerpts for widths/storage/traversal',
    **{'sim/physical': 'source'}, case='V4-RH', **{'E/P/C': 'E0/E1'}, profile='', input_hash='',
    relative_source_path='evidence/rtl_excerpts/SOURCE.txt', status='copied_source_excerpts_with_hashes',
    notes='from original frozen phase36 RTL: opt_sm.v,p_cache.v,p3_backend_sched.v,systolic_array.v,p3_inverse_dual.v,tb_p35_full.sv; no RTL modified; excerpts in evidence/rtl_excerpts/')
add(source_id='SRC_P5_TRACE_BASE', phase='Phase5', build_id='p36-joint-590ef4d17082', scope='baseline E0 P1C1 normal raw trace parse result',
    **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': 'E0/P1/C1'}, profile='normal', input_hash=SAMPLE_INPUT_HASH,
    relative_source_path='evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/cycles.csv', status='PASS_parsed_and_verified',
    notes='1059 cycles; 384 bus beats=320R+64W; 6144B; array_busy696; input handshakes256; row handshakes160; ev_qk32/ev_sm32/ev_pv128; partition four cells sum1059')
add(source_id='SRC_P5_TRACE_BASE_P1C1', phase='Phase5', build_id='p36-joint-590ef4d17082', scope='baseline E0 P1C1 normal+stress raw trace parse',
    **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': 'E0/P1/C1'}, profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
    relative_source_path='evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/summary.txt', status='PASS_parsed_and_verified',
    notes='existing phase36 diff-pair cand trace; normal1059 stress1233; physical bus same beats; stress injection events recorded')
add(source_id='SRC_TRACE_BASE_E0P1C1_NORMAL', phase='Phase5', build_id='p36-joint-590ef4d17082', scope='model calibration baseline trace files',
    **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': 'E0/P1/C1'}, profile='normal', input_hash=SAMPLE_INPUT_HASH,
    relative_source_path='evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/bus_trace.csv', status='PASS_measured_trace',
    notes='ONLY model calibration set; trace-derived service durations in model/events_params.csv; existing evidence not rerun')
add(source_id='SRC_TRACE_EXIST_E0E1_P1C1_NORMAL_STRESS', phase='Phase5', build_id='p36-joint-590ef4d17082',
    scope='existing four E0/E1 P1C1 normal/stress traces from phase36 diff pairs', **{'sim/physical': 'sim'}, case='sample',
    **{'E/P/C': 'E0/E1 P1/C1'}, profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
    relative_source_path='evidence/traces/existing/V4-RH_icarus_sample_e1p1c1_stress/cycles.csv', status='PASS_existing_traces_not_rerun',
    notes='existing traces copied; no rerun of existing combos; per-run references P5_TRACE_V4-RH_e0p1c1_normal/stress and e1p1c1 normal/stress')
add(source_id='SRC_P5_TRACE_SUPPLEMENTAL', phase='Phase5', build_id='p36-joint-590ef4d17082', scope='12 missing P/C supplemental Icarus traces same V4-RH project/TB/input',
    **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': 'E0/E1 P/C missing combos'}, profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
    relative_source_path='results/trace_parse_summary.json', status='PASS_all12_matrix_cycles_and_golden512_match',
    notes='12 supplemental traces only for previously missing P/C observations; independent comparison same-mode Golden512 and phase36_matrix cycles; first mismatch none; no new RTL/synthesis')
# one source row per trace run for P5_TRACE_<run_id>
summ = json.load(open(os.path.join(ROOT, 'results', 'trace_parse_summary.json'), encoding='utf-8'))
for run_id, info in summ['runs'].items():
    # run_id format V4-RH_e0p1c1_normal
    _, e_pc, profile = run_id.split('_')
    exp_i = int(e_pc[1]); p_i = int(e_pc[3]); c_i = int(e_pc[5])
    if info['origin'] == 'phase36_existing_diff_pair':
        rel = f'evidence/traces/existing/V4-RH_icarus_sample_e{exp_i}p{p_i}c{c_i}_{profile}/cycles.csv'
    else:
        rel = f'evidence/traces/supp/V4-RH_e{exp_i}p{p_i}c{c_i}_{profile}/build/cycles.csv'
    add(source_id=f'P5_TRACE_{run_id}', phase='Phase5', build_id='p36-joint-590ef4d17082', scope=f"per-cycle trace run {run_id}",
        **{'sim/physical': 'sim'}, case='sample', **{'E/P/C': f'E{exp_i}/P{p_i}/C{c_i}'}, profile=profile,
        input_hash=SAMPLE_INPUT_HASH, relative_source_path=rel, status='PASS_parse_verified',
        notes=f"origin={info['origin']}; T={info['T']}; bus={info['bus_beats']} ({info['read']}R+{info['write']}W); array_busy={info['array_busy']}; input_hs={info['input_hs']}; partition_ok={info['partition_ok']}; matrix_cycles_ok={info['matrix_cycles_ok']}; Golden512 output checked in run_result/supp logs")

# ---------------- Phase5 model/source IDs used in result tables
for sid, rel, note in [
    ('MODEL_SCHED_EVENTS_P5', 'scripts/phase5/build_gate4.py', 'derived schedule events builder from model_scheduler output and calibrated params; no RTL'),
    ('SRC_P5_MODEL_ARR_S4', 'scripts/phase5/model_scheduler.py', 'explicit proxy formula s4 fixed-point model; service QK168/PV72; DSP16+16=32<=90; NOT measured RTL; fixed-point s4 measurement N/A'),
    ('SRC_P5_MODEL_ARR_S16', 'scripts/phase5/model_scheduler.py', 'explicit fixed-block s16 active8x8 proxy; DSP256+16=272>device90 -> infeasible same mapping; no fabricated time'),
    ('SRC_P5_MODEL_SCHED_P5', 'scripts/phase5/model_scheduler.py', 'single deterministic discrete-event model; service durations from E0P1C1 normal + RTL/trace-verified P/C trigger rules; strict serial theoretical control; 18 rows x s/policy/M'),
    ('SRC_P5_MODEL_SCHED_INFEASIBLE', 'scripts/phase5/model_scheduler.py', 's16 rows infeasible skeleton constraint DSP272>90; blank model time'),
    ('SRC_P5_MODEL_TRAVERSAL', 'scripts/phase5/build_gate4.py', 'analytical Q-priority vs K-priority traversal traffic; extra 1Q core numerical U/D1/m0 = 9408bit (1176B) + valid/tag/control/mux/port overhead (1400B U+hist and 1796B full-slice are specific duplication estimates, not strict lower bounds); no RTL change; not claimed better'),
    ('SRC_P5_MODEL_SOFTMAX_REUSE', 'scripts/phase5/softmax_reuse_analysis.py', 'A1 P*1 and A2 theoretical softmax reuse; analytical only; no RTL/simulation/synthesis'),
    ('MODEL_SOFTMAX_REUSE_V1', 'results/softmax_reuse_model.csv', 'softmax reuse model ID used in p_checks/reuse tables; A0 measured baseline+A1/A2 analytical'),
    ('MODEL_TRAVERSAL_K_PRIORITY', 'results/traversal_traffic.csv', 'K-priority analytical control model ID'),
]:
    add(source_id=sid, phase='Phase5', build_id='', scope='Phase5 derived model/source', **{'sim/physical': 'model'},
        case='fixed shape N16 d32 UQ8.8', **{'E/P/C': 'baseline/sensitivity'}, profile='normal+stress', input_hash=SAMPLE_INPUT_HASH,
        relative_source_path=rel, status='model_evidence_pointer',
        notes=note + '; classification model_derived/theoretical clearly separated from measured')
for sid, rel, note in [
    ('SRC_P5_FIGURE_DATA', 'results/figure_data.csv', 'per-panel plotted data derived from final result CSVs; regenerated and compared by verifier'),
    ('SRC_P5_ACCEPTANCE_REPORT', 'reports/acceptance_status.csv', 'Phase5 gate/item acceptance status with explicit PASS/PARTIAL/BLOCKED and evidence pointers'),
    ('SRC_P5_VERIFIER', 'scripts/phase5/verify_phase5.py', 'independent read-only G0..G6 verifier with fresh trace parser/model/diagnostics/figure recompute'),
    ('SRC_P5_NEGATIVE_TESTS', 'scripts/phase5/negative_tests.py', 'mutated-copy negative tests for bus beat/SM score/4C score/event double occupancy/CSV number/manifest'),
    ('SRC_P5_ROOT_ENTRY', 'run_phase5.py', 'Phase5 root entry calling read-only verifier; optional external logs only'),
]:
    add(source_id=sid, phase='Phase5', build_id='', scope='Phase5 final package report/verification artifact',
        **{'sim/physical': 'verification'}, case='all', **{'E/P/C': ''}, profile='',
        input_hash='', relative_source_path=rel, status='generated_final_phase5_artifact', notes=note)


with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
    w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator='\n')
    w.writeheader()
    for r in rows:
        w.writerow(r)
print('ledger rows', len(rows), '->', OUT)
missing = [r['source_id'] for r in rows if r['source_sha256'] == 'MISSING']
print('missing files', missing)
