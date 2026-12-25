# Phase 5 task dependency graph (minimum graph)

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
