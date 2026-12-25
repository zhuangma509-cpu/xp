# Phase 5A Softmax reuse analysis (Gate G3)

All measured numbers below are from existing Phase3.6.1/Phase4A/Phase36 artifacts and the Phase5 trace parse. No RTL, no new synthesis/P&R, and no new functional simulator were added. A1/A2 are analytical models only.

## 1. Workload ledger (`results/softmax_ops.csv`)

- Array MAC baseline: QK 8192 + PV 8192 = 16384 valid MAC/frame (4 QK 8x8 blocks inner32; 16 PV 8x8 blocks inner8). `array_busy=696` cycles is occupancy including fill/drain/pause; it is not valid-MAC count.

- Softmax per frame: 224 local-max comparisons (4 blocks x8 rows x7 tree compares) + 16 history-max compares = 240 37-bit compares; 272 nonnegative 37-bit differences (256 P +16 alpha); 272 scalar Exp evaluations issued as34 eight-lane batches (2 alpha +32 P; 17 batches per query group). Exp is 4-stage, II=1 per eight-lane batch. Actual baseline SM has 10 bypass-tagged rows (`alpha=1.0`) and 6 alpha-other rows, 16 kb0 alpha=0 rows; Exp batches are still issued. Stress adds 3 SM hold cycles; baseline no stall.

- Denominators: 32 block row sums of eight 16-bit P codes into exact 19-bit values (max observed 147143; theoretical max 8*32768=262144 < 2^18). RTL `sum8` is combinational and adds no extra wall cycles in the 17-cycle SM block span. Trace check: `dblock==sum(P)` for all 32 baseline and 32 stress rows.

- History/correction: 16 D-history rescale rows (VPU mode0, 2 beats); 512 U-history rescale element multiplies =64 rows x8 lanes (VPU mode1, 64 beats); 512 U feature merge adds =64 rows x8 lanes (backend merge, 64 events); 16 reciprocals (2 transactions x8 rows, dual inverse even/odd8+8); 512 normalization estimates (VPU mode2,64 beats); 512 quotient corrections (VPU mode3,64 beats); 64 output write beats (64 x128bit). All counts taken from `summary.txt` and trace actual counters.

Do not divide 272 Exp scalars by 64 array PE lanes as an achievable cycle count: the Exp unit is eight dedicated lanes issuing 34 batches with pipeline/overhead inside the existing 17-cycle block span.

## 2. Exp comparison (`results/exp_comparison.csv`)

### Physical (Phase3.6.1 A/F, original OOC 10 ns)

| Mode | LUT | FF | BRAM | DSP | WNS ns | Setup fail/total | Normal cyc | Stress cyc | Status |
|---|---:|---:|---:|---:|---:|---|---:|---:|---|
| V4-RH Exp LUT | 14853 | 24237 | 4 | 80 | 0.063 | 0/67957 | 1059 | 1233 | PASS 10ns OOC; route errors0; DRC blocking0; unconstrained0 |
| V4-RH Exp BASE2 | 15793 | 24373 | 4 | 80 | 0.008 | 0/68333 | 1059 | 1233 | PASS 10ns OOC; route errors0; DRC blocking0; unconstrained0 |

Both Exp modes pass the same 10 ns OOC condition and have the same functional cycle counts (1059 normal /1233 stress). The 10 ns period is an OOC constraint reference, not a board Fmax claim; Phase3.6.1 V4-RH is the passed point. Exp speed is not inferred from different-input latency; the two modes use the same pipeline stage count/issue schedule.

### Accuracy vs unquantized REF/O64 (Phase4A, same input/reference)

REF means the unquantized Exp reference configuration measured against the shared O64 fixed-point output reference. Original vs quantized REF is kept separate from the Exp mode rows; P95 is explicitly the per-case MAE percentile.

- LUT sample: MAE 2.721046e-03, RMSE 3.449467e-03, max_abs 1.225494e-02, bias -2.751956e-05 (n=512).

- LUT full152: MAE 1.089629e-03, RMSE 1.759951e-03, max_abs 2.616802e-02, bias -4.609519e-05 (n=77824).

- BASE2 sample: MAE 9.972405e-04, RMSE 1.151913e-03, max_abs 2.203427e-03, bias -6.566653e-05 (n=512).

- BASE2 full152: MAE 6.748954e-04, RMSE 9.506535e-04, max_abs 8.842774e-03, bias -4.223029e-05 (n=77824).

- LUT REF per-case MAE P95 (full152, n=152): 2.329872e-03; mean of per-case MAEs 1.089629e-03.

- BASE2 REF per-case MAE P95 (full152, n=152): 1.025470e-03; mean of per-case MAEs 6.748954e-04.


Uniform scan (`exp_comparison.csv`):

- lut overall: MAE 5.113929e-04, max_abs 1.556365e-02, bias -1.610413e-05, round-code-diff 604210 (57.62%), monotonic violations 0; worst d_raw=1028 true=9.844363499452784e-01 out_code=32768 err=1.556365005472160e-02.

- base2 overall: MAE 4.619001e-05, max_abs 1.358954e-03, bias -2.606937e-07, round-code-diff 249346 (23.78%), monotonic violations 0; worst d_raw=89 true=9.986428894819178e-01 out_code=32679 err=-1.358953935042817e-03.

- Occurrence-weighted true inputs over the 152 REF cases: P+A combined LUT MAE 1.266166e-3 / max 1.548854e-2 (n=41344); BASE2 MAE 1.109075e-4 / max 1.328682e-3 (n=41344). Per-case wins full152: BASE2 wins105, LUT wins0, ties47.

- Worst-case counterexamples: LUT at d_raw=1028 has true0.984436, code32768, error+1.556e-2; BASE2 at d_raw=89 has true0.998643, code32679, error-1.359e-3. LUT 604210/1048577 codes differ from correct round-half-even (57.62%), BASE2 249346 (23.78%); both monotonic0 violations.

## 3. Reuse model (`results/softmax_reuse_model.csv`) — measured vs analytical separated

- **A0 real**: baseline does QK/PV only on array; all Softmax ops dedicated/backend. Normal1059 cycles, array_busy696, array idle363. Actual OOC Phase361 DSP80=64 array+16 VPU.

- **A1 P·1 analytical**: mapping4 8x8 P blocks to P times8x1 ones gives4*64=256 MAC, one active output column of8 (12.5% output columns/active PE fraction). Exact width check: P is16-bit0..0x8000; 8-term sum max262144 fits19-bit (and37-bit signed positive accumulator); ones=1 exact; ones=0x8000 product sum max2^33<2^36 and >>15 exact. All32 actual baseline rows match `dblock`; extremes0/max/mixed verified (`results/softmax_p_checks.csv`). No ninth column needed.

  - Wavefront proxy `k+r+c-2` for8x1 active region,k=8: 8+8+1-2=15 cycles/task x4=60 cycles/frame. Physical8x8 fill/drain sensitivity `k+2(s-1)`=8+14=22 x4=88 cycles/frame. These are explicit analytical proxies, not RTL timing. Extra reads:32 beats of128bit=4096bit=512B P data (same as256x16bit P); four8x19 row-sum outputs. Extra double-buffer storage if overlap is attempted:1024bit=128B (single p_cache block buffer otherwise serializes P·1 before PV).

  - Interface extension required: array currently supports only1-bit QK/PV cmd; need new P*1 operation/P source/control/ones/row output routing and capture into denominator path. Guaranteed hideable cycles in baseline dependency graph:0 (same array as QK/PV,p_cache single-buffer dependency,PV needs P). Theoretical conditional hide range0..60 cycles only if extra buffer/reschedule moves jobs into existing array idle windows; not measured. If inserted serially after P before PV, theoretical total normal1059+60=1119 cycles (proxy) or1059+88=1147 (physical-readout sensitivity). Original dedicated sum8 costs0 extra wall cycles because it is combinational parallel to Exp capture.

  - Area: symbolic/conditional. Reuses array DSPs but adds control/routing/mux/buffer; cannot subtract Softmax LUT tree arithmetically from whole-chip LUT14853 because max/Exp/diff/etc remain and sum8 may remain for fallback. No RTL/synthesis was done.

- **A2 text-only**: D/U rescale, PV merge, normalization estimate/correction are element-wise/vector ops, not GEMM; operand widths (U35-bit, R21-bit, D19/21-bit, q021-bit) exceed array16-bit input packing; remainder/fixup/RNE/saturation are non-MAC; Exp is LUT/shift/table-multiply; max is compare; reciprocal is division-like. Mapping only theoretically possible with width/interface extension and whole-chip sharing, with poor PE utilization and array contention; VPU shared8-lane35x21 and dedicated SM/dual inverse are already width-matched and II=1. No claim of reuse as free; no third simulator added.

## 4. Limitations

- A1/A2 are analytical; no new RTL, synthesis, timing or simulation. Cycle proxies use explicit abstract wavefront formulas; no actual performance is claimed for modified array schedules.
- 4C midpoint preprocessing is a separate accuracy-improving two-pass boundary; its extra local-frame cycles (260 vs128 direct in 4C) are not added to1059 and do not change this baseline analysis.
- P95 in this report is per-case MAE percentile from Phase4A matrix, not per-element error percentile; summary4a p99_abs is a different metric.
