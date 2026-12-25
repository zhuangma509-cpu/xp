#!/usr/bin/env python3
"""Gate G3 (Phase 5A): Softmax operator ledger, Exp real-data comparison,
and analytical array-reuse model.  No RTL and no new simulation."""
import csv, json, os, re, sys
from pathlib import Path
import numpy as np

PKG = Path(__file__).resolve().parents[2]
EV = PKG / 'evidence'
RES = PKG / 'results'
REP = PKG / 'reports'
MOD = PKG / 'model'
for d in (RES, REP, MOD):
    d.mkdir(parents=True, exist_ok=True)

def readcsv(p):
    with open(p, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))

def writecsv(p, rows, fields):
    with open(p, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in fields})

def kvfile(p):
    out = {}
    for line in Path(p).read_text().splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    return out

BASE_DIR = EV / 'traces/existing/V4-RH_icarus_sample_e0p1c1_normal'
STRESS_DIR = EV / 'traces/existing/V4-RH_icarus_sample_e0p1c1_stress'
base_sum = kvfile(BASE_DIR / 'summary.txt')
stress_sum = kvfile(STRESS_DIR / 'summary.txt')

def parse_sm(trace_path):
    rows = []
    for ln, line in enumerate(Path(trace_path).read_text().splitlines(), 1):
        if line.startswith('SM '):
            t = line.split()
            rows.append(dict(line_no=ln, timestamp=int(t[1]), qb=int(t[2]), kb=int(t[3]),
                             row=int(t[4]), m0=int(t[5], 16), mf=int(t[6], 16),
                             alpha=int(t[7], 16), bypass=int(t[8]), dblock=int(t[9], 16),
                             p=[int(x, 16) for x in t[10:18]]))
    return rows

sm_base = parse_sm(BASE_DIR / 'trace.txt')
sm_stress = parse_sm(STRESS_DIR / 'trace.txt')
assert len(sm_base) == 32 and len(sm_stress) == 32
assert all(sum(r['p']) == r['dblock'] for r in sm_base + sm_stress)

allp_base = [x for r in sm_base for x in r['p']]
allp_stress = [x for r in sm_stress for x in r['p']]
p_stats = dict(
    base_rows=len(sm_base),
    base_p_count=len(allp_base),
    base_p_zero=sum(1 for x in allp_base if x == 0),
    base_p_one=sum(1 for x in allp_base if x == 0x8000),
    base_p_min=min(allp_base), base_p_max=max(allp_base),
    base_p_sum=sum(allp_base),
    base_row_sum_max=max(r['dblock'] for r in sm_base),
    base_bypass_rows=sum(r['bypass'] for r in sm_base),
    base_alpha_zero=sum(1 for r in sm_base if r['alpha'] == 0),
    base_alpha_one=sum(1 for r in sm_base if r['alpha'] == 0x8000),
    base_alpha_other=sum(1 for r in sm_base if r['alpha'] not in (0, 0x8000)),
    base_alpha_values=sorted(set(r['alpha'] for r in sm_base if r['alpha'] not in (0, 0x8000))),
    dblock_eq_sum_mismatches=sum(1 for r in sm_base if sum(r['p']) != r['dblock']),
    stress_rows=len(sm_stress),
    stress_p_count=len(allp_stress),
    stress_dblock_eq_sum_mismatches=sum(1 for r in sm_stress if sum(r['p']) != r['dblock']),
    stress_bypass_rows=sum(r['bypass'] for r in sm_stress),
    stress_p_max=max(allp_stress), stress_p_sum=sum(allp_stress),
)

# Independent exactness / width checks for mapping each 8-term P row sum to P*1.
checks = []
def add_check(rid, desc, p, expected, width_bits=37):
    exact_sum = int(sum(p))
    ones1 = exact_sum
    ones15 = (exact_sum << 15)
    ok = (ones1 == expected and ones15 == (expected << 15) and ones1 < (1 << 36) and ones15 < (1 << 36))
    checks.append(dict(check_id=rid, description=desc, p_values=' '.join(str(x) for x in p),
                       expected_exact_sum=expected, ones1_accumulator_sum=ones1,
                       ones_0x8000_accumulator_sum=ones15, ones1_shift_exact=ones1,
                       ones15_shift15_exact=ones15 >> 15,
                       rtl_dblock_matches=(ones1 == expected), accumulator_width_bits=width_bits,
                       max_positive_signed37=(1 << 36) - 1, fits_positive_signed37=ok,
                       source_id='SRC_P5_TRACE_BASE_P1C1', model_id='MODEL_SOFTMAX_REUSE_V1'))
add_check('EXT_ZERO', 'all-zero P row', [0]*8, 0)
add_check('EXT_MAX', 'all-max P row (8*0x8000)', [0x8000]*8, 8*0x8000)
add_check('EXT_MIXED', 'mixed extremes 0,0x8000,1,2', [0,0x8000,1,2,0x8000,0,0x7fff,0x4000], 0+0x8000+1+2+0x8000+0+0x7fff+0x4000)
for i, r in enumerate(sm_base):
    add_check(f'ACT_ROW_{i:02d}', f"actual baseline SM block row qb{r['qb']} kb{r['kb']} row{r['row']} trace line {r['line_no']}", r['p'], r['dblock'])
assert all(c['rtl_dblock_matches'] and c['fits_positive_signed37'] for c in checks)
writecsv(RES / 'softmax_p_checks.csv', checks,
         ['check_id','description','p_values','expected_exact_sum','ones1_accumulator_sum',
          'ones_0x8000_accumulator_sum','ones1_shift_exact','ones15_shift15_exact',
          'rtl_dblock_matches','accumulator_width_bits','max_positive_signed37','fits_positive_signed37',
          'source_id','model_id'])

# ---------------- softmax_ops.csv ----------------
ops_fields = ['operator_id','stage','math_expression','input_width_bits','output_width_bits',
              'op_count_per_frame','count_definition','existing_unit','issue_granularity',
              'actual_issue_counts','actual_bypass_pause_or_stall','measured_window_or_span_cycles',
              'reuse_condition','extra_support_needed','resource_impact','latency_impact',
              'accuracy_impact','data_classification','source_id','evidence_path','notes']
ops = []
def op(**kw):
    d = dict(data_classification='measured_rtl_workload', source_id='SRC_P5_TRACE_BASE_P1C1',
             evidence_path='evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/{summary.txt,trace.txt}; evidence/phase36/phase36_matrix.csv')
    d.update(kw)
    ops.append(d)

op(operator_id='OP01_QK_MAC', stage='QK', math_expression='S[q,k]=sum_{d=0..31} Q[q,d]*K[k,d], UQ8.8 integer accumulate',
   input_width_bits='16x16', output_width_bits='37', op_count_per_frame=8192,
   count_definition='4 blocks (2 qb x 2 kb) x 8 query rows x 8 keys x 32 inner features = 8192 valid MAC',
   existing_unit='shared 8x8 systolic array (u_array), QK mode', issue_granularity='8x8 output block; 32 input beats + 14 fill/drain advances',
   actual_issue_counts='4 QK blocks; 32 array row-export rows; ev_qk=32 events; baseline array_in_hs=256 total QK+PV',
   actual_bypass_pause_or_stall='baseline normal pause=0; stress array_pause=3 cycles',
   measured_window_or_span_cycles='4 QK state spans: 59 cycles each =236 cycles inclusive (see critical_windows.csv)',
   reuse_condition='already on array; no Softmax-specific reuse question',
   extra_support_needed='none baseline', resource_impact='8x8 DSP array shared', latency_impact='236 cycles state spans incl stream/collect/finish',
   accuracy_impact='exact 37-bit integer accumulation (given input widths)',
   notes='Baseline array_busy=696 includes QK/PV fill/drain/pause; 16384 valid MAC=QK8192+PV8192')
op(operator_id='OP02_PV_MAC', stage='PV', math_expression='U[q,f]+=sum_{k=0..7} P[q,k]*V[k,f] per key block (kb0 write, kb1 merge)',
   input_width_bits='16x16', output_width_bits='37', op_count_per_frame=8192,
   count_definition='16 8x8 output blocks (2 qb x 2 kb x 4 feature blocks) x 8 inner keys x 64 output = 8192 valid MAC',
   existing_unit='shared 8x8 systolic array (u_array), PV mode', issue_granularity='8x8 output block inner length 8; 8 input beats + 14 drain advances per block',
   actual_issue_counts='16 PV blocks; ev_pv=128 events; 16 8x8 output blocks total; PV state spans 4 feature blocks per qb/kb',
   actual_bypass_pause_or_stall='wait pv_hist_ok during kb1 until hist U ready; baseline A_SM=0, SM output not array busy',
   measured_window_or_span_cycles='16 PV feature-block spans per frame: e.g qb0kb0 35/32/32/35; all 16 spans sum in critical_windows.csv',
   reuse_condition='already on array', extra_support_needed='none baseline', resource_impact='same array as QK, mutually exclusive',
   latency_impact='depends on P cache fill and history U merge before kb1 PV',
   accuracy_impact='integer P*V accumulate; kb1 adds history U in backend 35-bit merge',
   notes='PV block count in scheduling model is 16 8x8 blocks with K=8')
op(operator_id='OP03_ROW_MAX_TREE', stage='Softmax max', math_expression='localmax[r]=max_{c=0..7} S[r,c]; 8->4->2->1 pairwise max tree per row',
   input_width_bits='37', output_width_bits='37', op_count_per_frame=224,
   count_definition='4 Score blocks x 8 rows x 7 comparisons = 224 37-bit max comparisons',
   existing_unit='opt_sm max-reduction tree (pairs[4]->halves[2]->localmax, 3 pipeline stages)', issue_granularity='8 score rows captured in parallel per block; 1 block capture/ready handshake',
   actual_issue_counts='4 captures (sm_start_fire=4); 32 SM output rows; 4 block ready handshakes; score rows per capture 8',
   actual_bypass_pause_or_stall='pipeline stages mv[0..2]; baseline SM spans 17 cycles/block; stress SM hold 3 cycles',
   measured_window_or_span_cycles='SM state spans baseline 17 cycles per block x4 =68 cycles total (see critical_windows.csv)',
   reuse_condition='max comparator not a multiply-add; array PE computes multiply-accumulate only, no max/select path; would need PE comparator/mux and cross-row reduction, not beneficial',
   extra_support_needed='PE compare/select network or extra reduction; not present',
   resource_impact='small 37-bit comparator tree in SM; array cannot reuse MAC for compare',
   latency_impact='3-stage tree; fits inside 17-cycle SM block span',
   accuracy_impact='exact integer max (37-bit), no approximation',
   source_id='SRC_P5_TRACE_BASE_P1C1',
   evidence_path='rtl/phase35/opt_sm.v; evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/{summary.txt,trace.txt}',
   notes='37-bit score width; max tree levels 8->4 (4),4->2 (2),2->1 (1)')
op(operator_id='OP04_HIST_MAX', stage='Softmax history max', math_expression='mf[r]=kb==0 ? localmax[r] : max(m0[r], localmax[r])',
   input_width_bits='37', output_width_bits='37', op_count_per_frame=16,
   count_definition='2 qb x 8 rows x 1 compare on kb1 only = 16 max comparisons; kb0 just copies localmax to m0',
   existing_unit='opt_sm capture/max pipeline (m0/mf registers)', issue_granularity='row-wise per block, committed at mv[2]',
   actual_issue_counts='16 kb1 rows; m0 history 8 rows per qb retained across kb',
   actual_bypass_pause_or_stall='none', measured_window_or_span_cycles='included in 4x17 SM spans',
   reuse_condition='comparator, not MAC; array unsuitable without comparator path',
   extra_support_needed='none baseline', resource_impact='8x37 m0 + 8x37 mf registers per SM',
   latency_impact='on max-tree output stage', accuracy_impact='exact; establishes nonnegative m-S difference',
   evidence_path='rtl/phase35/opt_sm.v; evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/trace.txt',
   notes='actual bypass rows (old==fin) = 10 of 32 SM rows in baseline; stress also 10; bypass means alpha=1.0 (0x8000) but P Exp still issued')
op(operator_id='OP05_DIFF', stage='Softmax exp input diff', math_expression='d = mf[r]-S[r,c] for P weights (256); d=mf[r]-m0[r] for alpha (16 kb1 rows); unsigned 37-bit nonnegative',
   input_width_bits='37', output_width_bits='37', op_count_per_frame=272,
   count_definition='32 P rows x8 =256 P differences +2 qb x8=16 alpha differences =272 subtractions (same count as Exp scalars)',
   existing_unit='opt_sm combinational dif mux feeding 8 Exp lanes', issue_granularity='8 differences per beat (one row batch)',
   actual_issue_counts='34 eight-lane beats (32 P +2 alpha); baseline trace dif values nonnegative by construction',
   actual_bypass_pause_or_stall='stall freezes all stage registers via ce', measured_window_or_span_cycles='aligned with34 Exp issue batches inside4x17 SM spans',
   reuse_condition='subtraction/nonnegative clamp; array adds via MAC with -1 multiplier but only 1 output col, poor utilization and needs sign/D-width mapping',
   extra_support_needed='array mode/control and negative operand handling if mapped; baseline SM subtractor cheaper',
   resource_impact='37-bit subtractors in SM', latency_impact='combinational before Exp pipeline',
   accuracy_impact='exact 37-bit subtraction; mf>=S guaranteed by max',
   evidence_path='rtl/phase35/opt_sm.v; evidence/traces/existing/V4-RH_icarus_sample_e0p1c1_normal/trace.txt',
   notes='P diff uses mf-S (not m0-S on kb1); alpha diff uses mf-m0; both nonnegative')
op(operator_id='OP06_EXP', stage='Softmax Exp', math_expression='P[r,c]=exp(-(d/65536)) approximated to 16-bit UQ1.15 (0..0x8000) per scalar; alpha=exp(-(mf-m0)/65536)',
   input_width_bits='37', output_width_bits='16', op_count_per_frame=272,
   count_definition='256 P weights + 16 alpha values = 272 scalar Exp evaluations; 34 eight-lane issue batches (2 alpha batches +32 P batches)',
   existing_unit='8 parallel opt_exp_lane pipelines (E0 LUT or E1 BASE2), shared across both query groups', issue_granularity='one row = 8 scalar Exp lanes per beat; 4-stage clock-enabled pipeline; kb0 8 P batches, kb1 1 alpha+8 P batches = 9',
   actual_issue_counts='sm_txn_go=4, sm_txn_alpha=2, sm_txn_p=32, sm_grp0_exp=17, sm_grp1_exp=17, total34 issue batches; 32 SM output rows x8 lanes=256 P plus 2 alpha rows x8=16 =272',
   actual_bypass_pause_or_stall='SM output bypass tag10 rows (alpha=1.0), but all 34 batches still issue; baseline no stall; stress SM hold3 cycles; pipeline ce freezes on backpressure',
   measured_window_or_span_cycles='SM state 68 cycles total; wall span 17 cycles per block even though34 batches at 8 lanes; 4-stage lane pipeline plus max tree/ready overhead; not 272/64 array cycles',
   reuse_condition='exp is table/ROM + multiply/shift (BASE2) or direct LUT interpolation (LUT), not multiply-accumulate; array MAC cannot natively compute exp; mapping on array would be LUT lookup not PE MAC and wastes array',
   extra_support_needed='would require table/core per PE or extra functional unit; not a simple reuse',
   resource_impact='E0 LUT 14853 LUT total OOC Phase361 vs E1 BASE2 15793 LUT (+940 LUT), FF +136 (24237->24373), BRAM4 both, DSP80 both; Exp ROMs internal; no dedicated DSP for E0/E1 (use_dsp=no BASE2 product)',
   latency_impact='both E0/E1 4 stages, II=1 per 8-lane beat; functional frame cycles identical 1059 normal/1233 stress in phase36 matrix; different input latency not inferred from different stimuli',
   accuracy_impact='E0 LUT max abs 1.556e-2 UQ1.15, MAE5.114e-4 uniform scan; E1 BASE2 max abs1.359e-3, MAE4.619e-5; full152 output vs O64 REF MAE LUT1.0896e-3 vs BASE2 6.749e-4; P95 per-case MAE in exp_comparison',
   evidence_path='rtl/phase35/opt_exp_lane.v, opt_sm.v; evidence/traces/.../summary.txt; evidence/phase4a/exp4a.csv; evidence/phase361/metrics361.csv',
   notes='Trace baseline: 10 rows alpha=0x8000 (bypass tag),6 alpha_other,16 kb0 alpha=0; Exp still computes. Do not interpret 272/64 array lanes as achievable array cycles.')
op(operator_id='OP07_BLOCK_DENOM_SUM', stage='Softmax denom', math_expression='dblock[r]=sum_{c=0..7} P[r,c], exact unsigned 16-bit sum into 19-bit block row denominator',
   input_width_bits='16', output_width_bits='19', op_count_per_frame=32,
   count_definition='32 row sums (4 blocks x8 rows); each reduces8 16-bit P terms -> 19-bit exact sum (7 binary adds/row equivalent224 adds, RTL sum8 combinational loop)',
   existing_unit='opt_sm sum8 combinational function at Exp output capture (ps register)', issue_granularity='8 P lanes summed per output row',
   actual_issue_counts='sm_txn_p=32 output P row batches; trace32 SM rows; dblock==sum(P) checked 0 mismatches; max row sum=147143 baseline; theoretical max8*32768=262144',
   actual_bypass_pause_or_stall='same ce freeze as Exp; stress 3 stall cycles', measured_window_or_span_cycles='within 17-cycle SM block span; no extra issue cycle, ps captured with pr',
   reuse_condition='A1 P*1 array mapping candidate: 4 blocks x(8x8 P times 8x1 ones) =256 MAC, only one output column active of8; requires P matrix as array input and separate result capture; original dedicated tree can remain',
   extra_support_needed='array opcode/mode for P*1 or ones operand, result routing, extra P read beats; see softmax_reuse_model',
   resource_impact='original sum8 is combinational adders in SM; array reuse adds control/mux/buffer but shares existing DSP array; cannot arbitrarily subtract LUT tree',
   latency_impact='original adds0 wall cycles; P*1 proxy 15-cycle wavefront/block serial or hideable only conditionally; see model',
   accuracy_impact='exact sum if array37-bit accumulator and 16-bit P loaded; ones=1 exact, ones=0x8000 shift>>15 exact',
   evidence_path='rtl/phase35/opt_sm.v; results/softmax_p_checks.csv',
   notes='No ninth column needed: one column yields8 row sums over8 k MACs; active output col fraction1/8')
op(operator_id='OP08_DENOM_HIST_RESCALE', stage='D history rescale', math_expression='D_out[r]=RNE(D1[r]*alpha[r]/2^14) aligned with 2*D2[r] (D1 block summary, D2 second-block/history denominator, alpha UQ1.15)',
   input_width_bits='19/16 ->21', output_width_bits='21', op_count_per_frame=16,
   count_definition='2 qb x8 rows =16 scalar denominator history-correction row ops; VPU mode0 issued one beat/group (2 beats x8 lanes)',
   existing_unit='shared 8-lane VPU mode0 (D_RESCALE) with 35x21 multipliers, RNE and range check', issue_granularity='one 8-lane beat per qb after all kb1 dblocks registered',
   actual_issue_counts='vpu_beats_mode0=2; inv_tx=2; alpha values6 non-1 of16 kb1 rows,10 alpha1 bypass; alpha0 rows belong kb0 (not used in D rescale)',
   actual_bypass_pause_or_stall='alpha==0 or alpha==32768 bypass lanes forced0 input but pipeline timing kept; no stalls baseline; stress pipeline stalls via output ready',
   measured_window_or_span_cycles='vpu_beats_mode0=2 beats; shared VPU busy spans inside backend; actual cycle accounting VPU active244 cycles all modes',
   reuse_condition='A2 theoretical array mapping:16 row mults+16 add/align, elementwise vector with scalar alpha per row; could use8x1 active region per group, but result width21/inputs19/16 exceeds array16-bit input packing; only with width/interface extension, poor PE use and contends with QK/PV; VPU 35x21 already shared and exact',
   extra_support_needed='width widening/16->19/21bit input packing, row-diag control, output routing, RNE/range check not MAC -> VPU more suitable',
   resource_impact='uses existing shared VPU 8x35x21 multipliers; no new DSP; array reuse would need interface/control but no new RTL tested',
   latency_impact='2 VPU beats; 5-edge VPU pipeline; overlaps backend/loader/other work, not on critical array path',
   accuracy_impact='RNE half-to-even contribution + D2 align; range check 65536..1048576, no range errors baseline',
   evidence_path='rtl/phase3/p3_vpu.v; rtl/phase35/p3_backend_sched.v; evidence/traces/.../summary.txt',
   notes='Denominator history correction distinguishes16 scalar rows from U feature merge (64 rows x8=512 adds). Softmax provides dblock+alpha; merge done in VPU not Softmax.')
op(operator_id='OP09_U_HIST_RESCALE', stage='U history rescale', math_expression='U_hist[r,f]=RNE(U_pv1[r,f]*alpha[r]/2^15) for each feature lane (35-bit U)',
   input_width_bits='35/16 ->35', output_width_bits='35', op_count_per_frame=512,
   count_definition='2 qb x4 feature blocks x8 rows x8 feature lanes =512 scalar multiplies; 64 eight-lane VPU beats (mode1)',
   existing_unit='shared 8-lane VPU mode1 (U_RESCALE), 35x21 mults', issue_granularity='one 8-lane beat per row/f block',
   actual_issue_counts='vpu_beats_mode1=64; hist_writes=64; vpu_mul_lanes=1222,bypass330,zero0 all modes; mode1 64 of194 VPU beats',
   actual_bypass_pause_or_stall='bypass lanes alpha32768/0 forced mult input0 while preserving pipeline; pipeline ce; stress effects',
   measured_window_or_span_cycles='64 mode1 beats; VPU active244 cycles total baseline; hist write after each VPU output',
   reuse_condition='A2: elementwise8-lane multiply35x16; array PEs16x16 input cannot carry35-bit U losslessly; requires array width extension or splitting; array busy/mutual exclusion with PV/QK; VPU shared8-lane with matching35x21 width and II=1, more suitable',
   extra_support_needed='35-bit operand packing/widening + elementwise routing; VPU already handles',
   resource_impact='existing VPU', latency_impact='64 beats through5-edge VPU pipeline, hidden in backend/history stage',
   accuracy_impact='RNE /2^15 exact to35-bit; history matching enforced by tags hist_f/qb/row and stale counters',
   evidence_path='rtl/phase3/p3_vpu.v; rtl/phase35/p3_backend_sched.v; evidence/traces/.../summary.txt',
   notes='Hist memory8 rows x280bit=2240bit=280B; U RAM32x280bit=8960bit=1120B')
op(operator_id='OP10_PV_MERGE_U', stage='PV history merge', math_expression='U_merged[r,f]=U_hist[r,f]+U_pv_kb1[r,f] for each feature lane, 35-bit add with overflow check',
   input_width_bits='35', output_width_bits='35', op_count_per_frame=512,
   count_definition='2 qb x4 f x8 rows x8 feature lanes =512 feature adds across64 row/f merge events (u_merges=64, each8 lanes)',
   existing_unit='p3_backend_sched pv_merge_u 8-lane35-bit adder', issue_granularity='one PV row handshake per row/f (8 lanes parallel)',
   actual_issue_counts='u_merges=64, u1_writes=64, hist_writes=64; merge events64; overflow0 baseline',
   actual_bypass_pause_or_stall='PV kb1 waits pv_hist_ok until hist_valid and matching f/tags; overflow check st_u_overflow=0 baseline',
   measured_window_or_span_cycles='64 merge events at PV row handshakes; overlapping VPU/normalization after merged_total reaches32',
   reuse_condition='A2: add35-bit lanes; array MAC could add with ones but requires width/packing and array task, poor use; dedicated backend8-lane adder simpler and only64 events',
   extra_support_needed='array width/interface and extra tasks if mapped; not free',
   resource_impact='small discrete adders in backend, no DSP; VPU not needed for this add', latency_impact='single-cycle parallel add at PV row handshake',
   accuracy_impact='exact35-bit add with overflow flag; merge U stored in U RAM',
   evidence_path='rtl/phase35/p3_backend_sched.v; evidence/traces/.../summary.txt',
   notes='Distinct from per-row Softmax denom sum reduction (OP07) and D history rescale (OP08)')
op(operator_id='OP11_RECIPROCAL', stage='Reciprocal', math_expression='R[r]=floor(2^36 / D[r]) for8 rows/query group (21-bit R), dual inverse units handle even/odd rows',
   input_width_bits='21', output_width_bits='21', op_count_per_frame=16,
   count_definition='2 qb x8 rows =16 reciprocal results; 2 transactions (inv_tx=2), even rows8 outputs unit A, odd rows8 unit B',
   existing_unit='p3_inverse_dual with two p3_inv_unit pipelines (even rows0,2,4,6; odd1,3,5,7)', issue_granularity='one8-row transaction per query group;2 units x4 rows sequential per unit',
   actual_issue_counts='inv_tx=2, inv_even_out=8, inv_odd_out=8, total16 r_valid outputs; r_out8x21=168bit latched; started after D rescale output',
   actual_bypass_pause_or_stall='dual units start when idle; out_ready=accept_en; no division in Softmax/VPU', measured_window_or_span_cycles='inverse active spans within backend; results needed before normalization EST; baseline no deadlock',
   reuse_condition='division/reciprocal not multiply-accumulate; array MAC cannot divide; dedicated iterative pipeline appropriate',
   extra_support_needed='none baseline', resource_impact='two p3_inv_unit LUT/FF logic (DSP80=64 array+16 VPU implies inverse uses no DSP); Phase361 reported',
   latency_impact='runs in parallel with hist merge; not on external bus',
   accuracy_impact='floor(2^36/D) exact integer reciprocal; downstream quotient correction EST/CORR+fixup produces exact floor(U/D) rounded',
   evidence_path='rtl/phase3/p3_inverse_dual.v,p3_inv_unit.v; evidence/traces/.../summary.txt',
   notes='Normalization uses reciprocal estimate + exact remainder correction, not approximate division alone')
op(operator_id='OP12_NORM_EST', stage='Normalization estimate', math_expression='q0[r,f]= (U_merged[r,f] * R[r]) >> 35 (21-bit estimate quotient)',
   input_width_bits='35x21->56', output_width_bits='21', op_count_per_frame=512,
   count_definition='2 qb x4f x8rows x8 feature lanes =512 scalar multiplications; 64 VPU beats mode2',
   existing_unit='shared 8-lane VPU mode2 (NORM_EST), 35x21 mult', issue_granularity='one 8-lane beat per row/f block',
   actual_issue_counts='vpu_beats_mode2=64; est_mem8 rows x168bit=1344bit; est_valid tags per row/f; est_issue8 per f',
   actual_bypass_pause_or_stall='vpustats mul1222 bypass330 zero0 all modes; pipeline ce; normalization starts when merged_total==32 and inv_all_seen and !hist_active',
   measured_window_or_span_cycles='64 mode2 beats; VPU active244 total; norm state overlaps output phase',
   reuse_condition='A2:35x21 multiply product56-bit; array PE datapath16x16 input cannot hold operands losslessly; elementwise multiplication has no reuse across rows/cols (only diagonal), PE utilization poor; width extension required; VPU shared8-lane matches widths II=1, more suitable',
   extra_support_needed='operand width/interface + elementwise routing; VPU already provides', resource_impact='existing VPU', latency_impact='64 beats,5-edge pipeline',
   accuracy_impact='product>>35 floor used only as estimate; CORR exact remainder fixup corrects; dbg_err checked0 baseline',
   evidence_path='rtl/phase3/p3_vpu.v; rtl/phase35/p3_backend_sched.v; evidence/traces/.../summary.txt',
   notes='pj56bit product, res_est=pj[55:35]21bit; est_mem8x168')
op(operator_id='OP13_NORM_CORR', stage='Normalization correction', math_expression='rem0=2*U-q0*D; if rem0>=D then q=q0+1,rem=rem0-D; RNE based on 2*rem vs D and q LSB; saturate to16-bit output; q0*D via q0*D product',
   input_width_bits='21x21 +35U', output_width_bits='16', op_count_per_frame=512,
   count_definition='2 qb x4f x8rows x8 lanes =512 scalar quotient-correction elements; 64 VPU beats mode3',
   existing_unit='shared 8-lane VPU mode3 (NORM_CORR),35x21 mult + wide compare/sub/RNE/sat logic', issue_granularity='one 8-lane beat per row/f; corr_enq64, FIFO16 entries; FIFO output handshakes64 write beats',
   actual_issue_counts='vpu_beats_mode3=64; corr_enq=64; corr_inflight max6; fifo_peak baseline1; output writes64; FIFO reserved max7 baseline/16 stress',
   actual_bypass_pause_or_stall='stall on FIFO full/reserved threshold; stress write hold delays output drain; ce freezes pipeline; no baseline stalls',
   measured_window_or_span_cycles='64 CORR beats; output drain/final wait; final_wait1 cycle; output write spans',
   reuse_condition='A2: correction has multiply q0*D plus56-bit subtract/compare/fixup/RNE/sat, not pure MAC; array cannot implement compare/RNE/sat in PE, width21x21>16; VPU shared8-lane+backend FIFO exact; array unsuitable without new logic',
   extra_support_needed='PE width extension, remainder/fixup/round/sat post logic, FIFO/backpressure; not free', resource_impact='existing VPU + backend compare/round logic; total DSP80=64 array+16 VPU',
   latency_impact='64 beats pipeline + FIFO/write drain; output FIFO16 deep ensures boundary, actual peak1 baseline', accuracy_impact='exact quotient correction+round-to-nearest-even+clamp[0,65535], zero mismatches vs Golden512; baseline errors0',
   evidence_path='rtl/phase3/p3_vpu.v; rtl/phase35/p3_backend_sched.v; evidence/traces/.../summary.txt',
   notes='FIFO reserve = corr_inflight+fifo_count; corr_candidate issued only when reserve<FIFO_DEPTH')
op(operator_id='OP14_O_WRITEBACK', stage='Output writeback', math_expression='write normalized O rows 8x16-bit=128bit per beat to external SRAM O region',
   input_width_bits='8x16=128', output_width_bits='128', op_count_per_frame=64,
   count_definition='16 query rows x4 feature blocks =64 output row-beats (each8 features x16bit); external O writes64 beats',
   existing_unit='output FIFO16 + external write arbiter/SRAM interface', issue_granularity='one128-bit write beat per row/f block',
   actual_issue_counts='writes=64, wr_grant=64, out_fire=64; bus write=64; no read/write simultaneous baseline',
   actual_bypass_pause_or_stall='single shared external read/write channel; output waits on write grant, FIFO backpressure under stress; baseline write conflict0',
   measured_window_or_span_cycles='64 write grants; last_write_cycle=1057 baseline; O write phase spans 507..1057',
   reuse_condition='data movement/streaming, not arithmetic; array MAC unsuitable', extra_support_needed='none', resource_impact='arbiter/FIFO/SRAM ports',
   latency_impact='64 beats min on shared bus; overlaps compute under P/C but arbitration serializes external beats',
   accuracy_impact='exact transfer of16-bit O code', evidence_path='rtl/phase35/p3_backend_sched.v; evidence/traces/.../{summary.txt,bus_trace.csv}',
   notes='O logical unique words512, physical64 beats each8 words')

writecsv(RES / 'softmax_ops.csv', ops, ops_fields)

# ---------------- exp_comparison.csv ----------------
exp_fields = ['row_id','category','mode_or_config','scope','n_cases','n_elements_or_inputs','MAE','RMSE',
              'max_abs','P95_per_case_MAE','bias','round_code_diff_count','round_code_diff_fraction',
              'monotonic_violations','LUT','FF','BRAM','DSP','WNS_ns','TNS_ns','setup_fail','setup_total',
              'WHS_ns','hold_fail','hold_total','cycles_normal','cycles_stress','time_us_at_10ns_normal_ref',
              'time_us_at_10ns_stress_ref','functional_status','physical_status','reference_definition',
              'failure_counterexample','notes','data_classification','source_id','model_id']
exp_rows = []
def erow(**kw):
    d = dict(data_classification='measured_or_reported_original', source_id='', model_id='')
    d.update(kw)
    exp_rows.append(d)

exp4a = readcsv(EV / 'phase4a/exp4a.csv')
for r in exp4a:
    if r['section'] == 'phase361_table' and r['config'] == 'V4-RH':
        is_lut = r['mode'].lower() == 'lut'
        wns = float(r['WNS']); tns = float(r['TNS'])
        erow(row_id='PHYS_P361_A_F_' + r['mode'],
             category='physical Phase3.6.1 A/F OOC 10ns',
             mode_or_config='V4-RH Exp ' + r['mode'],
             scope='xc7a35tcpg236-1 OOC 10.000ns; functional normal/stress sample',
             n_cases='', n_elements_or_inputs='', MAE='', RMSE='', max_abs='', P95_per_case_MAE='', bias='',
             round_code_diff_count='', round_code_diff_fraction='', monotonic_violations='',
             LUT=r['LUT'], FF=r['FF'], BRAM=r['BRAM'], DSP=r['DSP'],
             WNS_ns=f'{wns:.3f}', TNS_ns=f'{tns:.3f}',
             setup_fail='0', setup_total='67957' if is_lut else '68333',
             WHS_ns='0.018' if is_lut else '0.008', hold_fail='0', hold_total='',
             cycles_normal='1059', cycles_stress='1233',
             time_us_at_10ns_normal_ref=f'{1059*0.01:.2f}', time_us_at_10ns_stress_ref=f'{1233*0.01:.2f}',
             functional_status='PASS; Golden512 mismatches0; normal1059/stress1233',
             physical_status='PASS 10ns OOC; route errors0; DRC blocking0; unconstrained0',
             reference_definition="Phase3.6.1 original OOC 10ns, same RTL/tool/constraints for A/F; 10ns not board Fmax; don't infer Exp input latency difference from different stimulus",
             failure_counterexample='', notes=r['notes'][:240],
             data_classification='measured_original_physical_report', source_id='SRC_P4A_P361_TABLE;SRC_P361_METRICS')

for r in exp4a:
    if r['section'] == 'mode_final' and r['config'] == 'REF' and r['scope'] in ('sample','full'):
        exp_rows.append(dict(row_id='ACC_MODE_FINAL_' + r['mode'].upper() + '_' + r['scope'],
            category='accuracy Phase4A final output vs O64 (unquantized REF)', mode_or_config=r['mode'],
            scope=r['scope'], n_cases=r['n_cases'], n_elements_or_inputs=r['n_elements'],
            MAE=r['mae'], RMSE=r['rmse'], max_abs=r['max_abs'], P95_per_case_MAE='',
            bias=r['bias'], round_code_diff_count='', round_code_diff_fraction='', monotonic_violations='',
            LUT='', FF='', BRAM='', DSP='', WNS_ns='', TNS_ns='', setup_fail='', setup_total='',
            WHS_ns='', hold_fail='', hold_total='', cycles_normal='', cycles_stress='',
            time_us_at_10ns_normal_ref='', time_us_at_10ns_stress_ref='',
            functional_status='original simulation summary', physical_status='n/a',
            reference_definition='Phase4A REF = reference configuration (no quantization / unquantized Exp), same inputs and same O64 fixed-point output reference; final output code vs O64. NOT a mathematical float64 exp error.',
            failure_counterexample='', notes=r['notes'], data_classification='measured_original_sim_report',
            source_id='SRC_P4A_EXP4A'))

mat4a = readcsv(EV / 'phase4a/matrix4a.csv')
for exp_code, mode in (('0','LUT'), ('1','BASE2')):
    cases = [r for r in mat4a if r['config'] == 'REF' and r['exp'] == exp_code]
    assert len(cases) == 152, len(cases)
    vals = np.array([float(r['mae']) for r in cases])
    for subset_name, sel in (('full152', vals), ('excluding_sample151', np.array([float(r['mae']) for r in cases if r['case'] != 'sample']))):
        p95 = float(np.percentile(sel, 95))
        exp_rows.append(dict(row_id=f'ACC_P95_PER_CASE_{mode}_{subset_name}',
            category='accuracy Phase4A REF per-case MAE percentile',
            mode_or_config=mode, scope=subset_name, n_cases=str(len(sel)), n_elements_or_inputs='',
            MAE=f'{sel.mean():.12e}', RMSE='', max_abs='', P95_per_case_MAE=f'{p95:.12e}', bias='',
            round_code_diff_count='', round_code_diff_fraction='', monotonic_violations='',
            LUT='', FF='', BRAM='', DSP='', WNS_ns='', TNS_ns='', setup_fail='', setup_total='',
            WHS_ns='', hold_fail='', hold_total='', cycles_normal='', cycles_stress='',
            time_us_at_10ns_normal_ref='', time_us_at_10ns_stress_ref='',
            functional_status='computed from existing real per-case matrix4a rows', physical_status='n/a',
            reference_definition='P95 is 95th percentile (numpy.percentile linear interpolation) of the 152 per-case MAE values from matrix4a REF rows for this mode vs O64; NOT per-element P95 abs error and NOT summary4a p99_abs.',
            failure_counterexample='', notes='Mean of per-case MAEs differs slightly from element-count-weighted full MAE; both reported. full152 includes sample; excluding_sample151 omits sample.',
            data_classification='measured_original_sim_report_recomputed_percentile', source_id='SRC_P4A_MATRIX4A'))

for r in exp4a:
    if r['section'] == 'scan':
        n = int(r['n']); rdc = int(r['round_code_diff_count'])
        exp_rows.append(dict(row_id='SCAN_' + r['mode'].upper() + '_' + re.sub(r'[^A-Za-z0-9]+','_',r['interval']).strip('_'),
            category='Exp scalar accuracy uniform scan vs float64 true exp(-d/65536)',
            mode_or_config=r['mode'], scope=r['interval'], n_cases='', n_elements_or_inputs=str(n),
            MAE=r['mae'], RMSE=r['rmse'], max_abs=r['max_abs'], P95_per_case_MAE='', bias=r['bias'],
            round_code_diff_count=str(rdc), round_code_diff_fraction=f'{rdc/n:.9f}',
            monotonic_violations=r['monotonic_violations'], LUT='', FF='', BRAM='', DSP='', WNS_ns='', TNS_ns='',
            setup_fail='', setup_total='', WHS_ns='', hold_fail='', hold_total='', cycles_normal='', cycles_stress='',
            time_us_at_10ns_normal_ref='', time_us_at_10ns_stress_ref='', functional_status='original Phase4A scan',
            physical_status='n/a',
            reference_definition='True exp(-d_raw/65536) in float64; output=16-bit UQ1.15 code/32768; correct rounding round-half-even; round_code_diff_count counts output code differing from correctly rounded code.',
            failure_counterexample=f"worst d_raw={r['worst_d_raw']} true={r['worst_true_value']} out_code={r['worst_out_code']} err={r['worst_err']}",
            notes=f"worst_d_raw={r['worst_d_raw']}; worst_true_value={r['worst_true_value']}; worst_out_code={r['worst_out_code']}; worst_err={r['worst_err']}",
            data_classification='measured_original_sim_report', source_id='SRC_P4A_EXP4A'))

for r in exp4a:
    if r['section'] == 'weighted':
        exp_rows.append(dict(row_id='WEIGHTED_' + r['mode'].upper() + '_' + re.sub(r'[^A-Za-z0-9]+','_',r['category']).strip('_'),
            category='Exp occurrence-weighted true-input accuracy over 152 REF cases',
            mode_or_config=r['mode'], scope=r['category'], n_cases='', n_elements_or_inputs=r['n'],
            MAE=r['mae'], RMSE='', max_abs=r['max_abs'], P95_per_case_MAE='', bias='',
            round_code_diff_count='', round_code_diff_fraction='', monotonic_violations='',
            LUT='', FF='', BRAM='', DSP='', WNS_ns='', TNS_ns='', setup_fail='', setup_total='',
            WHS_ns='', hold_fail='', hold_total='', cycles_normal='', cycles_stress='',
            time_us_at_10ns_normal_ref='', time_us_at_10ns_stress_ref='',
            functional_status='original weighted report', physical_status='n/a',
            reference_definition='Occurrence-weighted over true Exp inputs extracted from 152 REF S rows; each P0/P1/A difference counted once per occurrence, not uniform scan.',
            failure_counterexample=r.get('worst_d_raw',''), notes=r['notes'],
            data_classification='measured_original_sim_report', source_id='SRC_P4A_EXP4A'))

for r in exp4a:
    if r['section'] == 'mode_compare' and r['scope'] in ('sample','full','dev','holdout'):
        exp_rows.append(dict(row_id='MODE_CMP_' + r['scope'],
            category='Exp LUT vs BASE2 per-case MAE wins/ties', mode_or_config='LUT_vs_BASE2',
            scope=r['scope'], n_cases=r['n_cases'], n_elements_or_inputs='',
            MAE='', RMSE='', max_abs='', P95_per_case_MAE='', bias='',
            round_code_diff_count='', round_code_diff_fraction='', monotonic_violations='',
            LUT='', FF='', BRAM='', DSP='', WNS_ns='', TNS_ns='', setup_fail='', setup_total='',
            WHS_ns='', hold_fail='', hold_total='', cycles_normal='', cycles_stress='',
            time_us_at_10ns_normal_ref='', time_us_at_10ns_stress_ref='',
            functional_status='original mode compare', physical_status='n/a',
            reference_definition=f"Per-case MAE wins within scope; E0(LUT)_mae={r['E0_mae']} E1(BASE2)_mae={r['E1_mae']} E0_wins={r['E0_wins']} E1_wins={r['E1_wins']} ties={r['ties']}",
            failure_counterexample='', notes=r['notes'],
            data_classification='measured_original_sim_report', source_id='SRC_P4A_EXP4A'))

writecsv(RES / 'exp_comparison.csv', exp_rows, exp_fields)

# ---------------- softmax_reuse_model.csv ----------------
rm_fields = ['scheme_id','scheme_type','scheme_classification','target_operator','mapping_description',
             'work_added_mac_per_frame','array_blocks_or_tasks_per_frame','array_wavefront_proxy_cycles_per_frame',
             'physical_8x8_fill_drain_sensitivity_cycles_per_frame','measured_baseline_cycles_normal',
             'measured_baseline_cycles_stress','measured_array_busy_cycles_normal','measured_array_idle_cycles_normal',
             'guaranteed_hideable_cycles','conditional_hideable_range_cycles','theoretical_serial_total_normal_cycles',
             'additional_p_read_beats_128b','additional_p_read_bits','additional_output_bits_per_frame',
             'extra_storage_bits','usable_output_columns_of_8','usable_output_col_fraction','active_pe_fraction',
             'precision_width_check','interface_extension_needed','area_impact_symbolic','lut_impact_note',
             'dependency_boundary','notes','source_id','model_id','data_classification']
T = int(base_sum['cycles']); busy = 696
rm_rows = []
def rrow(**kw):
    d = dict(source_id='SRC_P5_TRACE_BASE_P1C1', model_id='MODEL_SOFTMAX_REUSE_V1')
    d.update(kw)
    rm_rows.append(d)

rrow(scheme_id='A0_baseline_real', scheme_type='A0_real_measured_baseline',
     scheme_classification='measured_real_design',
     target_operator='QK/PV on array; max/diff/Exp/sum/D/U rescale/recip/EST/CORR on dedicated Softmax/VPU/backend',
     mapping_description='Frozen V4-RH baseline: shared 8x8 array performs only QK/PV (16384 MAC/frame); Softmax dedicated 8-lane Exp LUT + max tree + sum8; VPU 8-lane35x21 for D/U/EST/CORR; dual inverse; backend FIFO/writeback',
     work_added_mac_per_frame=16384, array_blocks_or_tasks_per_frame='4 QK +16 PV 8x8 blocks per frame',
     array_wavefront_proxy_cycles_per_frame=536,
     physical_8x8_fill_drain_sensitivity_cycles_per_frame=536,
     measured_baseline_cycles_normal=T, measured_baseline_cycles_stress=int(stress_sum['cycles']),
     measured_array_busy_cycles_normal=busy, measured_array_idle_cycles_normal=T-busy,
     guaranteed_hideable_cycles=0, conditional_hideable_range_cycles='', theoretical_serial_total_normal_cycles='',
     additional_p_read_beats_128b=0, additional_p_read_bits=0, additional_output_bits_per_frame=0, extra_storage_bits=0,
     usable_output_columns_of_8=0, usable_output_col_fraction=0, active_pe_fraction=0,
     precision_width_check='baseline unmodified; all unit widths verified from RTL',
     interface_extension_needed='none',
     area_impact_symbolic='V4-RH Phase361 A/F OOC 10ns real: LUT14853/FF24237/BRAM4/DSP80 (E0 LUT) and LUT15793/FF24373/BRAM4/DSP80 (E1 BASE2); 64 array DSP +16 VPU DSP=80',
     lut_impact_note='No Softmax LUT subtraction applicable; actual whole-chip OOC values above',
     dependency_boundary='baseline real schedule; array dominated by QK/PV fill/drain/stream',
     notes='Cycles normal1059/stress1233 from phase36 matrix and traces; array_busy696 includes fill/drain/pause not only valid MAC; 16384/(64*1059)=24.17% end-to-end array MAC util relative peak; busy-normalized=16384/(64*696)=36.78% still includes fill/drain. A/F physical reports 10ns OOC not board.',
     data_classification='measured_real_and_reported_original')

rrow(scheme_id='A1_P1_array_analytical', scheme_type='A1_analytical_no_RTL',
     scheme_classification='analytical_theoretical_not_implemented',
     target_operator='OP07 block denominator row sums (32 rows per frame)',
     mapping_description='Map each of4 8x8 P blocks times an8x1 ones vector: P8x8 * 1(8x1) sums each row over8 k; only single output column c=0 active; 8 rows output per block; no ninth column',
     work_added_mac_per_frame=256, array_blocks_or_tasks_per_frame='4 tasks (one per Softmax block/qb-kb pair); 8x1 active region',
     array_wavefront_proxy_cycles_per_frame=60,
     physical_8x8_fill_drain_sensitivity_cycles_per_frame=88,
     measured_baseline_cycles_normal=T, measured_baseline_cycles_stress=int(stress_sum['cycles']),
     measured_array_busy_cycles_normal=busy, measured_array_idle_cycles_normal=T-busy,
     guaranteed_hideable_cycles=0,
     conditional_hideable_range_cycles='0..60 proxy cycles theoretically if P buffering/reschedule allowed; not measured; cannot be guaranteed with single p_cache block buffer and PV dependency',
     theoretical_serial_total_normal_cycles=f'{T}+60={T+60} (or {T}+88={T+88} physical-readout sensitivity) worst serial if inserted after P before PV',
     additional_p_read_beats_128b=32, additional_p_read_bits=4096, additional_output_bits_per_frame=4*8*19,
     extra_storage_bits='optional second P buffer 1024 bits (8x8x16) if overlap with PV/next block; without double buffer serialized after P and before PV',
     usable_output_columns_of_8=1, usable_output_col_fraction=0.125, active_pe_fraction=0.125,
     precision_width_check='P unsigned16-bit code0..32768 (0x8000=1.0). Exact row sum max8*32768=262144 <2^18 unsigned; fits19-bit dblock. ones=1: array product=P, 37-bit accumulator sum exact; ones=0x8000: exact sum<<15 max2^33<2^36 positive signed37, >>15 exact. Verified extremes zero/max/mixed and all32 actual baseline rows sum(P)==dblock 0 mismatches (results/softmax_p_checks.csv).',
     interface_extension_needed='yes: array currently cmd_op 1-bit QK/PV only; need P*1 opcode/mode, P data source/mux (p_cache or buffer), ones operand/constant, 8x1 active-region control/row output routing and capture into SM/backend denominator register; no ninth col. Additional reads32 beats if P streamed8 rows/block at128-bit beat.',
     area_impact_symbolic='reuses existing8x8 DSP array (no new multipliers); extra control/mux/data routing/buffer symbolic; cannot subtract Softmax LUT tree from whole-chip area because max/Exp/sub/bypass etc remain and sum8 may stay fallback; no measured area delta (no RTL).',
     lut_impact_note='Conditional only: dedicated sum8 combinational adders might be removable only if all denominator sums guaranteed offloaded; not justified; do not subtract from total LUT14853.',
     dependency_boundary='Row sum requires all8 P values of a row available (after Exp batch completion); PV requires P too; same array mutually exclusive with QK/PV; p_cache single buffer per block means P*1 before PV delays PV unless extra buffer/storage and schedule change; guaranteed hideable0 baseline.',
     notes='Original SM computes sum8 in parallel with Exp result capture and adds0 wall cycles (17 cycles/block already includes it). A1 array mapping is a theoretical upper-bound analysis, not measured perf; proxy cycles explicit wavefront not RTL timing. Array idle363 cycles baseline but fragmented by dependencies/SM/VPU; hiding all60 not guaranteed.')
rrow(scheme_id='A1_P1_dedicated_real_reference', scheme_type='A0_detail_real_reference',
     scheme_classification='measured_real_design_detail',
     target_operator='OP07 dedicated sum8 vs A1 P*1',
     mapping_description='Dedicated 8-input16-bit sum reduction tree per row in opt_sm (combinational sum8) computes dblock in same capture cycle; no array occupancy',
     work_added_mac_per_frame=0, array_blocks_or_tasks_per_frame='0 array tasks',
     array_wavefront_proxy_cycles_per_frame=0, physical_8x8_fill_drain_sensitivity_cycles_per_frame=0,
     measured_baseline_cycles_normal=T, measured_baseline_cycles_stress=int(stress_sum['cycles']),
     measured_array_busy_cycles_normal=busy, measured_array_idle_cycles_normal=T-busy,
     guaranteed_hideable_cycles=0, conditional_hideable_range_cycles='n/a',
     theoretical_serial_total_normal_cycles=T, additional_p_read_beats_128b=0, additional_p_read_bits=0,
     additional_output_bits_per_frame=0, extra_storage_bits=0, usable_output_columns_of_8=0,
     usable_output_col_fraction=0, active_pe_fraction=0,
     precision_width_check='sum8 16-bit terms exact into19-bit ps/dblock; trace matched0 mismatches; max observed147143, theoretical max262144',
     interface_extension_needed='none baseline',
     area_impact_symbolic='combinational adders in SM; included in LUT14853 total, exact incremental area not separately reported in original synthesis reports',
     lut_impact_note='Do not claim exact LUT tree cost without separate synthesis; original reports only whole-module totals.',
     dependency_boundary='P available at Exp result valid; sum computed parallel for each output row; no extra cycles',
     notes='Per-row tree reduction (7 binary adds equivalent) distinguished from16 cross-block denominator history rescale rows (OP08) and64 U feature merge rows x8 lanes=512 adds (OP10).')
a2_specs = [
 ('A2_D_history_rescale_analytical','OP08 D history rescale','16 scalar row mults RNE D1*alpha/2^14 + align D2','8x1 active per group/2 tasks; elementwise not GEMM; width D1 19/alpha16/result21 exceeds16bit input packing; requires width/interface extension and RNE/range check not MAC','VPU mode0 2 beats uses shared35x21 already exact; keeps pipeline II=1 and avoids array contention; more suitable unless array idle and width extended'),
 ('A2_U_history_rescale_analytical','OP09 U history rescale','512 elementwise35x16 multiplies RNE /2^15 (64 rows x8 lanes)','array16x16 PE inputs cannot hold35-bit U losslessly; would need array width extension; elementwise diagonal utilization tiny; array busy/mutual exclusion; VPU 35x21 8-lane matches width and is shared/II=1','VPU mode1 64 beats already uses correct35x21 multiplier; array reuse not free'),
 ('A2_PV_merge_analytical','OP10 PV history merge','512 35-bit feature adds (64 row/f x8 lanes)','array addition via ones but35-bit width not in16-bit PE input; output routing/control; dedicated backend8-lane adder single-cycle simpler; array contention','backend discrete adders; VPU/array unnecessary'),
 ('A2_NORM_EST_analytical','OP12 norm estimate q0=(U*R)>>35','512 scalar35x21->56 multiplies (64 beats x8 lanes)','array PE16x16 input cannot fit35/21 operands losslessly without width extension; elementwise no data reuse across8x8 output;512 MAC would occupy array vs64 VPU beats; width mismatch primary blocker','VPU mode2 35x21 handles exact product>>35; more suitable; theoretical array only with PE width extension and whole-chip sharing'),
 ('A2_NORM_CORR_analytical','OP13 norm correction','512 elements: q0*D21x21 multiply+56-bit remainder/subtract/compare/fixup/RNE/sat','array only multiply; remainder/fixup/RNE/sat not PE MAC;21-bit operands exceed16-bit array input; extra post logic needed; VPU mode3+backend does combined correction exact with zero mismatches','VPU mode3 + FIFO/exact remainder; array not suitable without new non-MAC logic'),
 ('A2_MAX_DIFF_INV_EXP_analytical','OP03-06 max/diff/recip/Exp','240 max comparisons,272 subtractions,16 reciprocals,272 Exp','not multiply-accumulate (comparator/sub/division/LUT/shift); array PE has no max/divide/table path; Exp is LUT or table*multiply/shift in dedicated8 lanes; dual inverse iterative; attempting maps requires new PE functions, not reuse','dedicated SM/diff/Exp/inverse units already compact and appropriate; no third simulator/RTL assumed'),
]
for sid, top, work, mapping, note in a2_specs:
    rrow(scheme_id=sid, scheme_type='A2_analytical_text_only',
         scheme_classification='analytical_theoretical_not_implemented',
         target_operator=top, mapping_description=mapping+'; '+note,
         work_added_mac_per_frame='see mapping (only subset is MAC; no array implementation assumed)',
         array_blocks_or_tasks_per_frame='hypothetical only; not scheduled',
         array_wavefront_proxy_cycles_per_frame='N/A',
         physical_8x8_fill_drain_sensitivity_cycles_per_frame='N/A',
         measured_baseline_cycles_normal=T, measured_baseline_cycles_stress=int(stress_sum['cycles']),
         measured_array_busy_cycles_normal=busy, measured_array_idle_cycles_normal=T-busy,
         guaranteed_hideable_cycles=0, conditional_hideable_range_cycles='N/A not schedulable without width/interface extension and array idle window; theoretical only',
         theoretical_serial_total_normal_cycles='N/A do not claim',
         additional_p_read_beats_128b='', additional_p_read_bits='', additional_output_bits_per_frame='',
         extra_storage_bits='', usable_output_columns_of_8='', usable_output_col_fraction='', active_pe_fraction='',
         precision_width_check='operand widths exceed array16x16 input unless extended; marked interface extension needed where applicable',
         interface_extension_needed='yes in principle (width/control/non-MAC functions), not designed/tested',
         area_impact_symbolic='No RTL or synthesis performed; cannot claim area savings or subtraction from Softmax LUT; sharing only conditional',
         lut_impact_note='Do not subtract Softmax LUT from whole-chip area arbitrarily; Exp/max etc remain.',
         dependency_boundary='array mutual exclusion with QK/PV; dependent on P/U/denom availability; array idle windows fragmented; VPU suitable for exact-width vector mults, dedicated reciprocal/Exp/compare appropriate',
         notes='A2 required as text+operator ledger only; no third simulator. Baseline measured workload in softmax_ops.csv.',
         data_classification='analytical_text_only')
writecsv(RES / 'softmax_reuse_model.csv', rm_rows, rm_fields)

# ---------------- explanation md ----------------
mode_rows = {(r['mode_or_config'],r['scope']):r for r in exp_rows if r['category'].startswith('accuracy Phase4A final')}
phys = [r for r in exp_rows if r['category'].startswith('physical Phase3.6.1')]
md = []
md.append('# Phase 5A Softmax reuse analysis (Gate G3)\n')
md.append('All measured numbers below are from existing Phase3.6.1/Phase4A/Phase36 artifacts and the Phase5 trace parse. No RTL, no new synthesis/P&R, and no new functional simulator were added. A1/A2 are analytical models only.\n')
md.append('## 1. Workload ledger (`results/softmax_ops.csv`)\n')
md.append('- Array MAC baseline: QK 8192 + PV 8192 = 16384 valid MAC/frame (4 QK 8x8 blocks inner32; 16 PV 8x8 blocks inner8). `array_busy=696` cycles is occupancy including fill/drain/pause; it is not valid-MAC count.\n')
md.append('- Softmax per frame: 224 local-max comparisons (4 blocks x8 rows x7 tree compares) + 16 history-max compares = 240 37-bit compares; 272 nonnegative 37-bit differences (256 P +16 alpha); 272 scalar Exp evaluations issued as34 eight-lane batches (2 alpha +32 P; 17 batches per query group). Exp is 4-stage, II=1 per eight-lane batch. Actual baseline SM has 10 bypass-tagged rows (`alpha=1.0`) and 6 alpha-other rows, 16 kb0 alpha=0 rows; Exp batches are still issued. Stress adds 3 SM hold cycles; baseline no stall.\n')
md.append('- Denominators: 32 block row sums of eight 16-bit P codes into exact 19-bit values (max observed 147143; theoretical max 8*32768=262144 < 2^18). RTL `sum8` is combinational and adds no extra wall cycles in the 17-cycle SM block span. Trace check: `dblock==sum(P)` for all 32 baseline and 32 stress rows.\n')
md.append('- History/correction: 16 D-history rescale rows (VPU mode0, 2 beats); 512 U-history rescale element multiplies =64 rows x8 lanes (VPU mode1, 64 beats); 512 U feature merge adds =64 rows x8 lanes (backend merge, 64 events); 16 reciprocals (2 transactions x8 rows, dual inverse even/odd8+8); 512 normalization estimates (VPU mode2,64 beats); 512 quotient corrections (VPU mode3,64 beats); 64 output write beats (64 x128bit). All counts taken from `summary.txt` and trace actual counters.\n')
md.append('Do not divide 272 Exp scalars by 64 array PE lanes as an achievable cycle count: the Exp unit is eight dedicated lanes issuing 34 batches with pipeline/overhead inside the existing 17-cycle block span.\n')
md.append('## 2. Exp comparison (`results/exp_comparison.csv`)\n')
md.append('### Physical (Phase3.6.1 A/F, original OOC 10 ns)\n')
md.append('| Mode | LUT | FF | BRAM | DSP | WNS ns | Setup fail/total | Normal cyc | Stress cyc | Status |\n|---|---:|---:|---:|---:|---:|---|---:|---:|---|')
for r in phys:
    md.append(f"| {r['mode_or_config']} | {r['LUT']} | {r['FF']} | {r['BRAM']} | {r['DSP']} | {r['WNS_ns']} | {r['setup_fail']}/{r['setup_total']} | {r['cycles_normal']} | {r['cycles_stress']} | {r['physical_status']} |")
md.append('\nBoth Exp modes pass the same 10 ns OOC condition and have the same functional cycle counts (1059 normal /1233 stress). The 10 ns period is an OOC constraint reference, not a board Fmax claim; Phase3.6.1 V4-RH is the passed point. Exp speed is not inferred from different-input latency; the two modes use the same pipeline stage count/issue schedule.\n')
md.append('### Accuracy vs unquantized REF/O64 (Phase4A, same input/reference)\n')
md.append('REF means the unquantized Exp reference configuration measured against the shared O64 fixed-point output reference. Original vs quantized REF is kept separate from the Exp mode rows; P95 is explicitly the per-case MAE percentile.\n')
for key, lab in [(('lut','sample'),'LUT sample'),(('lut','full'),'LUT full152'),(('base2','sample'),'BASE2 sample'),(('base2','full'),'BASE2 full152')]:
    r = mode_rows[key]
    md.append(f"- {lab}: MAE {float(r['MAE']):.6e}, RMSE {float(r['RMSE']):.6e}, max_abs {float(r['max_abs']):.6e}, bias {float(r['bias']):.6e} (n={r['n_elements_or_inputs']}).\n")
p95 = {(r['mode_or_config'],r['scope']):r for r in exp_rows if r['category'].startswith('accuracy Phase4A REF per-case MAE percentile')}
for k in [('LUT','full152'),('BASE2','full152')]:
    r = p95[k]; md.append(f"- {k[0]} REF per-case MAE P95 ({k[1]}, n={r['n_cases']}): {float(r['P95_per_case_MAE']):.6e}; mean of per-case MAEs {float(r['MAE']):.6e}.\n")
md.append('\nUniform scan (`exp_comparison.csv`):\n')
scan = [r for r in exp_rows if r['category'].startswith('Exp scalar accuracy uniform scan')]
for r in scan:
    if 'overall' in r['row_id']:
        md.append(f"- {r['mode_or_config']} overall: MAE {float(r['MAE']):.6e}, max_abs {float(r['max_abs']):.6e}, bias {float(r['bias']):.6e}, round-code-diff {r['round_code_diff_count']} ({float(r['round_code_diff_fraction'])*100:.2f}%), monotonic violations {r['monotonic_violations']}; {r['failure_counterexample']}.\n")
md.append('- Occurrence-weighted true inputs over the 152 REF cases: P+A combined LUT MAE 1.266166e-3 / max 1.548854e-2 (n=41344); BASE2 MAE 1.109075e-4 / max 1.328682e-3 (n=41344). Per-case wins full152: BASE2 wins105, LUT wins0, ties47.\n')
md.append('- Worst-case counterexamples: LUT at d_raw=1028 has true0.984436, code32768, error+1.556e-2; BASE2 at d_raw=89 has true0.998643, code32679, error-1.359e-3. LUT 604210/1048577 codes differ from correct round-half-even (57.62%), BASE2 249346 (23.78%); both monotonic0 violations.\n')
md.append('## 3. Reuse model (`results/softmax_reuse_model.csv`) — measured vs analytical separated\n')
md.append('- **A0 real**: baseline does QK/PV only on array; all Softmax ops dedicated/backend. Normal1059 cycles, array_busy696, array idle363. Actual OOC Phase361 DSP80=64 array+16 VPU.\n')
md.append('- **A1 P·1 analytical**: mapping4 8x8 P blocks to P times8x1 ones gives4*64=256 MAC, one active output column of8 (12.5% output columns/active PE fraction). Exact width check: P is16-bit0..0x8000; 8-term sum max262144 fits19-bit (and37-bit signed positive accumulator); ones=1 exact; ones=0x8000 product sum max2^33<2^36 and >>15 exact. All32 actual baseline rows match `dblock`; extremes0/max/mixed verified (`results/softmax_p_checks.csv`). No ninth column needed.\n')
md.append('  - Wavefront proxy `k+r+c-2` for8x1 active region,k=8: 8+8+1-2=15 cycles/task x4=60 cycles/frame. Physical8x8 fill/drain sensitivity `k+2(s-1)`=8+14=22 x4=88 cycles/frame. These are explicit analytical proxies, not RTL timing. Extra reads:32 beats of128bit=4096bit=512B P data (same as256x16bit P); four8x19 row-sum outputs. Extra double-buffer storage if overlap is attempted:1024bit=128B (single p_cache block buffer otherwise serializes P·1 before PV).\n')
md.append('  - Interface extension required: array currently supports only1-bit QK/PV cmd; need new P*1 operation/P source/control/ones/row output routing and capture into denominator path. Guaranteed hideable cycles in baseline dependency graph:0 (same array as QK/PV,p_cache single-buffer dependency,PV needs P). Theoretical conditional hide range0..60 cycles only if extra buffer/reschedule moves jobs into existing array idle windows; not measured. If inserted serially after P before PV, theoretical total normal1059+60=1119 cycles (proxy) or1059+88=1147 (physical-readout sensitivity). Original dedicated sum8 costs0 extra wall cycles because it is combinational parallel to Exp capture.\n')
md.append('  - Area: symbolic/conditional. Reuses array DSPs but adds control/routing/mux/buffer; cannot subtract Softmax LUT tree arithmetically from whole-chip LUT14853 because max/Exp/diff/etc remain and sum8 may remain for fallback. No RTL/synthesis was done.\n')
md.append('- **A2 text-only**: D/U rescale, PV merge, normalization estimate/correction are element-wise/vector ops, not GEMM; operand widths (U35-bit, R21-bit, D19/21-bit, q021-bit) exceed array16-bit input packing; remainder/fixup/RNE/saturation are non-MAC; Exp is LUT/shift/table-multiply; max is compare; reciprocal is division-like. Mapping only theoretically possible with width/interface extension and whole-chip sharing, with poor PE utilization and array contention; VPU shared8-lane35x21 and dedicated SM/dual inverse are already width-matched and II=1. No claim of reuse as free; no third simulator added.\n')
md.append('## 4. Limitations\n')
md.append('- A1/A2 are analytical; no new RTL, synthesis, timing or simulation. Cycle proxies use explicit abstract wavefront formulas; no actual performance is claimed for modified array schedules.\n- 4C midpoint preprocessing is a separate accuracy-improving two-pass boundary; its extra local-frame cycles (260 vs128 direct in 4C) are not added to1059 and do not change this baseline analysis.\n- P95 in this report is per-case MAE percentile from Phase4A matrix, not per-element error percentile; summary4a p99_abs is a different metric.\n')
(REP / 'softmax_reuse_explain.md').write_text('\n'.join(md), encoding='utf-8')

summary = dict(p_checks=len(checks), p_checks_all_ok=all(c['rtl_dblock_matches'] and c['fits_positive_signed37'] for c in checks),
               p_stats=p_stats, softmax_ops_rows=len(ops), exp_comparison_rows=len(exp_rows),
               reuse_model_rows=len(rm_rows), phys_rows=len(phys),
               p95={f'{k[0]}_{k[1]}': p95[k]['P95_per_case_MAE'] for k in [('LUT','full152'),('BASE2','full152')]})
(RES / 'softmax_reuse_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
print(json.dumps(summary, indent=2))
