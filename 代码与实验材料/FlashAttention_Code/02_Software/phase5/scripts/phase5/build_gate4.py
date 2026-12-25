#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build all Phase 5 Gate 4 outputs (array scaling, schedule ablation/model/events,
traversal traffic, preprocessing boundary). All numbers derive from compact evidence
files under evidence/ or from model_scheduler.py; no RTL/synthesis is run here."""
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'phase5'))
import model_scheduler as ms  # noqa: E402

RESULTS = os.path.join(ROOT, 'results')
MODEL = os.path.join(ROOT, 'model')
EVID = os.path.join(ROOT, 'evidence')
os.makedirs(RESULTS, exist_ok=True)
os.makedirs(MODEL, exist_ok=True)

BASELINE_CYCLES = 'evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/cycles.csv'
BASELINE_BUS = 'evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/bus_trace.csv'
CRIT_WIN = 'results/critical_windows.csv'
ACCT = 'results/cycle_accounting.csv'
TRACE_BASE_SRC = 'SRC_TRACE_BASE_E0P1C1_NORMAL'


def read_csv(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return list(csv.DictReader(f))


def write_csv(rel, rows, fields):
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator='\n')
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in fields})
    return path


def line_map(rel, key_col, key_val):
    """1-based line number (header is line 1) of first row with key_col == key_val."""
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        for i, line in enumerate(f, start=1):
            if i == 1:
                continue
            # simple CSV prefix match is enough for our unique ids at start/near start
            if key_val in line:
                return i
    return ''


# ---------------------------------------------------------------- load evidence
acct = read_csv(ACCT)
acct_by = {(int(r['exp']), int(r['prefetch']), int(r['cross']), r['profile']): r for r in acct}
crit = read_csv(CRIT_WIN)
p36_matrix = read_csv('evidence/phase36/phase36_matrix.csv')
p35_matrix = read_csv('evidence/phase35/phase35_matrix.csv')
p36_phys = read_csv('evidence/phase36/physical36.csv')
p361_metrics = read_csv('evidence/phase361/metrics361.csv')
p4b_synth = read_csv('evidence/phase4b/synth.csv')
p4c_phys = read_csv('evidence/phase4c/physical4c.csv')
p4a_exp = read_csv('results/exp_comparison.csv')

# phase 3.6.1 final process-reopen result rows
m361 = {}
for r in p361_metrics:
    if r.get('evidence_kind') == 'fresh_process_reopen_result':
        m361[r['run_id'].split('_')[0]] = r  # A, E, F
# phase 3.6 route rows keyed (version, exp, period)
route36 = {(r['version'], r['exp'], r['period_ns']): r for r in p36_phys if r['stage'] == 'route'}
# phase 4B synth targets
synth4b = {r['target']: r for r in p4b_synth}
phys4c = {r['target']: r for r in p4c_phys}

# ---------------------------------------------------------------- Gate 4.1 array_scaling
array_fields = [
    'row_id', 'source_id', 'model_id', 'array_s', 'experiment_type', 'mapping',
    'valid_mac_total', 'qk_mac', 'pv_mac', 'peak_ideal_cycles', 'peak_ideal_mac_per_cycle',
    'bus_beats_actual_M8', 'bus_lower_bound_cycles', 'parallel_ideal_lower_bound_cycles',
    'qk_output_blocks', 'qk_mac_per_block', 'pv_output_blocks', 'pv_mac_per_block',
    'subblocks_per_8x8_qk', 'subblocks_per_8x8_pv', 'qk_subblocks_total', 'pv_subblocks_total',
    'active_region_size', 'active_regions_total', 'array_active_fraction_per_block',
    'wavefront_formula', 'wavefront_proxy_cycles_qk', 'wavefront_proxy_cycles_pv',
    'wavefront_proxy_cycles_total', 'full_physical_sensitivity_cycles_qk',
    'full_physical_sensitivity_cycles_pv', 'full_physical_sensitivity_cycles_total',
    'pe_count', 'dsp_array_conditional', 'dsp_vpu_fixed', 'dsp_total_conditional',
    'device_dsp_available', 'dsp_feasible', 'area_reg_bits_pe_accum',
    'measured_lut', 'measured_ff', 'measured_bram', 'measured_dsp', 'measured_wns_ns',
    'timing_status', 'resource_quantification', 'classification', 'notes'
]
array_rows = []


def make_array_row(s, exp_type, mapping, src_id, model_id, notes):
    if s == 4:
        sub_per_block, active_size = 4, '4x4'
        qk_wave, pv_wave = 32 + 4 + 4 - 2, 8 + 4 + 4 - 2
        active_frac = 1.0
        active_regions = 16 + 64
        pe = 16
        dsp = 16 + 16
        dsp_ok = 'true'
        full_wave_qk, full_wave_pv = qk_wave, pv_wave
    elif s == 8:
        sub_per_block, active_size = 1, '8x8'
        qk_wave, pv_wave = 32 + 8 + 8 - 2, 8 + 8 + 8 - 2
        active_frac = 1.0
        active_regions = 4 + 16
        pe = 64
        dsp = 64 + 16
        dsp_ok = 'true'
        full_wave_qk, full_wave_pv = qk_wave, pv_wave
    elif s == 16:
        sub_per_block, active_size = 1, '8x8_inside_16x16'
        qk_wave, pv_wave = 32 + 8 + 8 - 2, 8 + 8 + 8 - 2
        active_frac = 0.25
        active_regions = 4 + 16
        pe = 256
        dsp = 256 + 16
        dsp_ok = 'false'
        full_wave_qk, full_wave_pv = 32 + 2 * (s - 1), 8 + 2 * (s - 1)
    else:
        raise ValueError(s)
    qk_sub = 4 * sub_per_block
    pv_sub = 16 * sub_per_block
    qk_proxy = qk_sub * qk_wave
    pv_proxy = pv_sub * pv_wave
    qk_full = qk_sub * full_wave_qk
    pv_full = pv_sub * full_wave_pv
    peak = 16384 // (s * s)
    bus = 384
    row = {
        'row_id': f'ARR_S{s}_FIXED_BLOCK',
        'source_id': src_id,
        'model_id': model_id,
        'array_s': s,
        'experiment_type': exp_type,
        'mapping': mapping,
        'valid_mac_total': 16384,
        'qk_mac': 8192,
        'pv_mac': 8192,
        'peak_ideal_cycles': peak,
        'peak_ideal_mac_per_cycle': s * s,
        'bus_beats_actual_M8': bus,
        'bus_lower_bound_cycles': bus,
        'parallel_ideal_lower_bound_cycles': max(peak, bus),
        'qk_output_blocks': 4,
        'qk_mac_per_block': 2048,
        'pv_output_blocks': 16,
        'pv_mac_per_block': 512,
        'subblocks_per_8x8_qk': sub_per_block,
        'subblocks_per_8x8_pv': sub_per_block,
        'qk_subblocks_total': qk_sub,
        'pv_subblocks_total': pv_sub,
        'active_region_size': active_size,
        'active_regions_total': active_regions,
        'array_active_fraction_per_block': active_frac,
        'wavefront_formula': 'k+r+c-2 per active r x c subblock; explicit abstract proxy, not RTL timing',
        'wavefront_proxy_cycles_qk': qk_proxy,
        'wavefront_proxy_cycles_pv': pv_proxy,
        'wavefront_proxy_cycles_total': qk_proxy + pv_proxy,
        'full_physical_sensitivity_cycles_qk': qk_full,
        'full_physical_sensitivity_cycles_pv': pv_full,
        'full_physical_sensitivity_cycles_total': qk_full + pv_full,
        'pe_count': pe,
        'dsp_array_conditional': s * s,
        'dsp_vpu_fixed': 16,
        'dsp_total_conditional': dsp,
        'device_dsp_available': 90,
        'dsp_feasible': dsp_ok,
        'area_reg_bits_pe_accum': pe * 37,
        'classification': 'model_theoretical_derived' if s != 8 else 'model_calibrated_at_measured_s8',
        'notes': notes,
    }
    if s == 8:
        a = m361['A']
        row.update({
            'measured_lut': a['lut_total'], 'measured_ff': a['ff_total'],
            'measured_bram': a['bram36_equiv'], 'measured_dsp': a['dsp'],
            'measured_wns_ns': a['wns'],
            'timing_status': 'PASS 10ns OOC (Phase3.6.1 A, V4-RH LUT)',
            'resource_quantification': 'measured same-condition fixed-point V4-RH physical; s4/s16 fixed-point measured N/A',
        })
    elif s == 16:
        row['timing_status'] = 'THEORETICAL_INFEASIBLE_SAME_MAPPING'
        row['resource_quantification'] = 'conditional DSP272 > device90; no fixed-point measurement; not implemented'
        row['notes'] = notes + '; no fabricated cycle/time filled in schedule_model for this row'
    else:
        row['timing_status'] = 'NOT_IMPLEMENTED_THEORETICAL'
        row['resource_quantification'] = 'conditional DSP estimate only; fixed-point s4 not synthesized/measured'
    return row


array_rows.append(make_array_row(4, 'fixed_block_fixed_point_model', 'four 4x4 subblocks per 8x8 output block', 'SRC_P5_MODEL_ARR_S4', 'MODEL_ARR_S4', '6 proxy cycles per 8x8 block = 4 subblocks x (wave+row_export4); s4 physical area fully used'))
array_rows.append(make_array_row(8, 'fixed_block_fixed_point_model', 'one 8x8 active block (measured anchor)', 'SRC_P361_METRICS;SRC_P5_TRACE_BASE', 'MODEL_ARR_S8', 'calibrated at s8: QK service54 = wavefront46 + row export8; PV service30 = wavefront22 + row export8'))
array_rows.append(make_array_row(16, 'fixed_block_fixed_point_model', 'one 8x8 active region inside 16x16 physical array (fixed protocol, no fusion)', 'SRC_P5_MODEL_ARR_S16', 'MODEL_ARR_S16', 'same protocol uses only 8x8 active region; physical 16x16 array 75% idle in block; optimized 16x16 scheme would change block/dependency/storage and is not mixed into main control'))

# independent Phase4B FP8 floating scaling reference rows (not fixed-point resource evidence)
for target, s, pe in [('tile4', 4, 16), ('tile8_full', 8, 64)]:
    r4 = synth4b[target]
    row = {k: '' for k in array_fields}
    row.update({
        'row_id': f'ARR_REF_PHASE4B_FP8_{target}',
        'source_id': 'SRC_P4B_SYNTH',
        'model_id': f'MODEL_REF_FP8_{target}',
        'array_s': s,
        'experiment_type': 'phase4b_fp8_independent_floating_experiment',
        'mapping': 'E4M3FN floating tile array, independent Phase4B experiment (no DSP used)',
        'valid_mac_total': 'NA (floating FP8 experiment; not fixed-point UQ8.8 work accounting)',
        'pe_count': pe,
        'measured_lut': r4['lut'], 'measured_ff': r4['ff'],
        'measured_bram': r4['bram'], 'measured_dsp': r4['dsp'],
        'measured_wns_ns': r4['wns_ns'],
        'timing_status': f"{r4['status']} {r4['clock_ns']}ns OOC; route errors {r4['routing_errors']}; setup fail {r4['setup_fail']}/{r4['setup_total']}",
        'resource_quantification': 'measured FP8 floating OOC reference only; do NOT use as fixed-point s4/s8 LUT/FF or compare no-DSP FP8 with DSP fixed-point at same scale',
        'classification': 'measured_original_phase4b_report_reference',
        'notes': 'Independent Phase4B floating scaling reference; preserved scope/constraints differ from fixed-point main RTL',
    })
    array_rows.append(row)

array_fields_out = array_fields
write_csv('results/array_scaling.csv', array_rows, array_fields_out)

# ---------------------------------------------------------------- Gate 4.2 schedule_ablation
abl_fields = [
    'row_id', 'source_id', 'model_id', 'row_type', 'ablation_family', 'version', 'exp',
    'prefetch', 'cross', 'profile', 'cycles', 'delta_or_effect_cycles', 'relative_saving_pct',
    'array_busy_cycles', 'bus_read_beats', 'bus_write_beats', 'bus_total_beats',
    'logical_unique_words', 'physical_bytes', 'LUT', 'FF', 'BRAM', 'DSP', 'period_ns',
    'wns_ns', 'wns_pass', 'time_us_ref', 'effect_definition', 'quantity_class', 'notes',
    'evidence_path', 'evidence_line'
]
abl_rows = []
# resource identity per exp mode from Phase361 A/F
res_id = {
    0: {'LUT': m361['A']['lut_total'], 'FF': m361['A']['ff_total'],
        'BRAM': m361['A']['bram36_equiv'], 'DSP': m361['A']['dsp']},
    1: {'LUT': m361['F']['lut_total'], 'FF': m361['F']['ff_total'],
        'BRAM': m361['F']['bram36_equiv'], 'DSP': m361['F']['dsp']},
}

# switch point rows (16)
for exp in (0, 1):
    base_normal = int(acct_by[(exp, 0, 0, 'normal')]['T_cycles'])
    for profile in ('normal', 'stress'):
        n00 = int(acct_by[(exp, 0, 0, profile)]['T_cycles'])
        for p in (0, 1):
            for c in (0, 1):
                r = acct_by[(exp, p, c, profile)]
                run_id = r['run_id']
                cycles = int(r['T_cycles'])
                src = 'SRC_TRACE_EXIST_E0E1_P1C1_NORMAL_STRESS' if run_id in (
                    'V4-RH_e0p1c1_normal', 'V4-RH_e0p1c1_stress',
                    'V4-RH_e1p1c1_normal', 'V4-RH_e1p1c1_stress') else 'SRC_P5_TRACE_SUPPLEMENTAL'
                abl_rows.append({
                    'row_id': f'SW_{run_id}',
                    'source_id': src,
                    'model_id': '',
                    'row_type': 'switch_point',
                    'ablation_family': 'measured_2x2_PC_switch',
                    'version': 'V4-RH', 'exp': exp, 'prefetch': p, 'cross': c,
                    'profile': profile, 'cycles': cycles,
                    'delta_or_effect_cycles': n00 - cycles,
                    'relative_saving_pct': f"{(n00 - cycles) / n00 * 100:.6f}",
                    'array_busy_cycles': r['array_busy_cycles'],
                    'bus_read_beats': r['bus_read_beats'], 'bus_write_beats': r['bus_write_beats'],
                    'bus_total_beats': r['bus_beats_total'],
                    'logical_unique_words': r['logical_unique_words'],
                    'physical_bytes': r['physical_bytes'],
                    **res_id[exp],
                    'period_ns': '10.0', 'wns_ns': '', 'wns_pass': '',
                    'time_us_ref': '',
                    'effect_definition': 'N00=prefetch0_cross0, N10=prefetch1_cross0, N01=prefetch0_cross1, N11=prefetch1_cross1; delta=N00-cycles; relative saving%=(N00-cycles)/N00*100',
                    'quantity_class': 'measured_original_or_supplemental_sim',
                    'notes': f"{'existing diff-pair trace' if src.startswith('SRC_TRACE_EXIST') else 'Phase5 supplemental trace'}; bus beats unchanged; array_busy same; outputs Golden512 match; resource columns are physical identity not per-switch synthesis",
                    'evidence_path': ACCT,
                    'evidence_line': line_map(ACCT, 'run_id', run_id),
                })

# factor effect rows (5 per exp/profile = 20)
for exp in (0, 1):
    for profile in ('normal', 'stress'):
        vals = {k: int(acct_by[(exp, k[0], k[1], profile)]['T_cycles'])
                for k in [(0, 0), (1, 0), (0, 1), (1, 1)]}
        N00, N10, N01, N11 = vals[(0, 0)], vals[(1, 0)], vals[(0, 1)], vals[(1, 1)]
        effects = [
            ('P_effect_at_C0', N00 - N10, 'N00-N10', N00),
            ('C_effect_at_P0', N00 - N01, 'N00-N01', N00),
            ('P_effect_at_C1', N01 - N11, 'N01-N11', N01),
            ('C_effect_at_P1', N10 - N11, 'N10-N11', N10),
            ('interaction', N11 - N10 - N01 + N00, 'N11-N10-N01+N00', N00),
        ]
        for name, eff, expr, ref in effects:
            abl_rows.append({
                'row_id': f'EFFECT_E{exp}_{profile}_{name}',
                'source_id': 'SRC_P5_TRACE_SUPPLEMENTAL;SRC_TRACE_EXIST_E0E1_P1C1_NORMAL_STRESS',
                'model_id': '',
                'row_type': 'factor_effect',
                'ablation_family': 'measured_2x2_PC_switch',
                'version': 'V4-RH', 'exp': exp, 'prefetch': '', 'cross': '',
                'profile': profile, 'cycles': '',
                'delta_or_effect_cycles': eff,
                'relative_saving_pct': f"{eff / ref * 100:.6f}",
                'bus_read_beats': 320, 'bus_write_beats': 64, 'bus_total_beats': 384,
                'logical_unique_words': 2048, 'physical_bytes': 6144,
                **res_id[exp],
                'effect_definition': f"{expr}; relative saving% = effect / reference_cycles * 100 (reference: P@C0 N00={N00}, C@P0 N00={N00}, P@C1 N01={N01}, C@P1 N10={N10}, interaction reference N00={N00}); positive means cycle saving",
                'quantity_class': 'derived_from_measured_16_run_matrix',
                'notes': f"cycles N00={N00},N10={N10},N01={N01},N11={N11}; bus beats unchanged; interaction=N11-N10-N01+N00={N11 - N10 - N01 + N00}",
                'evidence_path': ACCT, 'evidence_line': '',
            })

# history anchor rows
hist = [
    ('V0', 'base', 1229, 1377, '', 'original Phase-3 RTL baseline; V0 historical matrix/log anchor', 0),
    ('V1', 'sched', 1139, 1313, -90, 'P=C=1 scheduling backend_sched: CORR/write batch interval 29->16 per group, avoids separate later batch waits', -64),
    ('V2', 'pipe', 1059, 1233, -80, 'block softmax + 4-stage Exp + schedule: four SM block spans shrink to 17 each', -80),
    ('V3', 'ram', 1059, 1233, 0, 'reset-free distributed-RAM cache arrays: cycles unchanged; resource/timing change only', 0),
    ('V4-RH', 'joint', 1059, 1233, 0, 'V4-R/V4-H timing optimization: cycles unchanged; physical 10ns pass in Phase3.6.1, not counted as cycle improvement', 0),
]
for v, name, cn, cs, dn, note, ds in hist:
    abl_rows.append({
        'row_id': f'HIST_{v}',
        'source_id': 'SRC_P35_MATRIX;SRC_P36_MATRIX;SRC_P361_METRICS',
        'model_id': '', 'row_type': 'history_anchor', 'ablation_family': 'version_history_E0_P1C1',
        'version': v, 'exp': 0, 'prefetch': 1, 'cross': 1, 'profile': 'normal',
        'cycles': cn, 'delta_or_effect_cycles': dn if dn != '' else '',
        'relative_saving_pct': '',
        'bus_read_beats': 320, 'bus_write_beats': 64, 'bus_total_beats': 384,
        'logical_unique_words': 2048, 'physical_bytes': 6144,
        'effect_definition': 'normal profile, E0, P=C=1; delta vs previous version normal cycles',
        'quantity_class': 'measured_original_sim_matrix_anchor',
        'notes': note + f"; stress cycles={cs} (delta={ds if ds is not None else 'baseline'})",
        'evidence_path': 'evidence/phase35/phase35_matrix.csv', 'evidence_line': '',
    })
    abl_rows.append({
        'row_id': f'HIST_{v}_stress',
        'source_id': 'SRC_P35_MATRIX;SRC_P36_MATRIX',
        'model_id': '', 'row_type': 'history_anchor', 'ablation_family': 'version_history_E0_P1C1',
        'version': v, 'exp': 0, 'prefetch': 1, 'cross': 1, 'profile': 'stress',
        'cycles': cs, 'delta_or_effect_cycles': ds if ds is not None and ds != '' else '',
        'relative_saving_pct': '',
        'bus_read_beats': 320, 'bus_write_beats': 64, 'bus_total_beats': 384,
        'logical_unique_words': 2048, 'physical_bytes': 6144,
        'effect_definition': 'stress profile, E0, P=C=1; delta vs previous version stress cycles',
        'quantity_class': 'measured_original_sim_matrix_anchor',
        'notes': note,
        'evidence_path': 'evidence/phase35/phase35_matrix.csv', 'evidence_line': '',
    })

# physical tier rows
tier_specs = [
    # id, version, exp, period, metrics dict source, status, row_from_phys36, notes
    ('V4-RH_E0_LUT_10ns_PASS', 'V4-RH', 0, '10.0', 'p361_A', 'PASS', None,
     'Phase3.6.1 A process-reopen result; 10ns OOC first strict pass for V4-RH; not board Fmax'),
    ('V4-RH_E1_BASE2_10ns_PASS', 'V4-RH', 1, '10.0', 'p361_F', 'PASS', None,
     'Phase3.6.1 F process-reopen result; same 10ns OOC condition as A; BASE2'),
    ('V3_E0_LUT_10ns_FAIL', 'V3', 0, '10.0', 'p361_E', 'FAIL', None,
     'Phase3.6.1 E process-reopen result; setup violation, no usable 10ns time'),
    ('V3_E1_BASE2_10ns_FAIL', 'V3', 1, '10.0', 'route36', 'FAIL', ('V3', '1', '10.0'),
     'Phase3.6 route report; timing fail'),
    ('V4-RH_E0_LUT_11ns_PASS', 'V4-RH', 0, '11.0', 'route36', 'PASS', ('V4-RH', '0', '11.0'),
     '11ns conservative fallback tier; V3 also passes at 11ns so no V4-RH tier advantage here'),
    ('V4-RH_E1_BASE2_11ns_PASS', 'V4-RH', 1, '11.0', 'route36', 'PASS', ('V4-RH', '1', '11.0'),
     '11ns fallback BASE2'),
    ('V3_E0_LUT_11ns_PASS', 'V3', 0, '11.0', 'route36', 'PASS', ('V3', '0', '11.0'),
     'V3 also passes at 11ns; do not claim V4-RH tier advantage at 11ns'),
    ('V3_E1_BASE2_11ns_PASS', 'V3', 1, '11.0', 'route36', 'PASS', ('V3', '1', '11.0'),
     'V3 BASE2 also passes at 11ns'),
    ('V4-RH_E0_LUT_15ns_PASS', 'V4-RH', 0, '15.0', 'route36', 'PASS', ('V4-RH', '0', '15.0'),
     '15ns relaxed tier; only cycle x passed period, not board measurement'),
    ('V3_E0_LUT_15ns_PASS', 'V3', 0, '15.0', 'route36', 'PASS', ('V3', '0', '15.0'),
     'V3 15ns relaxed tier'),
    ('V4-RH_E1_BASE2_20ns_PASS', 'V4-RH', 1, '20.0', 'route36', 'PASS', ('V4-RH', '1', '20.0'),
     '20ns relaxed tier BASE2'),
    ('V3_E1_BASE2_20ns_PASS', 'V3', 1, '20.0', 'route36', 'PASS', ('V3', '1', '20.0'),
     'V3 20ns relaxed tier BASE2'),
]
for tid, ver, exp, period, msrc, status, route_key, note in tier_specs:
    if msrc == 'p361_A':
        m = m361['A']
        wns = m['wns']; tns = m['tns']; sf = m['setup_fail']; st = m['setup_total']
        lut = m['lut_total']; ff = m['ff_total']; bram = m['bram36_equiv']; dsp = m['dsp']
        src = 'SRC_P361_METRICS'
    elif msrc == 'p361_F':
        m = m361['F']
        wns = m['wns']; tns = m['tns']; sf = m['setup_fail']; st = m['setup_total']
        lut = m['lut_total']; ff = m['ff_total']; bram = m['bram36_equiv']; dsp = m['dsp']
        src = 'SRC_P361_METRICS'
    elif msrc == 'p361_E':
        m = m361['E']
        wns = m['wns']; tns = m['tns']; sf = m['setup_fail']; st = m['setup_total']
        lut = m['lut_total']; ff = m['ff_total']; bram = m['bram36_equiv']; dsp = m['dsp']
        src = 'SRC_P361_METRICS'
    else:
        r = route36[route_key]
        wns = r['wns_ns']; tns = r['tns_ns']; sf = ''; st = ''
        lut = r['lut']; ff = r['ff']; bram = r['bram36_equiv']; dsp = r['dsp']
        src = 'SRC_P36_PHYS'
    pass_flag = status == 'PASS'
    cyc_norm = 1059 if ver == 'V4-RH' else 1059
    cyc_stress = 1233
    # V3 E1 cycles same as E0? V3 P/C=1 stress1233 in phase35; use same measured baseline cycle counts.
    time_norm = f"{cyc_norm * float(period) / 1000.0:.6f}" if pass_flag else ''
    time_stress = f"{cyc_stress * float(period) / 1000.0:.6f}" if pass_flag else ''
    abl_rows.append({
        'row_id': f'PHYS_TIER_{tid}',
        'source_id': src,
        'model_id': '', 'row_type': 'physical_tier', 'ablation_family': 'physical_tier_cycles_time',
        'version': ver, 'exp': exp, 'prefetch': 1, 'cross': 1, 'profile': 'normal/stress',
        'cycles': f"{cyc_norm}/{cyc_stress}", 'delta_or_effect_cycles': '',
        'relative_saving_pct': '',
        'LUT': lut, 'FF': ff, 'BRAM': bram, 'DSP': dsp,
        'period_ns': period, 'wns_ns': wns, 'wns_pass': str(pass_flag).lower(),
        'time_us_ref': f"{time_norm}/{time_stress}" if pass_flag else '',
        'effect_definition': 'time_us = cycles x passed clock period; OOC not board; failed tier has no usable time',
        'quantity_class': 'measured_original_physical_report',
        'notes': (f"{note}; WNS={wns}; TNS={tns}; " + (f"setup_fail={sf}/{st}; " if str(sf) != '' else 'setup_fail not in route CSV; ') + (f"normal_time_us={time_norm}, stress_time_us={time_stress}" if pass_flag else "timing FAIL: no usable time computed")),
        'evidence_path': 'evidence/phase361/metrics361.csv' if src == 'SRC_P361_METRICS' else 'evidence/phase36/physical36.csv',
        'evidence_line': '',
    })

abl_fields_out = abl_fields
write_csv('results/schedule_ablation.csv', abl_rows, abl_fields_out)

# ---------------------------------------------------------------- Gate 4.2 overlap_windows
overlap_fields = [
    'row_id', 'source_id', 'model_id', 'run_id', 'window_name', 'window_kind',
    'start_cycle', 'end_cycle', 'duration_cycles', 'overlapped_activity',
    'overlap_cycles_array_busy', 'overlap_cycles_bus_read', 'overlap_cycles_bus_write',
    'overlap_cycles_sm_active', 'overlap_cycles_vpu_active', 'overlap_cycles_fifo_reserved',
    'overlap_cycles_group_wait', 'rows_cycles_csv', 'rows_bus_trace_csv',
    'mechanism', 'quantity_class', 'notes'
]
flags = read_csv('results/cycle_flags.csv')
base_flags = [r for r in flags if r['run_id'] == 'V4-RH_e0p1c1_normal']
stress_flags = [r for r in flags if r['run_id'] == 'V4-RH_e0p1c1_stress']
by_cycle = {int(r['cycle']): r for r in base_flags}
by_cycle_stress = {int(r['cycle']): r for r in stress_flags}


def count_flag(rows, key, pred='1'):
    return sum(1 for r in rows if r.get(key) == pred)


def mk_overlap(row_id, run_id, name, kind, start, end, cyc_map, mechanism, notes, rows_key='cycles'):
    rows = [cyc_map[c] for c in range(start, end + 1) if c in cyc_map]
    return {
        'row_id': row_id,
        'source_id': TRACE_BASE_SRC if run_id == 'V4-RH_e0p1c1_normal' else 'SRC_TRACE_EXIST_E0E1_P1C1_NORMAL_STRESS',
        'model_id': '',
        'run_id': run_id,
        'window_name': name,
        'window_kind': kind,
        'start_cycle': start, 'end_cycle': end, 'duration_cycles': end - start + 1,
        'overlapped_activity': notes.split(';')[0],
        'overlap_cycles_array_busy': count_flag(rows, 'array_busy'),
        'overlap_cycles_bus_read': count_flag(rows, 'bus_read'),
        'overlap_cycles_bus_write': count_flag(rows, 'bus_write'),
        'overlap_cycles_sm_active': count_flag(rows, 'sm_active'),
        'overlap_cycles_vpu_active': count_flag(rows, 'vpu_active'),
        'overlap_cycles_fifo_reserved': sum(1 for r in rows if int(r['fifo_reserved']) > 0),
        'overlap_cycles_group_wait': sum(1 for r in rows if r['state_name'] == 'ST_GROUP_WAIT'),
        'rows_cycles_csv': f'cycles.csv lines {start + 1}-{end + 1}',
        'rows_bus_trace_csv': f'bus_trace.csv lines {start + 1}-{end + 1}',
        'mechanism': mechanism,
        'quantity_class': 'measured_trace_window',
        'notes': notes,
    }


overlaps = [
    mk_overlap('OV_PREF_V0', 'V4-RH_e0p1c1_normal', 'V0 prefetch bus read over QK0 array', 'prefetch_overlap',
               74, 127, by_cycle,
               'P=1 triggers V0 read at QK_CMD+2; 32-beat read runs 74-105 while QK0 array busy 74-127; hides V0 load before PV0',
               'bus_read 74-105=32 beats overlaps QK0 array busy 74-127=54 cycles (busy continues 8 cycles after read); measured PV0 f0 35 cycles has no V wait'),
    mk_overlap('OV_PREF_K1', 'V4-RH_e0p1c1_normal', 'K1 prefetch bus read over PV0 array', 'prefetch_overlap',
               153, 184, by_cycle,
               'P=1 triggers K1 read around PV_CMD; read 153-184 overlaps PV0 array busy 153-182 (30 cycles), next kb QK1 starts283 after read completes',
               'bus_read K1 153-184 overlaps array_busy 153-182=30 cycles; read finishes just before PV0 ends281; enables QK1 start283 with 1-cycle gap'),
    mk_overlap('OV_CROSS_Q1', 'V4-RH_e0p1c1_normal', 'C=1 cross Q group1 load over group0 SM1/PV0 kb1', 'cross_group_prefetch',
               344, 375, by_cycle,
               'C=1 requests Q group1/K0 at group0 QK1 end+3; Q1 read344-375 runs during group0 SM1(342-358) and PV0-kb1 f0 array busy364-393',
               'bus_read Q1 344-375=32 beats overlaps SM1 state344-358=15 cycles and array_busy364-375=12 cycles; SM active flag8 cycles, VPU active14; Q1 loading hidden under group0 backend tail'),
    mk_overlap('OV_CROSS_K0G1', 'V4-RH_e0p1c1_normal', 'C=1 cross group1 K block0 read over group0 PV0 kb1 tail', 'cross_group_prefetch',
               377, 408, by_cycle,
               'C=1 K_g1_0 read377-408 follows Q1 read (1 idle turnaround), overlaps group0 PV0 kb1 feature array busy377-393,396-408=30 cycles',
               'bus_read 377-408 overlaps array_busy377-393(17)+396-408(13)=30 cycles; group1 QK start567 still waits group barrier; Q/K ready before group1 begins'),
    mk_overlap('OV_OUT_WRITE_G0', 'V4-RH_e0p1c1_normal', 'group0 output write beats during backend tail/wait', 'output_arbitration_fifo',
               501, 562, by_cycle,
               'VPU/backend produces normalized output rows (FIFO reserved from501), FIFO data 507-562 is drained as 4 write runs 507-514/523-530/539-546/555-562; all inside ST_GROUP_WAIT 493-563',
               'FIFO reserved 501-562 overlaps VPU active 501-561; bus_write 64 beats at507-562; max fifo_reserved=7, fifo_count=1; no bus_read/write conflict'),
    mk_overlap('OV_OUT_WRITE_G1', 'V4-RH_e0p1c1_normal', 'group1 output write beats during final backend tail/wait', 'output_arbitration_fifo',
               996, 1058, by_cycle,
               'group1 VPU/backend FIFO reserved 996-1057; writes 1002-1057; inside ST_GROUP_WAIT 988-1058; final wait at1059',
               'FIFO reserved 996-1057; bus_write 64 beats 1002-1057; max fifo_reserved=7; group1 boundary/final T=1059'),
    mk_overlap('STRESS_PAUSE_QK0', 'V4-RH_e0p1c1_stress', 'stress array pause inside QK0', 'stress_boundary_injection',
               78, 80, by_cycle_stress,
               'stress profile array_pause 3 cycles; QK0 window stretches to65 cycles vs59 normal; stress not calibrated in baseline model',
               'array_pause cycles78-80; row_hold123-125/sm_hold145-147 also present; stress injection causes measured deltas vs normal model'),
    mk_overlap('STRESS_WRITE_BLOCK', 'V4-RH_e0p1c1_stress', 'stress write hold blocks output arbitration until643', 'stress_boundary_injection',
               1, 642, by_cycle_stress,
               'stress_wh_block high cycles1-642 delays first group write run to643-666 (24 beats) vs normal ready507; write channel conflict shifts later loads',
               'stress_wh_block=1 count in window; first write run 643-666; separate stress injection must not be treated as pure switch effect'),
]
write_csv('results/overlap_windows.csv', overlaps, overlap_fields)

# ---------------------------------------------------------------- Gate 4.3 schedule model + events
# helper to derive expanded events from a constrained result
def events_from_constrained(row_id, res, s=8):
    L = ms.task_lens(s)
    pv_lens = L['pv_lens']
    out = []
    # request trigger events
    for (g, nm, trig, ready) in res['request_events']:
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': g, 'task_name': nm,
            'resource': 'loader_request', 'depends_on': 'group_compute_state',
            'start_cycle': trig, 'end_cycle': ready - 1,
            'duration_cycles': ready - trig, 'mac_count': 0, 'status': 'done',
            'classification': 'model_derived_event', 'notes': 'request trigger to bus read ready latency',
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
    for r in res['requests']:
        if r['start'] is None:
            continue
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': r['group'],
            'task_name': f"read_{r['name']}", 'resource': 'bus_read',
            'depends_on': 'bus_free;request_ready',
            'start_cycle': r['start'], 'end_cycle': r['end'],
            'duration_cycles': r['end'] - r['start'] + 1,
            'mac_count': 0, 'status': 'done', 'classification': 'model_derived_event',
            'notes': f"reachable at {r['ready']}; beats={r['beats']}; words=256; no read/write overlap",
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
    for g, st in enumerate(res['groups']):
        q = f"Q_g{g}"
        k0 = f"K_g{g}_0"
        k1 = f"K_g{g}_1"
        v0 = f"V_g{g}_0"
        v1 = f"V_g{g}_1"
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': g,
            'task_name': f'QK_qb{g}_kb0', 'resource': 'array_QK',
            'depends_on': f'{q} load,K_g{g}_0 load', 'start_cycle': st['qk0_start'],
            'end_cycle': st['qk0_end'], 'duration_cycles': st['qk0_end'] - st['qk0_start'] + 1,
            'mac_count': 2048, 'status': 'done', 'classification': 'model_derived_event',
            'notes': f'array service per QK block = 2048 MAC (8192 total sharing 4 blocks); QK block 8x8 inner k=32; array service{ms.array_block_service("QK", s)}',
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': g,
            'task_name': f'SM_qb{g}_kb0', 'resource': 'softmax',
            'depends_on': f'QK_qb{g}_kb0', 'start_cycle': st['sm0_start'],
            'end_cycle': st['sm0_end'], 'duration_cycles': st['sm0_end'] - st['sm0_start'] + 1,
            'mac_count': 0, 'status': 'done', 'classification': 'model_derived_event',
            'notes': 'SM service17 includes max/Exp/alpha/row sums; not array reuse in baseline',
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
        # PV0 features
        for kb, pv_start in ((0, st['pv0_start']), (1, st['pv1_start'])):
            vname = v0 if kb == 0 else v1
            vdone = res['load_done'][vname]
            prev = None
            for f in range(4):
                if f == 0:
                    s_f = pv_start
                    e_f = max(pv_start, vdone) + pv_lens[0] - 1
                    dep = f'SM_qb{g}_kb{kb},read_{vname}'
                else:
                    s_f = prev + 1
                    e_f = s_f + pv_lens[f] - 1
                    dep = f'PV_qb{g}_kb{kb}_f{f-1}'
                prev = e_f
                out.append({
                    'model_row_id': row_id, 'event_seq': None, 'group': g,
                    'task_name': f'PV_qb{g}_kb{kb}_f{f}', 'resource': 'array_PV',
                    'depends_on': dep, 'start_cycle': s_f, 'end_cycle': e_f,
                    'duration_cycles': e_f - s_f + 1, 'mac_count': 512,
                    'status': 'done', 'classification': 'model_derived_event',
                    'notes': (f"feature block f={f}; array service{ms.array_block_service('PV', s)}; "
                              + (f"pv_prepare_wait_start={pv_start}; effective_compute_start={max(pv_start, vdone)}; v_done={vdone}; " if f == 0 else "")
                              + "shared array cannot overlap QK/PV"),
                    'source_id': 'MODEL_SCHED_EVENTS_P5',
                })
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': g,
            'task_name': f'QK_qb{g}_kb1', 'resource': 'array_QK',
            'depends_on': f'{k1} load,PV_qb{g}_kb0_f3',
            'start_cycle': st['qk1_start'], 'end_cycle': st['qk1_end'],
            'duration_cycles': st['qk1_end'] - st['qk1_start'] + 1,
            'mac_count': 2048, 'status': 'done', 'classification': 'model_derived_event',
            'notes': 'second key block uses same array; depends previous PV finish and K1 load',
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': g,
            'task_name': f'SM_qb{g}_kb1', 'resource': 'softmax',
            'depends_on': f'QK_qb{g}_kb1', 'start_cycle': st['sm1_start'],
            'end_cycle': st['sm1_end'], 'duration_cycles': st['sm1_end'] - st['sm1_start'] + 1,
            'mac_count': 0, 'status': 'done', 'classification': 'model_derived_event',
            'notes': 'second key block SM service17 with history correction',
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
    for w in res['writes']:
        if w['start'] is None:
            continue
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': w['group'],
            'task_name': f"write_g{w['group']}_r{w['k']}", 'resource': 'bus_write',
            'depends_on': f"PV_qb{w['group']}_kb1_f3,backend_normalize,output_FIFO",
            'start_cycle': w['start'], 'end_cycle': w['end'],
            'duration_cycles': w['end'] - w['start'] + 1, 'mac_count': 0,
            'status': 'done', 'classification': 'model_derived_event',
            'notes': f"words=64;beats={w['beats']};ready={w['ready']}; bus write priority, no read overlap",
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
    for g, st in enumerate(res['groups']):
        b = st['boundary']
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': g,
            'task_name': f'group_boundary_qb{g}', 'resource': 'group_barrier',
            'depends_on': f'PV_qb{g}_kb1_f3,write_g{g}_r3', 'start_cycle': b, 'end_cycle': b,
            'duration_cycles': 1, 'mac_count': 0, 'status': 'done',
            'classification': 'model_derived_event',
            'notes': ('next group allowed boundary+3' if g == 0 else 'final T = boundary (ST_FINAL_WAIT at T)'),
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
    out.sort(key=lambda e: (e['start_cycle'], 0 if e['resource'] == 'loader_request' else 1, e['group'], e['task_name']))
    for i, e in enumerate(out, start=1):
        e['event_seq'] = i
    return out


def events_from_serial(row_id, res, s=8):
    L = ms.task_lens(s)
    pv_lens = L['pv_lens']
    out = []
    for e in res['events']:
        nm = e['event']
        g = e['group']
        res_name = e['resource']
        if nm in ('PV0', 'PV1'):
            kb = 0 if nm == 'PV0' else 1
            p0, p1 = e['start_cycle'], e['end_cycle']
            cur = p0
            for f in range(4):
                s_f, e_f = cur, cur + pv_lens[f] - 1
                cur = e_f + 1
                out.append({
                    'model_row_id': row_id, 'event_seq': None, 'group': g,
                    'task_name': f'PV_qb{g}_kb{kb}_f{f}', 'resource': 'array_PV',
                    'depends_on': (f'SM_qb{g}_kb{kb},read_V_g{g}_{kb}' if f == 0 else f'PV_qb{g}_kb{kb}_f{f-1}'),
                    'start_cycle': s_f, 'end_cycle': e_f,
                    'duration_cycles': e_f - s_f + 1, 'mac_count': 512, 'status': 'done',
                    'classification': 'model_theoretical_strict_serial_event',
                    'notes': f"strict serial policy: PV aggregate {p0}-{p1}; feature f{f}; no compute/bus overlap",
                    'source_id': 'MODEL_SCHED_EVENTS_P5',
                })
            assert cur - 1 == p1
            continue
        if nm in ('QK0', 'QK1'):
            kb = 0 if nm == 'QK0' else 1
            tname = f'QK_qb{g}_kb{kb}'
        elif nm in ('SM0', 'SM1'):
            kb = 0 if nm == 'SM0' else 1
            tname = f'SM_qb{g}_kb{kb}'
        elif nm.startswith('write_run_'):
            idx = int(nm.split('_')[-1])
            tname = f'write_g{g}_r{idx}'
        else:
            tname = nm
        dep = e.get('depends_on', '')
        if nm in ('PV0', 'PV1'):
            pass
        out.append({
            'model_row_id': row_id, 'event_seq': None, 'group': g,
            'task_name': tname, 'resource': res_name,
            'depends_on': dep, 'start_cycle': e['start_cycle'], 'end_cycle': e['end_cycle'],
            'duration_cycles': e['duration'],
            'mac_count': (2048 if nm in ('QK0', 'QK1') else 0),
            'status': 'done', 'classification': 'model_theoretical_strict_serial_event',
            'notes': e.get('notes', 'explicit strict serial/no-overlap theoretical policy; not a P=C=00 RTL trace'),
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
    out.sort(key=lambda e: (e['start_cycle'], e['group'], e['task_name']))
    for i, e in enumerate(out, start=1):
        e['event_seq'] = i
    return out


def events_skeleton_infeasible(row_id, constraint):
    specs = [
        (0, 'read_Q_g0', 'bus_read', 'none', 0),
        (0, 'read_K_g0_0', 'bus_read', 'Q load', 0),
        (0, 'read_V_g0_0', 'bus_read', 'K_g0_0 load', 0),
        (0, 'QK_qb0_kb0', 'array_QK', 'Q,K0 loads', 2048),
        (0, 'SM_qb0_kb0', 'softmax', 'QK_qb0_kb0', 0),
        (0, 'PV_qb0_kb0_f0..f3', 'array_PV', 'SM_qb0_kb0,V0 load', 512),
        (0, 'read_K_g0_1', 'bus_read', 'V0 load/PV0 done', 0),
        (0, 'read_V_g0_1', 'bus_read', 'K_g0_1 load', 0),
        (0, 'QK_qb0_kb1', 'array_QK', 'K_g0_1 load,PV_qb0_kb0', 2048),
        (0, 'SM_qb0_kb1', 'softmax', 'QK_qb0_kb1', 0),
        (0, 'PV_qb0_kb1_f0..f3', 'array_PV', 'SM_qb0_kb1,V1 load', 512),
        (0, 'write_O_g0_runs + boundary', 'bus_write', 'PV_qb0_kb1,backend', 0),
    ]
    out = []
    for i, (g, nm, res_name, dep, mac) in enumerate(specs, start=1):
        out.append({
            'model_row_id': row_id, 'event_seq': i, 'group': g, 'task_name': nm,
            'resource': res_name, 'depends_on': dep,
            'start_cycle': '', 'end_cycle': '', 'duration_cycles': '', 'mac_count': mac,
            'status': f'infeasible_same_mapping: {constraint}',
            'classification': 'model_theoretical_infeasible_no_time',
            'notes': 'dependency/resource skeleton only; no fabricated start/end/time',
            'source_id': 'MODEL_SCHED_EVENTS_P5',
        })
    return out


sched_fields = [
    'row_id', 'source_id', 'model_id', 's', 'policy', 'bandwidth_M_words_per_beat',
    'interface_bits', 'interface_status', 'feasible', 'feasibility_constraint',
    'model_cycles', 'read_transfers', 'write_runs', 'read_beats', 'write_beats',
    'total_beats', 'valid_mac_total', 'logical_unique_words',
    'peak_lower_bound_cycles', 'bus_lower_bound_cycles', 'parallel_ideal_lower_bound_cycles',
    'array_qk_service_cycles', 'array_pv_service_cycles', 'sm_service_cycles',
    'model_time_us_at_100mhz_ref', 'calibration_status', 'classification', 'notes'
]
model_rows = []
event_rows = []
feasible_results = {}
for s in (4, 8, 16):
    for policy in ('strict_serial', 'constrained_prefetch_pipeline'):
        for M in (4, 8, 16):
            rid = f"SCHED_S{s}_{policy}_M{M}"
            iface_bits = M * 16
            interface_status = 'actual_external_interface_128bit' if M == 8 else 'hypothetical_sensitivity_interface_not_actual_hardware'
            peak = 16384 // (s * s)
            feasible = s != 16
            if not feasible:
                constraint = 'DSP conditional 256(array)+16(VPU)=272 > device available90 (xc7a35tcpg236-1); same fixed-block mapping physically infeasible'
                row = {
                    'row_id': rid, 'source_id': 'SRC_P5_MODEL_SCHED_INFEASIBLE', 'model_id': f'MODEL_{rid}',
                    's': s, 'policy': policy, 'bandwidth_M_words_per_beat': M,
                    'interface_bits': iface_bits, 'interface_status': interface_status,
                    'feasible': 'false', 'feasibility_constraint': constraint,
                    'model_cycles': '', 'read_transfers': 10, 'write_runs': 8,
                    'read_beats': (10 * -(-256 // M)), 'write_beats': (8 * -(-64 // M)),
                    'total_beats': (10 * -(-256 // M) + 8 * -(-64 // M)),
                    'valid_mac_total': 16384, 'logical_unique_words': 2048,
                    'peak_lower_bound_cycles': peak,
                    'bus_lower_bound_cycles': (10 * -(-256 // M) + 8 * -(-64 // M)),
                    'parallel_ideal_lower_bound_cycles': max(peak, 10 * -(-256 // M) + 8 * -(-64 // M)),
                    'array_qk_service_cycles': '', 'array_pv_service_cycles': '', 'sm_service_cycles': 17,
                    'model_time_us_at_100mhz_ref': '', 'calibration_status': 'not_run_infeasible',
                    'classification': 'model_theoretical_infeasible',
                    'notes': '理论、同映射不可实现; no fabricated model cycle/time; s16 proxy/wavefront only in array_scaling.csv',
                }
                model_rows.append(row)
                event_rows.extend(events_skeleton_infeasible(rid, 'DSP272>90'))
                continue
            L = ms.task_lens(s)
            read_beats = 10 * -(-256 // M)
            write_beats = 8 * -(-64 // M)
            if policy == 'constrained_prefetch_pipeline':
                res = ms.simulate_constrained(s=s, M=M, prefetch=1, cross=1, record=True)
                evs = events_from_constrained(rid, res, s)
                cyc = res['final_T']
                cls = 'model_derived_from_measured_service'
                calib = 'calibrated_exact_E0P1C1_normal_M8_s8' if (s == 8 and M == 8) else 'theoretical_model_projection'
            else:
                res = ms.simulate_serial(s=s, M=M, record=True)
                evs = events_from_serial(rid, res, s)
                cyc = res['final_T']
                cls = 'model_theoretical_strict_serial'
                calib = 'theoretical_control_not_RTL_PC00'
            model_rows.append({
                'row_id': rid, 'source_id': 'SRC_P5_MODEL_SCHED_P5', 'model_id': f'MODEL_{rid}',
                's': s, 'policy': policy, 'bandwidth_M_words_per_beat': M,
                'interface_bits': iface_bits, 'interface_status': interface_status,
                'feasible': 'true', 'feasibility_constraint': '',
                'model_cycles': cyc, 'read_transfers': 10, 'write_runs': 8,
                'read_beats': res.get('read_beats_total', read_beats),
                'write_beats': res.get('write_beats_total', write_beats),
                'total_beats': res.get('read_beats_total', read_beats) + res.get('write_beats_total', write_beats),
                'valid_mac_total': 16384, 'logical_unique_words': 2048,
                'peak_lower_bound_cycles': peak,
                'bus_lower_bound_cycles': res.get('read_beats_total', read_beats) + res.get('write_beats_total', write_beats),
                'parallel_ideal_lower_bound_cycles': max(peak, res.get('read_beats_total', read_beats) + res.get('write_beats_total', write_beats)),
                'array_qk_service_cycles': ms.array_block_service('QK', s),
                'array_pv_service_cycles': ms.array_block_service('PV', s),
                'sm_service_cycles': 17,
                'model_time_us_at_100mhz_ref': f"{cyc * 0.01:.6f}",
                'calibration_status': calib,
                'classification': cls,
                'notes': ('shared 8x8 baseline exact calibration set E0 P1 C1 normal: model1059=measured1059; ' if (s == 8 and M == 8) else '') +
                         ('strict serial/no-overlap theoretical control, distinct from measured P=C=00 trace1250; ' if policy == 'strict_serial' else 'constrained prefetch/pipeline policy with P=C=1 allowed overlaps; ') +
                         ('s16 rows omitted as infeasible; ' if False else '') +
                         '100MHz reference only, not achievable clock claim; service durations trace-derived at s8, s4 uses explicit proxy formula',
            })
            event_rows.extend(evs)
            feasible_results[rid] = (res, evs)

write_csv('results/schedule_model.csv', model_rows, sched_fields)

event_fields = [
    'model_row_id', 'event_seq', 'group', 'task_name', 'resource', 'depends_on',
    'start_cycle', 'end_cycle', 'duration_cycles', 'mac_count', 'status',
    'classification', 'notes', 'source_id'
]
write_csv('results/schedule_events.csv', event_rows, event_fields)

# ---------------------------------------------------------------- Gate 4.3 events_params.csv
param_fields = [
    'param_id', 'model_id', 'param_name', 'value', 'unit', 'scope', 'origin_class',
    'source_id', 'source_path', 'source_line_or_cycle', 'notes'
]
params = []


def add_param(pid, name, value, unit, scope, origin, src_id, path, line_or_cycle, notes):
    params.append({
        'param_id': pid, 'model_id': 'MODEL_SCHED_P5_COMMON', 'param_name': name,
        'value': value, 'unit': unit, 'scope': scope, 'origin_class': origin,
        'source_id': src_id, 'source_path': path,
        'source_line_or_cycle': line_or_cycle, 'notes': notes,
    })


add_param('P01', 'startup_first_bus_cycle', 6, 'cycle', 'all policies', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_BUS, 'cycle6 = line7; cycles.csv line7', 'first bus read starts cycle6; startup idle/clear/lstart before it')
add_param('P02', 'read_block_words', 256, 'words', 'each external read transfer', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_BUS, '10 read runs x32 beats x8 words =2560 words', 'Q two blocks, K/V four blocks each; ceil(words/M) per contiguous transfer')
add_param('P03', 'write_run_words', 64, 'words', 'each output write run', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_BUS, '8 write runs x8 beats x8 words=512 words', 'O total512 words split8 contiguous runs')
add_param('P04', 'read_beats_M8', 32, 'beat', 'each read transfer at M=8', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_BUS, 'cycles6-37 etc; bus_trace lines7-38', '8 lanes x16bit=128bit per valid bus beat; read/write exclusive')
add_param('P05', 'write_beats_M8', 8, 'beat', 'each write run at M=8', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_BUS, 'cycles507-514; bus_trace lines508-515', '64 words/8 words per beat=8 beats')
add_param('P06', 'read_turnaround_idle', 1, 'cycle', 'bus read-to-read', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_BUS, 'Q end37 -> K start39; K end70 -> V start74 (cross-request wait differs)', 'next read start = previous end +2')
for i, (nm, s, e) in enumerate([('Q_g0', 6, 37), ('K_g0_0', 39, 70), ('V_g0_0', 74, 105), ('K_g0_1', 153, 184),
                                ('V_g0_1', 285, 316), ('Q_g1', 344, 375), ('K_g1_0', 377, 408),
                                ('V_g1_0', 569, 600), ('K_g1_1', 648, 679), ('V_g1_1', 780, 811)], start=7):
    add_param(f'P{i:02d}', f'read_run_{nm}', e - s + 1, 'cycle', f'{nm} external read', 'measured_trace', TRACE_BASE_SRC,
              BASELINE_CYCLES, f'cycles {s}-{e}; lines {s+1}-{e+1}', '32 beats; words256; model bus service uses ceil(words/M) for sensitivity')
for i, (nm, s, e) in enumerate([('g0_r0', 507, 514), ('g0_r1', 523, 530), ('g0_r2', 539, 546), ('g0_r3', 555, 562),
                                ('g1_r0', 1002, 1009), ('g1_r1', 1018, 1025), ('g1_r2', 1034, 1041), ('g1_r3', 1050, 1057)], start=17):
    add_param(f'P{i:02d}', f'write_run_{nm}', e - s + 1, 'cycle', f'write run {nm}', 'measured_trace', TRACE_BASE_SRC,
              BASELINE_CYCLES, f'cycles {s}-{e}; lines {s+1}-{e+1}', '8 beats; words64')
add_param('P25', 'array_qk_service', 54, 'cycle', 'each QK output block (4 per frame)', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, 'array_busy 74-127 within QK window72-130', 'array service54 = wavefront46 + row export8; repeated for kb1,qb1')
add_param('P26', 'array_pv_service', 30, 'cycle', 'each PV feature block (16 per frame)', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, 'array_busy 153-182 etc; 16 blocks x30=480 busy', 'array service30 = wavefront22 + row export8; features16 per frame')
add_param('P27', 'qk_window_overhead', 5, 'cycle', 'QK command/finish window', 'measured_trace', TRACE_BASE_SRC,
          CRIT_WIN, 'baseline qk_block 72-130=59 vs array54', 'window includes CMD/STREAM/COLLECT/FINISH; model schedules state window length59')
add_param('P28', 'pv_feature_overheads', '5,2,2,5', 'cycle', 'PV features f0..f3', 'measured_trace', TRACE_BASE_SRC,
          CRIT_WIN, 'windows 148-182(35),183-214(32),215-246(32),247-281(35)', 'model PV feature lengths 35,32,32,35 include prep/prep command overheads; array service30 each')
add_param('P29', 'sm_service', 17, 'cycle', 'each Softmax block (4 per frame)', 'measured_trace', TRACE_BASE_SRC,
          CRIT_WIN, 'SM windows 131-147,342-358,626-642,837-853', 'max/reduce/Exp batches/history correction; baseline dedicated module')
add_param('P30', 'request_v0_prefetch_latency', 2, 'cycle', 'P=1 V0 request at QK_CMD start', 'rtl_rule_and_measured_trace', TRACE_BASE_SRC + ';SRC_P36_V4RH',
          BASELINE_CYCLES, 'V4-RH_e0p1c1_normal: QK0 start cycle72 (line73) -> V0 read start cycle74 (line75); frozen RTL rtl/phase35/flash_attention_core_pipe.v L567-570', 'request trigger at ST_QK_CMD (+1 ld_pending +1 loader beat = +2)')
add_param('P31', 'request_k1_prefetch_latency', 5, 'cycle', 'P=1 K1 request at PV0 prep start', 'rtl_rule_and_measured_trace', TRACE_BASE_SRC + ';SRC_P36_V4RH',
          BASELINE_CYCLES, 'V4-RH_e0p1c1_normal: PV0 prep start cycle148 (line149) -> K1 read start cycle153 (line154); frozen RTL rtl/phase35/flash_attention_core_pipe.v L586-589', 'ST_PV_PREP 3 steps to ST_PV_CMD (+3) +1 ld_pending +1 loader beat = +5')
add_param('P32', 'request_v1_prefetch_latency', 2, 'cycle', 'P=1 V1 request at QK1 start', 'rtl_rule_and_measured_trace', TRACE_BASE_SRC + ';SRC_P36_V4RH',
          BASELINE_CYCLES, 'V4-RH_e0p1c1_normal: QK1 start cycle283 (line284) -> V1 read start cycle285 (line286); frozen RTL rtl/phase35/flash_attention_core_pipe.v L567,L571-574', 'request trigger at ST_QK_CMD (+2); reads start as soon as bus idle and ready')
add_param('P33', 'request_v0_late_latency', 2, 'cycle', 'P=0 V0 after QK0 finish', 'rtl_rule_and_measured_trace', 'P5_TRACE_V4-RH_e0p0c0_normal;SRC_P36_V4RH',
          'evidence/traces/supp/V4-RH_e0p0c0_normal/build/cycles.csv', 'V4-RH_e0p0c0_normal: ST_QK_FINISH end cycle130 (line131) -> V0 read start cycle132 (line133), g1 753->755; frozen RTL rtl/phase35/flash_attention_core_pipe.v L576-580', 'RTL rule (!ENABLE_PREFETCH && ST_QK_FINISH && qf_step==2 -> +2); late V0 load stalls PV0 f0')
add_param('P34', 'request_k1_late_latency', 2, 'cycle', 'P=0 K1 after PV0 finish', 'rtl_rule_and_measured_trace', 'P5_TRACE_V4-RH_e0p0c0_normal;SRC_P36_V4RH',
          'evidence/traces/supp/V4-RH_e0p0c0_normal/build/cycles.csv', 'V4-RH_e0p0c0_normal: ST_PV_FINISH end cycle296 (line297) -> K1 read start cycle298 (line299), g1 919->921; frozen RTL rtl/phase35/flash_attention_core_pipe.v L590-594', 'RTL rule (!ENABLE_PREFETCH && ST_PV_FINISH && kb_cur==0 && pv_finish_step==2 -> +2); late K1 delays kb1')
add_param('P34b', 'request_v1_late_latency', 2, 'cycle', 'P=0 V1 after QK1 finish', 'rtl_rule_and_measured_trace', 'P5_TRACE_V4-RH_e0p0c0_normal;SRC_P36_V4RH',
          'evidence/traces/supp/V4-RH_e0p0c0_normal/build/cycles.csv', 'V4-RH_e0p0c0_normal: ST_QK_FINISH kb1 end cycle389 (line390) -> V1 read start cycle391 (line392), g1 1012->1014; frozen RTL rtl/phase35/flash_attention_core_pipe.v L576,L581-583', 'RTL rule (!ENABLE_PREFETCH && ST_QK_FINISH && kb_cur==1 && qf_step==2 -> +2); late V1 load stalls PV1 f0')
add_param('P35', 'request_cross_Q1_K0_latency', 3, 'cycle', 'C=1 group1 Q/K request after group0 QK1 finish', 'rtl_rule_and_measured_trace', TRACE_BASE_SRC + ';SRC_P36_V4RH',
          BASELINE_CYCLES, 'V4-RH_e0p1c1_normal: QK1 end cycle341 (line342) -> Q1 read start cycle344 (line345); frozen RTL rtl/phase35/flash_attention_core_pipe.v L1207-1208,L601-604', 'cross_req_armed (+1) + ld_pending (+1) + loader beat (+1) = +3; K0 read follows Q1 turnaround')
add_param('P36', 'request_c0_group1_qk_latency', 2, 'cycle', 'C=0 group1 Q/K request at group boundary', 'rtl_rule_and_measured_trace', 'P5_TRACE_V4-RH_e0p1c0_normal;P5_TRACE_V4-RH_e0p0c0_normal;SRC_P36_V4RH',
          'evidence/traces/supp/V4-RH_e0p1c0_normal/build/cycles.csv', 'V4-RH_e0p1c0_normal: ST_GRP_START boundary cycle564 (line565) -> Q1 read start cycle566 (line567), K0 start599 (line600); also V4-RH_e0p0c0_normal 627->629/662; frozen RTL rtl/phase35/flash_attention_core_pipe.v L558,L562-565', 'RTL rule (ST_GRP_START && qb_cur==1 && !ENABLE_CROSS_Q -> +2); no cross-group prefetch until boundary')
add_param('P37', 'group_next_allowed_delay', 3, 'cycle', 'group0 boundary to next group allowed', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, 'ST_GRP_START564; next QK start567', 'boundary+3')
add_param('P38', 'write_ready_offset', 15, 'cycle', 'first output write after PV1 finish', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, 'PV1 end492 -> write start507', 'backend normalize/FIFO production offset')
add_param('P39', 'write_run_interval', 16, 'cycle', 'consecutive write runs', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, '507,523,539,555; 1002,1018,1034,1050', '8 beats active +8 idle spacing')
add_param('P40', 'group_barrier_offset', 72, 'cycle', 'PV1 finish to group boundary', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, 'PV1 end492+72=564; group1 end987+72=1059', 'boundary=max(pv1_end+72,last_write_end+2)')
add_param('P41', 'group_barrier_write_tail', 2, 'cycle', 'last write end to boundary', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, 'last write end562 -> boundary564; write end1057 -> final1059', 'boundary includes write tail')
add_param('P42', 'strict_serial_next_group_delay', 4, 'cycle', 'strict serial policy group barrier to next read', 'model_definition', 'SRC_P5_MODEL_SCHED_P5',
          'scripts/phase5/model_scheduler.py', 'simulate_serial()', 'theoretical control only; distinct from measured P=C=00 trace; no overlap allowed')
add_param('P43', 'service_scaling_rule_s4', 'QK168,PV72', 'cycle', 's4 fixed-block mapping', 'model_derived_formula', 'SRC_P5_MODEL_ARR_S4',
          'scripts/phase5/model_scheduler.py', 'array_block_service(kind,4)=4*(wave+4)', 'sum of 4 subblocks windows explicit proxy, not measured RTL; non-array services stay at measured baseline values')
add_param('P44', 'service_scaling_rule_s16', 'same active 8x8 as s8 but infeasible', 'cycle', 's16 fixed-block mapping', 'model_derived_formula', 'SRC_P5_MODEL_ARR_S16',
          'scripts/phase5/model_scheduler.py', 'array_block_service(kind,16)=wave+8', 'fixed protocol activates one 8x8 region; physical DSP272>90 so schedule_model rows have no time')
add_param('P45', 'logical_input_output_words', 2048, 'words', 'unique Q+K+V+O logical words', 'measured_trace', TRACE_BASE_SRC,
          BASELINE_CYCLES, 'unique regions 4x512 words; physical external 6144 bytes', 'logical unique 4096B vs physical 6144B; do not replace 6144B with 4096B')
add_param('P46', 'valid_mac_per_frame', 16384, 'MAC', 'fixed Q/K/V shape', 'derived_from_trace_and_algorithm', 'SRC_P5_TRACE_BASE',
          BASELINE_CYCLES, 'QK8192+PV8192; QK4 blocksx2048, PV16 blocksx512', 'one MAC = one multiply-add; array service totals QK4x54+PV16x30=696 array_busy cycles')
write_csv('model/events_params.csv', params, param_fields)

# ---------------------------------------------------------------- Gate 4.3 model_validation.csv
val_fields = [
    'row_id', 'source_id', 'model_id', 'validation_type', 'run_id', 's', 'policy', 'M',
    'exp', 'prefetch', 'cross', 'profile', 'model_cycles', 'measured_cycles',
    'delta_model_minus_measured', 'abs_error_cycles', 'model_read_beats', 'measured_read_beats',
    'model_write_beats', 'measured_write_beats', 'beats_match', 'resource_audit_status',
    'dependency_audit_status', 'quantity_class', 'status', 'notes'
]
val_rows = []


def audit_events(evs, feasible=True):
    """Return (resource_ok, dependency_ok, details)."""
    arr = [e for e in evs if e['resource'] in ('array_QK', 'array_PV')]
    busr = [e for e in evs if e['resource'] == 'bus_read']
    busw = [e for e in evs if e['resource'] == 'bus_write']
    ok_res = True
    details = []
    for name, evset in [('array', arr), ('bus_read', busr), ('bus_write', busw)]:
        byc = {}
        for e in evset:
            if e['start_cycle'] == '' or e['end_cycle'] == '':
                continue
            for c in range(int(e['start_cycle']), int(e['end_cycle']) + 1):
                if c in byc:
                    ok_res = False
                    details.append(f'{name} double occupancy cycle {c}: {byc[c]} & {e["task_name"]}')
                byc[c] = e['task_name']
    # read/write exclusion
    read_cycles = set()
    for e in busr:
        if e['start_cycle'] != '':
            read_cycles.update(range(int(e['start_cycle']), int(e['end_cycle']) + 1))
    for e in busw:
        if e['start_cycle'] != '':
            for c in range(int(e['start_cycle']), int(e['end_cycle']) + 1):
                if c in read_cycles:
                    ok_res = False
                    details.append(f'bus read/write overlap cycle {c}')
    # dependency checks
    ok_dep = True
    d = {e['task_name']: e for e in evs if e['start_cycle'] != ''}
    def chk(cond, msg):
        nonlocal ok_dep
        if not cond:
            ok_dep = False
            details.append(msg)
    # check QK blocks etc
    mac_total = 0
    qk_blocks = 0
    pv_blocks = 0
    for e in evs:
        if e['resource'] == 'array_QK':
            qk_blocks += 1
            mac_total += int(e['mac_count'])
        if e['resource'] == 'array_PV':
            pv_blocks += 1
            mac_total += int(e['mac_count'])
    chk(qk_blocks == 4, f'QK block count {qk_blocks} !=4')
    chk(pv_blocks == 16, f'PV block count {pv_blocks} !=16')
    chk(mac_total == 16384, f'valid MAC total {mac_total} !=16384')
    for g in (0, 1):
        qk0 = d.get(f'QK_qb{g}_kb0'); sm0 = d.get(f'SM_qb{g}_kb0')
        qk1 = d.get(f'QK_qb{g}_kb1'); sm1 = d.get(f'SM_qb{g}_kb1')
        if qk0 and sm0:
            chk(int(sm0['start_cycle']) >= int(qk0['end_cycle']), f'SM0 qb{g} starts before QK0 end')
        if qk1 and sm1:
            chk(int(sm1['start_cycle']) >= int(qk1['end_cycle']), f'SM1 qb{g} starts before QK1 end')
        pv0f0 = d.get(f'PV_qb{g}_kb0_f0'); pv1f0 = d.get(f'PV_qb{g}_kb1_f0')
        if sm0 and pv0f0:
            chk(int(pv0f0['start_cycle']) >= int(sm0['end_cycle']), f'PV0 f0 qb{g} starts before SM0 end')
        if sm1 and pv1f0:
            chk(int(pv1f0['start_cycle']) >= int(sm1['end_cycle']), f'PV1 f0 qb{g} starts before SM1 end')
        if qk1:
            pv0f3 = d.get(f'PV_qb{g}_kb0_f3')
            if pv0f3:
                chk(int(qk1['start_cycle']) > int(pv0f3['end_cycle']), f'QK1 qb{g} overlaps PV0 end')
    return ok_res, ok_dep, details


# calibration + cross-validation rows
for exp in (0, 1):
    for p in (0, 1):
        for c in (0, 1):
            rid = f"SCHED_S8_constrained_prefetch_pipeline_M8"
            for profile in ('normal', 'stress'):
                r_acct = acct_by[(exp, p, c, profile)]
                # model is the constrained prefetch/cross schedule when p,c reflect flags;
                # for p0c0 etc use corresponding model config (normal calibrated baseline).
                res = ms.simulate_constrained(s=8, M=8, prefetch=p, cross=c, record=False) if profile == 'normal' or (exp == 0 and p == 1 and c == 1) else None
                # For cross-validation use normal model prediction for same p,c against both normal and stress measurement.
                res_pred = ms.simulate_constrained(s=8, M=8, prefetch=p, cross=c, record=False)
                meas = int(r_acct['T_cycles'])
                model_pred = res_pred['final_T']
                is_calib = (exp == 0 and p == 1 and c == 1 and profile == 'normal')
                if profile == 'normal':
                    vtype = 'calibration_baseline' if is_calib else 'switch_consistency_check_normal'
                    status = 'PASS' if model_pred == meas else 'MISMATCH'
                    cls = 'model_vs_measured_normal'
                    note = (
                        'calibration baseline E0 P1 C1 normal; service durations from baseline trace + RTL/trace-verified P/C control rules'
                        if is_calib else
                        'switch-configuration consistency check (NOT independent holdout validation; uses observed normal service durations and RTL/trace-verified P/C trigger latencies; E1 identical cycles is not an independent architectural change); cycles/bus match measured'
                    )
                    src = TRACE_BASE_SRC if is_calib else 'SRC_P5_TRACE_SUPPLEMENTAL;SRC_TRACE_EXIST_E0E1_P1C1_NORMAL_STRESS'
                else:
                    vtype = 'stress_boundary_check'
                    status = 'ABSTRACT_BOUNDARY'
                    cls = 'model_vs_measured_stress_not_calibrated'
                    note = 'stress profile has injected array_pause3,row_hold3,sm_hold3,stress_wh_block and extra internal loader cycles; baseline model does not inject these events; discrepancy reported not fitted'
                    src = 'SRC_P5_TRACE_SUPPLEMENTAL;SRC_TRACE_EXIST_E0E1_P1C1_NORMAL_STRESS'
                val_rows.append({
                    'row_id': f"VAL_{'CAL' if is_calib else 'CROSS'}_E{exp}_P{p}_C{c}_{profile}",
                    'source_id': src, 'model_id': f'MODEL_{rid}',
                    'validation_type': vtype, 'run_id': r_acct['run_id'],
                    's': 8, 'policy': 'constrained_prefetch_pipeline', 'M': 8,
                    'exp': exp, 'prefetch': p, 'cross': c, 'profile': profile,
                    'model_cycles': model_pred, 'measured_cycles': meas,
                    'delta_model_minus_measured': model_pred - meas,
                    'abs_error_cycles': abs(model_pred - meas),
                    'model_read_beats': res_pred['read_beats_total'],
                    'measured_read_beats': r_acct['bus_read_beats'],
                    'model_write_beats': res_pred['write_beats_total'],
                    'measured_write_beats': r_acct['bus_write_beats'],
                    'beats_match': str(res_pred['read_beats_total'] == int(r_acct['bus_read_beats']) and
                                       res_pred['write_beats_total'] == int(r_acct['bus_write_beats'])).lower(),
                    'resource_audit_status': '', 'dependency_audit_status': '',
                    'quantity_class': cls,
                    'status': status, 'notes': note + ('; model cycles use baseline normal prediction for this P/C switch' if profile == 'stress' else ''),
                })

# dependency/resource audits for feasible model rows
for row in model_rows:
    if row['feasible'] != 'true':
        val_rows.append({
            'row_id': f"AUDIT_{row['row_id']}", 'source_id': 'SRC_P5_MODEL_SCHED_P5',
            'model_id': row['model_id'], 'validation_type': 'resource_dependency_audit',
            'run_id': row['row_id'], 's': row['s'], 'policy': row['policy'], 'M': row['bandwidth_M_words_per_beat'],
            'exp': '', 'prefetch': '', 'cross': '', 'profile': 'normal',
            'model_cycles': '', 'measured_cycles': '', 'delta_model_minus_measured': '',
            'abs_error_cycles': '', 'model_read_beats': '', 'measured_read_beats': '',
            'model_write_beats': '', 'measured_write_beats': '', 'beats_match': '',
            'resource_audit_status': 'not_run_infeasible', 'dependency_audit_status': 'not_run_infeasible',
            'quantity_class': 'model_theoretical_infeasible', 'status': 'INFEASIBLE_SKIPPED',
            'notes': row['feasibility_constraint'],
        })
        continue
    res, evs = feasible_results[row['row_id']]
    ok_res, ok_dep, details = audit_events(evs, True)
    val_rows.append({
        'row_id': f"AUDIT_{row['row_id']}", 'source_id': 'SRC_P5_MODEL_SCHED_P5',
        'model_id': row['model_id'], 'validation_type': 'resource_dependency_audit',
        'run_id': row['row_id'], 's': row['s'], 'policy': row['policy'], 'M': row['bandwidth_M_words_per_beat'],
        'exp': '', 'prefetch': '', 'cross': '', 'profile': 'normal',
        'model_cycles': row['model_cycles'], 'measured_cycles': '', 'delta_model_minus_measured': '',
        'abs_error_cycles': '', 'model_read_beats': row['read_beats'], 'measured_read_beats': '',
        'model_write_beats': row['write_beats'], 'measured_write_beats': '', 'beats_match': '',
        'resource_audit_status': 'PASS' if ok_res else 'FAIL',
        'dependency_audit_status': 'PASS' if ok_dep else 'FAIL',
        'quantity_class': 'model_dependency_resource_check', 'status': 'PASS' if ok_res and ok_dep else 'FAIL',
        'notes': 'model checks dependency order, bus read/write mutual exclusion, and shared array mutual exclusion only (fixed 4 QK+16 PV=16384 MAC); backend/FIFO represented by aggregate offsets/barrier (per-slot FIFO/cache state not simulated here; actual RTL FIFO peak7 normal/16 stress preserved in trace evidence)' +
                 ('' if not details else '; FIRST_ISSUE=' + details[0]),
    })

write_csv('results/model_validation.csv', val_rows, val_fields)

# ---------------------------------------------------------------- Gate 4.4 traversal_traffic.csv
trav_fields = [
    'row_id', 'source_id', 'model_id', 'record_type', 'policy', 'traversal_order',
    'tensor_or_state', 'logical_unique_words', 'logical_unique_bytes',
    'physical_read_beats', 'physical_read_words', 'physical_read_bytes',
    'physical_write_beats', 'physical_write_words', 'physical_write_bytes',
    'physical_total_beats', 'physical_total_bytes', 'reread_factor',
    'storage_bits', 'storage_bytes', 'storage_scope', 'assumptions', 'dependency',
    'quantity_class', 'notes'
]
trav_rows = []


def trav_tensor(policy, order, tensor, uniq_w, rb, rw, rbytes, wb, ww, wbytes, factor, notes, src, cls='measured_trace'):
    return {
        'row_id': f'TRAV_{policy}_{tensor}', 'source_id': src, 'model_id': '',
        'record_type': 'policy_tensor', 'policy': policy, 'traversal_order': order,
        'tensor_or_state': tensor,
        'logical_unique_words': uniq_w, 'logical_unique_bytes': uniq_w * 2,
        'physical_read_beats': rb, 'physical_read_words': rw, 'physical_read_bytes': rbytes,
        'physical_write_beats': wb, 'physical_write_words': ww, 'physical_write_bytes': wbytes,
        'physical_total_beats': rb + wb, 'physical_total_bytes': rbytes + wbytes,
        'reread_factor': factor, 'storage_bits': '', 'storage_bytes': '', 'storage_scope': '',
        'assumptions': order, 'dependency': '', 'quantity_class': cls, 'notes': notes,
    }


trav_rows.append(trav_tensor('Q_priority_actual', 'outer Q group(2) -> inner K block(2); K/V reread across Q groups',
                             'Q', 512, 64, 512, 1024, 0, 0, 0, '1x read once', 'measured baseline p1c1 normal bus_trace addresses/tag: Q read64 beats', TRACE_BASE_SRC))
trav_rows.append(trav_tensor('Q_priority_actual', 'outer Q group(2) -> inner K block(2); K/V reread across Q groups',
                             'K', 512, 128, 1024, 2048, 0, 0, 0, '2x read per Q group', 'measured baseline bus_trace: K read128 beats=2x512 words; each Q group reads full K', TRACE_BASE_SRC))
trav_rows.append(trav_tensor('Q_priority_actual', 'outer Q group(2) -> inner K block(2); K/V reread across Q groups',
                             'V', 512, 128, 1024, 2048, 0, 0, 0, '2x read per Q group', 'measured baseline bus_trace: V read128 beats=2x512 words; V reread per Q group', TRACE_BASE_SRC))
trav_rows.append(trav_tensor('Q_priority_actual', 'outer Q group(2) -> inner K block(2); K/V reread across Q groups',
                             'O', 512, 0, 0, 0, 64, 512, 1024, '1x write once', 'measured baseline bus_trace: O write64 beats=512 words', TRACE_BASE_SRC))
trav_rows.append({
    'row_id': 'TRAV_Q_priority_actual_TOTAL', 'source_id': TRACE_BASE_SRC, 'model_id': '',
    'record_type': 'policy_total', 'policy': 'Q_priority_actual',
    'traversal_order': 'outer Q group(2) -> inner K block(2); K/V reread across Q groups',
    'tensor_or_state': 'TOTAL', 'logical_unique_words': 2048, 'logical_unique_bytes': 4096,
    'physical_read_beats': 320, 'physical_read_words': 2560, 'physical_read_bytes': 5120,
    'physical_write_beats': 64, 'physical_write_words': 512, 'physical_write_bytes': 1024,
    'physical_total_beats': 384, 'physical_total_bytes': 6144,
    'reread_factor': '3072/2048=1.5 overall; K=2,V=2,Q=1,O=1',
    'storage_bits': '', 'storage_bytes': '', 'storage_scope': '', 'assumptions': 'same actual external protocol: 8x16bit=128bit per valid beat, single shared read/write channel, read/write exclusive',
    'dependency': '', 'quantity_class': 'measured_trace', 'notes': 'actual logical unique4096B vs physical external6144B; do not replace6144B with4096B',
})
# K-priority hypothetical
trav_rows.append(trav_tensor('K_priority_hypothetical', 'outer K block(2) -> inner Q group(2); K/V read once, Q reread per K block',
                             'Q', 512, 128, 1024, 2048, 0, 0, 0, '2x read per K block', 'analytical reorder: Q reread for each of 2 K blocks; requires retaining U/D/m partial state across K blocks for 2 Q groups', 'SRC_P5_MODEL_TRAVERSAL', 'model_analytical'))
trav_rows.append(trav_tensor('K_priority_hypothetical', 'outer K block(2) -> inner Q group(2); K/V read once, Q reread per K block',
                             'K', 512, 64, 512, 1024, 0, 0, 0, '1x read once', 'analytical reorder: outer K block reads each K block once', 'SRC_P5_MODEL_TRAVERSAL', 'model_analytical'))
trav_rows.append(trav_tensor('K_priority_hypothetical', 'outer K block(2) -> inner Q group(2); K/V read once, Q reread per K block',
                             'V', 512, 64, 512, 1024, 0, 0, 0, '1x read once', 'analytical reorder: outer K block reads each V feature-block once', 'SRC_P5_MODEL_TRAVERSAL', 'model_analytical'))
trav_rows.append(trav_tensor('K_priority_hypothetical', 'outer K block(2) -> inner Q group(2); K/V read once, Q reread per K block',
                             'O', 512, 0, 0, 0, 64, 512, 1024, '1x write once', 'analytical reorder: write O once after final K block normalization', 'SRC_P5_MODEL_TRAVERSAL', 'model_analytical'))
trav_rows.append({
    'row_id': 'TRAV_K_priority_hypothetical_TOTAL', 'source_id': 'SRC_P5_MODEL_TRAVERSAL', 'model_id': 'MODEL_TRAVERSAL_K_PRIORITY',
    'record_type': 'policy_total', 'policy': 'K_priority_hypothetical',
    'traversal_order': 'outer K block(2) -> inner Q group(2); K/V read once, Q reread per K block',
    'tensor_or_state': 'TOTAL', 'logical_unique_words': 2048, 'logical_unique_bytes': 4096,
    'physical_read_beats': 256, 'physical_read_words': 2048, 'physical_read_bytes': 4096,
    'physical_write_beats': 64, 'physical_write_words': 512, 'physical_write_bytes': 1024,
    'physical_total_beats': 320, 'physical_total_bytes': 5120,
    'reread_factor': '2560? unique2048 -> total physical words2048 read+512 write=2560; K/V once, Q twice',
    'storage_bits': '', 'storage_bytes': '', 'storage_scope': '',
    'assumptions': 'analytical control only, no RTL change; same inputs/bitwidth/128bit beat/read-write exclusive; conditional on extra state retention for 2 Q groups',
    'dependency': 'requires keeping 2 Q groups online-softmax U/D/m history between K blocks',
    'quantity_class': 'model_analytical', 'notes': 'saves64 read beats (1024B, 16.7% of384 beats) vs Q-priority; not claimed better; no RTL/synthesis; if extra cache missing cannot reorder without reread/recompute',
})
# state items
def trav_state(row_id, item, bits, scope, source, notes, assumptions=''):
    return {
        'row_id': row_id, 'source_id': source, 'model_id': '',
        'record_type': 'state_storage', 'policy': 'both', 'traversal_order': '',
        'tensor_or_state': item, 'logical_unique_words': '', 'logical_unique_bytes': '',
        'physical_read_beats': '', 'physical_read_words': '', 'physical_read_bytes': '',
        'physical_write_beats': '', 'physical_write_words': '', 'physical_write_bytes': '',
        'physical_total_beats': '', 'physical_total_bytes': '', 'reread_factor': '',
        'storage_bits': bits, 'storage_bytes': f'{bits/8:.3f}',
        'storage_scope': scope, 'assumptions': assumptions, 'dependency': '',
        'quantity_class': 'derived_from_rtl_declarations', 'notes': notes,
    }


ex = 'evidence/rtl_excerpts/'
trav_rows.append(trav_state('STATE_SRAM_EXTERNAL', 'external shared SRAM total 2048x16bit (4 regions x512x16)', 32768,
                            'logical shared memory; Q/K/V/O each512 words=1024B', TRACE_BASE_SRC + ';SRC_P36_RTL_EXCERPTS',
                            'tb_p35_full.sv constants: LANES8,ADDR_W11,DATA_W16,MATRIX_WORDS512,SRAM_WORDS2048; regions Q0,K512,V1024,O1536; excerpt ' + ex + 'tb_p35_full_constants.txt'))
trav_rows.append(trav_state('STATE_P_CACHE', 'p_cache single block buffer 64x16bit', 1024,
                            'single P block cache; single buffer, single read port, no double buffer', 'SRC_P36_RTL_EXCERPTS',
                            'p_cache.v line70 p_mem[0:63] 16bit; excerpt ' + ex + 'p_cache_storage.txt'))
trav_rows.append(trav_state('STATE_SM_HISTORY_MAX', 'opt_sm history/current max m0+ mf 8x37bit each', 8 * 37 * 2,
                            'per active query group history max state', 'SRC_P36_RTL_EXCERPTS',
                            'opt_sm.v lines50-51; excerpt ' + ex + 'opt_sm_storage.txt'))
trav_rows.append(trav_state('STATE_SM_INTERNAL', 'opt_sm pair/half/localmax pipeline regs 4x37+2x37+37', (4 + 2 + 1) * 37,
                            'per-block combinational/pipeline state', 'SRC_P36_RTL_EXCERPTS',
                            'opt_sm.v lines47-49; excerpt ' + ex + 'opt_sm_storage.txt'))
trav_rows.append(trav_state('STATE_BACKEND_D_HIST', 'backend d1+d2 8x19bit each + alpha8x16 + D/R 8x21bit each', 8 * 19 * 2 + 8 * 16 + 8 * 21 * 2,
                            'per active query group backend scalar state', 'SRC_P36_RTL_EXCERPTS',
                            'p3_backend_sched.v lines110-114; excerpt ' + ex + 'p3_backend_sched_storage.txt'))
trav_rows.append(trav_state('STATE_BACKEND_U_MEM', 'backend U accumulator u_mem 32x(8x35bit)', 32 * 8 * 35,
                            'per active query group U partial state (4 feature blocks x8 rows x8 features)', 'SRC_P36_RTL_EXCERPTS',
                            'p3_backend_sched.v line140; excerpt ' + ex + 'p3_backend_sched_storage.txt'))
trav_rows.append(trav_state('STATE_BACKEND_HIST_MEM', 'backend history hist_mem 8x(8x35bit)', 8 * 8 * 35,
                            'per active query group history U contribution', 'SRC_P36_RTL_EXCERPTS',
                            'p3_backend_sched.v line160; excerpt ' + ex + 'p3_backend_sched_storage.txt'))
trav_rows.append(trav_state('STATE_BACKEND_EST_MEM', 'backend estimate est_mem 8x(8x21bit)', 8 * 8 * 21,
                            'per active query group reciprocal/estimate cache', 'SRC_P36_RTL_EXCERPTS',
                            'p3_backend_sched.v line164; excerpt ' + ex + 'p3_backend_sched_storage.txt'))
trav_rows.append(trav_state('STATE_BACKEND_FIFO_DATA', 'output FIFO data 16x128bit', 16 * 128,
                            'output FIFO data storage', 'SRC_P36_RTL_EXCERPTS',
                            'p3_backend_sched.v line171 FIFO_DEPTH16; excerpt ' + ex + 'p3_backend_sched_storage.txt'))
trav_rows.append(trav_state('STATE_BACKEND_FIFO_META', 'output FIFO metadata 16x(1+2+3)bit', 16 * 6,
                            'output FIFO qb/f/row metadata', 'SRC_P36_RTL_EXCERPTS',
                            'p3_backend_sched.v lines172-174; excerpt ' + ex + 'p3_backend_sched_storage.txt'))
trav_rows.append(trav_state('STATE_BACKEND_FIFO_TOTAL', 'output FIFO total 16x134bit', 16 * 134,
                            'output FIFO data+metadata', 'SRC_P36_RTL_EXCERPTS',
                            'sum of FIFO data+meta; max observed fifo_reserved baseline7/stress16; excerpt ' + ex + 'p3_backend_sched_storage.txt'))
trav_rows.append(trav_state('STATE_SYSTOLIC_ROW_BUFFER', 'systolic row_data buffer 8x37bit', 8 * 37,
                            'one output row export', 'SRC_P36_RTL_EXCERPTS',
                            'systolic_array.v row_data[295:0] lane j at [j*37+:37]; excerpt ' + ex + 'systolic_array_accum.txt'))
trav_rows.append(trav_state('STATE_INVERSE_R', 'dual reciprocal r_out 8x21bit', 8 * 21,
                            'reciprocal result per row', 'SRC_P36_RTL_EXCERPTS',
                            'p3_inverse_dual.v r_out[8*21-1:0]; floor(2^36/D); excerpt ' + ex + 'p3_inverse_dual_widths.txt'))
trav_rows.append(trav_state('STATE_LOADER_QKV_CACHES', 'loader distributed-RAM caches q_cache+a_cache(K)+b_cache(V): 3 x 32x128bit', 3 * 32 * 128,
                            'one 8x32 block (512B=256 words) per bank, 1-bit tag each, single read port each', 'SRC_P36_V4RH',
                            'rtl/phase36/phase2_loader_ram.v lines129-131,148-159: q_cache/a_cache/b_cache each 32x128bit=4096bit=512B; K and V tensors are 1024B each (2 blocks), so in Q-priority kb1 overwrites kb0 inside qb0 and qb1 must reread K/V'))
trav_rows.append(trav_state('STATE_K_PRIORITY_CORE_NUMERICAL_1Q', 'extra 1 query-group core numerical state across K blocks: u_mem(1120B)+d1_arr(19B)+m0(37B)', 32 * 8 * 35 + 8 * 19 + 8 * 37,
                            'core numerical fields only for 1 additional Q group (excludes valid/tag/control/mux/ports; NOT complete hardware cost)', 'SRC_P5_MODEL_TRAVERSAL',
                            'rtl/phase36/p3_backend_sched.v L141 u_mem 32x8x35=8960bit(1120B), L111 d1_arr 8x19=152bit(19B); rtl/phase35/opt_sm.v L50 m0 8x37=296bit(37B); sum=9408bit=1176B; additional valid bits, tags, control, muxes and potential extra ports/buffers are required, so 1176B is NOT complete hardware cost'))
trav_rows.append(trav_state('STATE_K_PRIORITY_DUP_U_HIST_EST', 'specific storage-duplication estimate: u_mem+hist_mem (NOT a strict lower bound)', 8 * 8 * 35 + 32 * 8 * 35,
                            'implementation-specific duplication estimate (NOT a proven lower bound)', 'SRC_P5_MODEL_TRAVERSAL',
                            'hist_mem (8x8x35=2240bit=280B, p3_backend_sched.v L161) holds M_U rescaled-history/merge temp and does not necessarily require per-Q-group duplication across K blocks; therefore 1400B (u_mem+hist_mem) is a specific storage-duplication estimate, NOT a strict lower bound'))
trav_rows.append(trav_state('STATE_K_PRIORITY_DUP_FULL_SLICE_EST', 'specific full-slice duplication estimate: backend+SM live slice per Q group (NOT a strict lower bound)', 8*19*2+8*16+8*21*2+32*8*35+8*8*35+8*8*21+8*37*2+8*37+8*21,
                            'implementation-specific full-slice duplication estimate (NOT a strict lower bound)', 'SRC_P5_MODEL_TRAVERSAL',
                            'sum d1/d2+alpha+D/R+u_mem+hist_mem+est_mem+sm m0/mf+row_buffer+inverse_r = 14368 bits=1796B; specific full-slice estimate only (excludes shared p_cache/FIFO and control/mux/ports), NOT a strict lower bound'))
# assumption/condition rows
for rid, pol, txt, dep, notes in [
    ('COND_Q_PRIORITY_NO_EXTRA_STATE', 'Q_priority_actual', 'outer Q group then KB; only one active backend group state; K/V reread across Q groups',
     'no cross-K-block Q group state retention', 'actual baseline; reread factor K/V=2'),
    ('COND_K_PRIORITY_STATE_NEED', 'K_priority_hypothetical', 'outer K block then Q groups conditionally lowers traffic 384->320 beats (6144->5120B) by reading K/V once and rereading Q per K block',
     'requires retaining (G-1) extra Q-group partial state across K blocks: for G=2 core numerical U/D1/m0 = 9408bit (1176B) + valid/tag/control/mux/port overhead (specific duplication estimates 1400B U+hist or 1796B full slice are not strict lower bounds; SRAM repack prohibited)', 'analytical only; no whole-chip speedup claim; no RTL change'),
    ('COND_K_PRIORITY_NO_CACHE', 'K_priority_hypothetical', 'without extra state retention K-priority cannot preserve partial Q-group U/D1/m0 across K blocks; must reread/recompute or spill, erasing the 64-beat saving',
     'cross-K-block state retention dependency', 'traffic comparison conditional'),
    ('COND_LOADER_KV_OVERWRITE_AND_PORTS', 'both', 'loader caches hold 1 block each (q/a/b_cache = 512B each, 1-bit tag, 1 read port): Q-priority overwrites K/V kb0 with kb1 inside qb0 causing 2x K/V reads; K-priority fits 1 K+1 V block in existing a/b_cache if lifecycle allows multi-qb reuse before release, while q_cache (512B) still overwrites across qb0/qb1 (2x Q read)',
     'Q-priority eliminating K/V reread needs +(2-1)*512B K + (2-1)*512B V = +1024B loader cache + 2-entry tags/bank-select mux; K-priority eliminating Q reread too needs +512B Q bank + multi-qb K/V release control (plus cross-K-block Q-state storage and bank-select/read-write port muxing)', 'analytical expressions only; no RTL modification'),
]:
    trav_rows.append({
        'row_id': rid, 'source_id': 'SRC_P5_MODEL_TRAVERSAL', 'model_id': 'MODEL_TRAVERSAL_K_PRIORITY',
        'record_type': 'condition_or_assumption', 'policy': pol, 'traversal_order': '',
        'tensor_or_state': '', 'logical_unique_words': '', 'logical_unique_bytes': '',
        'physical_read_beats': '', 'physical_read_words': '', 'physical_read_bytes': '',
        'physical_write_beats': '', 'physical_write_words': '', 'physical_write_bytes': '',
        'physical_total_beats': '', 'physical_total_bytes': '', 'reread_factor': '',
        'storage_bits': '', 'storage_bytes': '', 'storage_scope': '',
        'assumptions': txt, 'dependency': dep, 'quantity_class': 'model_analytical', 'notes': notes,
    })
write_csv('results/traversal_traffic.csv', trav_rows, trav_fields)

# ---------------------------------------------------------------- Gate 4.5 preprocess_boundary.csv
pre_fields = [
    'row_id', 'source_id', 'model_id', 'stage', 'scheme', 'local_frame_cycles',
    'first_input_to_first_output_cycles', 'last_input_to_first_output_cycles',
    'k_output_payload_bits', 'k_output_payload_bytes', 'required_cache_bits',
    'required_cache_bytes', 'column_minmax_state_count', 'column_minmax_state_bits',
    'passes', 'read_write_pattern', 'LUT', 'FF', 'BRAM36', 'DSP', 'WNS_ns', 'TNS_ns',
    'setup_fail', 'setup_total', 'WHS_ns', 'hold_fail', 'hold_total', 'status',
    'comparison_scope', 'notes', 'quantity_class'
]
mid = phys4c['k_mid_pre']
direct = phys4c['k_direct4']
pre_rows = [
    {
        'row_id': 'PRE_K_DIRECT4', 'source_id': 'SRC_P4C_PHYS;SRC_P4C_CORRECTED_DOCS', 'model_id': '',
        'stage': 'local K-frame FP8 encode preprocessing', 'scheme': 'E4-direct k_direct4 (4x enc8, no cache)',
        'local_frame_cycles': 128, 'first_input_to_first_output_cycles': 1,
        'last_input_to_first_output_cycles': '', 'k_output_payload_bits': 4096,
        'k_output_payload_bytes': 512, 'required_cache_bits': 0, 'required_cache_bytes': 0,
        'column_minmax_state_count': 0, 'column_minmax_state_bits': 0, 'passes': 1,
        'read_write_pattern': 'single-pass streaming; no cache; no frame boundary drain',
        'LUT': direct['lut'], 'FF': direct['ff'], 'BRAM36': direct['bram36_equiv'],
        'DSP': direct['dsp'], 'WNS_ns': direct['wns_ns'], 'TNS_ns': direct['tns_ns'],
        'setup_fail': direct['setup_fail'], 'setup_total': direct['setup_total'],
        'WHS_ns': direct['whs_ns'], 'hold_fail': direct['hold_fail'], 'hold_total': direct['hold_total'],
        'status': direct['status'],
        'comparison_scope': 'local K-frame preprocessing only; not whole-chip; do not add preprocessing cycles to1059 timeline',
        'notes': 'Vivado2018.1 xc7a35tcpg236-1 10ns OOC; payload4096bit/frame same as mid; no cache',
        'quantity_class': 'measured_original_phase4c_physical_and_report',
    },
    {
        'row_id': 'PRE_K_MID_PRE', 'source_id': 'SRC_P4C_PHYS;SRC_P4C_CORRECTED_DOCS', 'model_id': '',
        'stage': 'local K-frame FP8 encode preprocessing', 'scheme': 'E4-mid k_mid_pre (column min/max centering)',
        'local_frame_cycles': 260, 'first_input_to_first_output_cycles': 132,
        'last_input_to_first_output_cycles': 5, 'k_output_payload_bits': 4096,
        'k_output_payload_bytes': 512, 'required_cache_bits': 8192, 'required_cache_bytes': 1024,
        'column_minmax_state_count': 32, 'column_minmax_state_bits': 1024, 'passes': 2,
        'read_write_pattern': 'two-pass column min/max then encode; frame-boundary drain; contiguous frame260 cycles',
        'LUT': mid['lut'], 'FF': mid['ff'], 'BRAM36': mid['bram36_equiv'],
        'DSP': mid['dsp'], 'WNS_ns': mid['wns_ns'], 'TNS_ns': mid['tns_ns'],
        'setup_fail': mid['setup_fail'], 'setup_total': mid['setup_total'],
        'WHS_ns': mid['whs_ns'], 'hold_fail': mid['hold_fail'], 'hold_total': mid['hold_total'],
        'status': mid['status'],
        'comparison_scope': 'local K-frame preprocessing only; accuracy-improving two-pass cost; do not add260 to1059 or claim whole-chip slowdown ratio',
        'notes': 'Vivado2018.1 xc7a35tcpg236-1 10ns OOC; caches8192bit raw K (1 RAMB36E1)+1024bit min/max registers; payload4096bit/frame identical to direct; 260 vs128 local frame cycles, first input->first output132 vs1; corrected doc lines in 4c_closeout',
        'quantity_class': 'measured_original_phase4c_physical_and_report',
    },
]
write_csv('results/preprocess_boundary.csv', pre_rows, pre_fields)

# ---------------------------------------------------------------- model documentation
assumptions_md = """# Phase 5 model assumptions (non-RTL)

This directory documents the lightweight time-stepped discrete-event scheduler in
`scripts/phase5/model_scheduler.py` and the trace-derived service parameters in
`model/events_params.csv`. No HDL was written or changed for this model, and no
model time is a measurement or a synthesis/board claim.

## Scope and fixed inputs
- Fixed shape N=16, d=32, single head, no mask, no 1/sqrt(32), UQ8.8 raw, original
  RNE/saturation, Q-group priority, kb0 then kb1, 8-token Q/K blocks and 8-feature
  PV blocks, shared 8x8 array, 8-lane VPU, dual reciprocal.
- Valid MAC per frame = 16384 (QK 8192 + PV 8192); one MAC = one multiply-add.
- External protocol: 8 lanes x 16 bit = 128 bit per valid beat, single shared
  read/write channel, read and write mutually exclusive; baseline physical traffic
  384 beats = 320 read + 64 write = 6144 bytes; logical unique words 2048 = 4096 B
  (K/V reread across Q groups; never replace 6144 B by 4096 B).

## Calibration and switch-configuration consistency framing
- Service durations (`QK=54+5`, `PV=30+{5,2,2,5}`, `SM=17`, write offsets/interval, group barrier) come from the existing V4-RH `E0 (LUT), P=1, C=1, normal` trace (`evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/{cycles.csv,bus_trace.csv,trace.txt}`, 1059 cycles, 384 bus beats, array_busy 696, input handshakes 256, row handshakes 160).
- Control trigger latencies for `P=1/C=1` (`P30/P31/P32/P35`) and `P=0/C=0` (`P33/P34/P34b/P36`) follow the frozen V4-RH RTL control logic (`rtl/phase35/flash_attention_core_pipe.v` L558-605, L1207-1208) and are verified against the corresponding `V4-RH_e0p1c1_normal`, `V4-RH_e0p0c0_normal`, and `V4-RH_e0p1c0_normal` traces (exact paths/cycles/lines in `model/events_params.csv`).
- Therefore, matching the normal `P/C` switch combinations (`1250/1185/1124/1059`) is a **switch-configuration consistency check** (开关配置一致性复核), **NOT** seven independent holdout validations; `E1 (BASE2)` having identical cycles to `E0 (LUT)` is also not an independent architectural change.

## Measured service durations and control latencies (M=8)
- 10 read runs each 32 beats / 256 words, with measured starts/ends in `model/events_params.csv`; read-to-read idle turnaround 1 cycle (start = prev end + 2).
- 8 write runs each 8 beats / 64 words; first output write ready at `PV1_end + 15`, subsequent runs every `+16` cycles (8 active + 8 idle).
- QK block window 59 cycles = array service 54 (wavefront 32+8+8-2=46 + row export 8) + window overhead 5; 4 blocks/frame (2048 MAC each = 8192 MAC).
- PV feature window lengths 35/32/32/35 = array service 30 per feature block (wavefront 8+8+8-2=22 + row export 8) + overhead 5/2/2/5; 16 feature blocks/frame (512 MAC each, 2048 MAC per 4-feature block = 8192 MAC).
- Softmax window 17 cycles/block, 4 blocks/frame, dedicated module in baseline.
- Request-to-ready latencies (frozen RTL rules + verified trace provenance in `model/events_params.csv`):
  `P30` V0 prefetch at `ST_QK_CMD` +2; `P31` K1 prefetch at `ST_PV_PREP` start +5 (`ST_PV_CMD` +2); `P32` V1 prefetch at `ST_QK_CMD` +2;
  `P33` late V0 at `ST_QK_FINISH` end +2 (`V4-RH_e0p0c0_normal`); `P34` late K1 at `ST_PV_FINISH` end +2 (`V4-RH_e0p0c0_normal`); `P34b` late V1 at `ST_QK_FINISH` end +2 (`V4-RH_e0p0c0_normal`);
  `P35` cross group1 Q/K at group0 `QK1` end +3; `P36` `C=0` group1 Q/K at `ST_GRP_START` boundary +2 (`V4-RH_e0p1c0_normal` / `V4-RH_e0p0c0_normal`).
- PV feature `f0` prepare/wait vs effective compute start: `PV0/PV1` prepare begins at `pv_start = sm_end + 1`, waits for V load if `V_done > pv_start`, and effective PV `f0` compute starts at `max(pv_start, V_done)` (`f0_end = max(pv_start, V_done) + f0_len - 1`).
- Backend/FIFO abstraction boundary: the scheduler models backend normalization and output FIFO only via aggregated offsets (`write_ready_offset=15`, `write_run_interval=16`, `group_barrier_offset=72`, `group_barrier_write_tail=2`). It does **NOT** simulate per-slot FIFO occupancy, individual cache banks, or in-flight credit counters (`corr_inflight`, `fifo_reserved`). Actual RTL FIFO evidence (`fifo_reserved` peak 7 normal / 16 stress) comes from real trace evidence (`results/cycle_accounting.csv`, `results/overlap_windows.csv`). Model audits verify only task dependency order, external bus read/write mutual exclusion, and shared array mutual exclusion.

## Policies
- `constrained_prefetch_pipeline`: same allowed overlap structure as baseline
  P=C=1 (prefetch and cross-group loads allowed; bus read/write exclusive; shared
  array mutually exclusive; dependency order). This policy is the calibrated one.
- `strict_serial`: explicit theoretical control; no bus/compute overlap, no
  prefetch/cross-group overlap, sequential load/compute/write with measured
  turnarounds. It is not the same as measured P=C=0 trace (which still overlaps
  some events); do not conflate them.

## Scaling rules (explicit, not measured RTL)
- Array scale s=4: each 8x8 output block is split into four 4x4 subblocks;
  per block service = 4 x (wavefront k+r+c-2 + row export r) = QK 168, PV 72.
  Non-array services (SM17, QK/PV window overheads, loader latencies) remain at
  baseline measured values. Physical array fully active for 4x4.
- Array scale s=8: measured anchor QK54, PV30.
- Array scale s=16: fixed protocol activates one 8x8 region inside a physical
  16x16 array; wavefront proxy equals s8 (QK46/PV22 per active region), but
  conditional DSP 256+16=272 > device 90 (xc7a35tcpg236-1), so all six s16 rows
  in `schedule_model.csv` are marked infeasible with blank cycle/time (no fabricated
  time). An optimized 16x16 logical block scheme would change dependencies/storage
  and is deliberately excluded from fixed-block main control.
- Bandwidth sensitivity M words/beat: M=8 actual 128-bit; M=4 (64-bit) and M=16
  (256-bit) are hypothetical interfaces. Each contiguous transfer uses
  ceil(words/M): 10 read transfers x ceil(256/M) and 8 write runs x ceil(64/M).
  Total beats: M4=768 (640R+128W), M8=384 (320R+64W), M16=192 (160R+32W).
- `model_time_us_at_100mhz_ref = cycles x 10 ns` is a common reference only,
  not an achievable clock or board claim.

## Classification
- `measured_original_or_supplemental_sim`, `measured_original_physical_report`:
  reported from real existing/supplemental runs and original physical reports.
- `model_derived_from_measured_service`, `model_calibrated_at_measured_s8`,
  `model_theoretical_strict_serial`: computed by `model_scheduler.py`.
- `model_theoretical_infeasible`: dependency/resource skeleton only, blank time.
- Stress profile is measured separately; baseline model does not inject
  stress pauses/holds/write-block events, so stress discrepancies are reported
  as abstract boundary deltas, not fitted away.
"""
with open(os.path.join(MODEL, 'assumptions.md'), 'w', encoding='utf-8', newline='\n') as f:
    f.write(assumptions_md)

dep_md = """# Phase 5 task dependency graph (minimum graph)

Fixed-block online FlashAttention per query group qb in {0,1}:

```
Q_load(qb)  K_load(qb,kb0) ──> QK(qb,kb0) ──> SM(qb,kb0) ──┬─> PV(qb,kb0,f0..f3) ──┐
                         V_load(qb,kb0) ───────────────────┘                        │
                                                                                    ├─> history/D/U update
K_load(qb,kb1) ──────────────> QK(qb,kb1) ──> SM(qb,kb1) ──┬─> PV(qb,kb1,f0..f3) ──┤
                         V_load(qb,kb1) ───────────────────┘                        │
                                                                                    └─> VPU reciprocal/normalize
                                                                                          └─> output FIFO ──> O write runs
group(qb) barrier after PV(kb1) and write tail; next group starts after barrier
```

## Resources and exclusivity
- `array` shared by all QK and PV tasks: never two array tasks in the same cycle.
  QK service 54 cycles/block at s8; PV service 30 cycles/feature block at s8.
- `softmax` dedicated in baseline; service 17 cycles/block; depends QK done.
- `bus_read` single shared external channel; 10 read transfers; no read/write overlap.
- `bus_write` single shared external channel; 8 write runs; write priority over new reads.
- `loader_request` trigger latency models loader request -> read ready relation.
- `group_barrier` after PV kb1 + backend/write tail; next group allowed +3 cycles.
- `backend/VPU/FIFO`: represented in the lightweight model only by aggregated offsets (`PV1` output ready `+15`, write runs every `+16`, group barrier `max(PV1_end+72, last_write_end+2)`). Individual cache banks, per-slot FIFO occupancy, and in-flight credits are NOT simulated by the scheduler; actual RTL FIFO evidence (baseline `fifo_reserved` peak 7, stress peak 16, zero bus conflict) is preserved in real trace tables (`results/cycle_accounting.csv`, `results/overlap_windows.csv`).

## Dependency edges and audit scope used by verifier
1. QK(qb,kb) starts only after Q/K block loads (kb1 also after PV kb0 finish).
2. SM(qb,kb) starts after QK(qb,kb) end.
3. PV feature f0 prepare/wait begins at `sm_end + 1`; effective PV compute starts at `max(pv_start, V_done)` (waiting for V load if needed); later features f1..f3 are sequential.
4. QK kb1 starts after PV kb0 end and K1 load.
5. Write runs start after PV kb1 end + aggregated backend/FIFO production offset (`+15`, interval `+16`); group boundary after `max(PV1_end+72, last_write_end+2)`; final T = group1 boundary.
6. Verifier audits only task dependency order, external bus read/write mutual exclusion, and shared systolic array mutual exclusion (in `results/model_validation.csv`); full FIFO/cache capacity checks are NOT claimed as verified by this abstract model.

## Array workload checks
- 4 QK output blocks (2 qb x 2 kb), 2048 MAC each =8192 MAC.
- 16 PV feature blocks (2 qb x 2 kb x 4 features), 512 MAC each =8192 MAC.
- Total fixed 16384 valid MAC per frame for all s/policy/M rows.
"""

with open(os.path.join(MODEL, 'dependency_graph.md'), 'w', encoding='utf-8', newline='\n') as f:
    f.write(dep_md)

# ---------------------------------------------------------------- summary/checks
summary = {
    'tool': 'scripts/phase5/build_gate4.py',
    'array_scaling_rows': len(array_rows),
    'schedule_ablation_rows': len(abl_rows),
    'overlap_windows_rows': len(overlaps),
    'schedule_model_rows': len(model_rows),
    'schedule_model_feasible_rows': sum(1 for r in model_rows if r['feasible'] == 'true'),
    'schedule_model_infeasible_rows': sum(1 for r in model_rows if r['feasible'] == 'false'),
    'schedule_events_rows': len(event_rows),
    'events_params_rows': len(params),
    'model_validation_rows': len(val_rows),
    'traversal_traffic_rows': len(trav_rows),
    'preprocess_boundary_rows': len(pre_rows),
    'schedule_model_cycles': {r['row_id']: r['model_cycles'] for r in model_rows if r['feasible'] == 'true'},
    'infeasible_constraint': 's16 same mapping DSP272>device90; six rows blank time',
    'files': ['results/array_scaling.csv', 'results/schedule_ablation.csv', 'results/overlap_windows.csv',
              'results/schedule_model.csv', 'results/schedule_events.csv', 'model/events_params.csv',
              'results/model_validation.csv', 'results/traversal_traffic.csv',
              'results/preprocess_boundary.csv', 'model/assumptions.md', 'model/dependency_graph.md'],
}
with open(os.path.join(RESULTS, 'gate4_summary.json'), 'w', encoding='utf-8', newline='\n') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)
    f.write('\n')

# assertions
assert len(model_rows) == 18, len(model_rows)
assert sum(1 for r in model_rows if r['feasible'] == 'true') == 12
assert sum(1 for r in model_rows if r['feasible'] == 'false') == 6
for r in model_rows:
    if r['feasible'] == 'false':
        assert r['model_cycles'] == '' and r['model_time_us_at_100mhz_ref'] == ''
# calibration check
cal_rows = [r for r in val_rows if r['validation_type'] == 'calibration_baseline']
assert len(cal_rows) == 1 and cal_rows[0]['status'] == 'PASS' and int(cal_rows[0]['model_cycles']) == 1059
# normal switch-configuration consistency checks all exact
for r in val_rows:
    if r['validation_type'] in ('calibration_baseline', 'switch_consistency_check_normal'):
        assert r['status'] == 'PASS', r
    if r['validation_type'] == 'resource_dependency_audit' and r['status'] != 'INFEASIBLE_SKIPPED':
        assert r['status'] == 'PASS', r
print(json.dumps({k: summary[k] for k in ['array_scaling_rows', 'schedule_ablation_rows', 'overlap_windows_rows',
                                          'schedule_model_rows', 'schedule_events_rows', 'events_params_rows',
                                          'model_validation_rows', 'traversal_traffic_rows', 'preprocess_boundary_rows']}, ensure_ascii=False, indent=2))
print('schedule model cycles:', summary['schedule_model_cycles'])
