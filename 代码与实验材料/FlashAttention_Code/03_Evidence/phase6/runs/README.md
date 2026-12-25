# Phase 6 Candidate Clean-Unpack Simulation Runs

- All 4 runs (`official_icarus_lut`, `official_icarus_base2`, `official_xsim_lut`, `official_xsim_base2`) were executed from a freshly zipped and cleanly unpacked `submission_candidate/` copy using the untouched `official/code/tb/tb_flash_attention.v`, untouched `official/code/rtl/simple_sram_8port.v`, and all 16 frozen `V4-RH` RTL files (`build_id = p36-joint-590ef4d17082`).
- All 4 runs achieved `PASS: all 512 output words match golden (1059 compute cycles)` (`compile_rc=0`, `sim_rc=0`, `0` mismatches against independent Golden `model/phase3/reference.py`).
- For `H6` hygiene, only local absolute user-home path prefixes inside `compile.log`/`sim.log`/`golden_check.json` were replaced with `<WORK_ROOT>`; all commands, return codes, cycle counts, outputs, and digests are real.
- `negative_check/` contains isolated 1-word tamper tests (`index=257`, `0215 -> 0214`) for both `lut` and `base2`, confirming comparator `rc=1`, `mismatches=1`, `first_mismatch.index=257`, and original inputs untouched.
