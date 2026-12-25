# Phase-3.6 extra test counts

Independent runs: **35 total, 35 PASS** (`reports/extra36.csv`), plus lifecycle extension 12/12 PASS across V3/V4-RH × E0/E1 (`E=0` LUT, `E=1` BASE2; all P=C=1).

| category | independent runs | PASS | coverage signature / assertion points (counted separately) |
|---|---:|---:|---|
| backend | 6 | 6 | `coverage_hits` key/value points across V4-H/V4-RH H TB and V3/V4-R/V4-H/V4-RH prototype TB: 28 key occurrences, hit total 254 |
| loader | 12 | 12 | V3/V4-R/V4-H/V4-RH × P=0/1 cache TB and V3/V4-R/V4-H/V4-RH R directed TB: 104 key occurrences, hit total 5932 (49 scenarios per R TB, 25 legal / 24 error / 8 stall txns, 1204 legal beats, 2 reloads, 1 bypass) |
| negative | 4 | 4 | 4 versions × monitor negative TB: nominal 1, expected-fail 8 each; `coverage_hits` 16 key occurrences, hit total 100 |
| proof | 1 | 1 | address model 262144 beats / 2097152 lane addresses; FIFO head model 1024 transitions (`coverage_hits` 2 keys, hit total 2098176) |
| lifecycle | 12 | 12 | V3/V4-RH × E0/E1 × {ext, full, reset}: ext 4 combos × done_pulses=3; full 4 combos × done_pulses=6; reset 4 combos × targets=4, recoveries=4, retained OK, ghost_done=0 — 48 directed reset recoveries and 36 done pulses total |

`reports/extra36.csv` keeps the raw per-row coverage signature in `coverage_hits` and the
measured output in `actual_result`. Counts above are mechanical sums over those rows;
`r36_proof_model` is a Python model proof, not an RTL simulation.
