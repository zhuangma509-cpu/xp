# Phase 5 model assumptions (non-RTL)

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
