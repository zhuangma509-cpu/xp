# Phase-3.6 physical acceptance summary

Generated from `reports/physical_acceptance.csv`, `reports/resources36.csv`, `reports/endpoint_summary36.csv`, `reports/run_index.csv` and `reports/yosys36.csv`. Pass requires completed post-route, zero routing errors, no blocking DRC, clean check_timing, complete constraint coverage, setup/hold/pulse-width/async checks passing, and setup/hold WNS/WHS >= 0 with TNS/THS = 0. Only the OOC boundary for the run period is claimed.

## Acceptance by run

| config | period | strategy | route_ok | routing_err | block_drc | check | coverage | setup | hold | pw | async | OOC pass | WNS | TNS | fail_ep | reasons |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| V3_base2_10ns | 10.0 | default | True | 0 | 0 | True | True | False | True | True | True | False | -1.177 | -20.107 | 51 | setup WNS=-1.177 TNS=-20.107 fail=51; Vivado route_timing_met false |
| V3_base2_11ns | 11.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 0.092 | 0.0 | 0 | pass |
| V3_base2_20ns | 20.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 3.149 | 0.0 | 0 | pass |
| V3_lut_10ns | 10.0 | default | True | 0 | 0 | True | True | False | True | True | True | False | -0.621 | -13.229 | 66 | setup WNS=-0.621 TNS=-13.229 fail=66; Vivado route_timing_met false |
| V3_lut_11ns | 11.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 0.186 | 0.0 | 0 | pass |
| V3_lut_15ns | 15.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 1.588 | 0.0 | 0 | pass |
| V4-H_lut_10ns | 10.0 | default | True | 0 | 0 | True | True | False | True | True | True | False | -0.425 | -3.397 | 8 | setup WNS=-0.425 TNS=-3.397 fail=8; Vivado route_timing_met false |
| V4-R_lut_10ns | 10.0 | default | True | 0 | 0 | True | True | False | True | True | True | False | -0.994 | -16.163 | 62 | setup WNS=-0.994 TNS=-16.163 fail=62; Vivado route_timing_met false |
| V4-RH_base2_10ns | 10.0 | default | True | 0 | 0 | True | True | False | True | True | True | False | -0.022 | -0.022 | 1 | setup WNS=-0.022 TNS=-0.022 fail=1; Vivado route_timing_met false |
| V4-RH_base2_11ns | 11.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 0.359 | 0.0 | 0 | pass |
| V4-RH_base2_20ns | 20.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 4.85 | 0.0 | 0 | pass |
| V4-RH_lut_10ns | 10.0 | default | True | 0 | 0 | True | True | False | True | True | True | False | -0.055 | -0.055 | 1 | setup WNS=-0.055 TNS=-0.055 fail=1; Vivado route_timing_met false |
| V4-RH_lut_10ns_physopt_post_place | 10.0 | phys_opt_post_place | True | 0 | 0 | True | True | False | True | True | True | False | -0.055 | -0.055 | 1 | setup WNS=-0.055 TNS=-0.055 fail=1; Vivado route_timing_met false |
| V4-RH_lut_11ns | 11.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 0.393 | 0.0 | 0 | pass |
| V4-RH_lut_15ns | 15.0 | default | True | 0 | 0 | True | True | True | True | True | True | True | 1.974 | 0.0 | 0 | pass |

## Route resources

| config | period | strategy | LUT | LUT margin | FF | FF margin | BRAM36-eq | DSP | DSP margin |
|---|---|---|---|---|---|---|---|---|---|
| V3_base2_10ns | 10.0 | default | 15569 | 5231 | 24151 | 17449 | 4 | 80 | 10 |
| V3_base2_11ns | 11.0 | default | 15575 | 5225 | 24151 | 17449 | 4 | 80 | 10 |
| V3_base2_20ns | 20.0 | default | 15566 | 5234 | 24151 | 17449 | 4 | 80 | 10 |
| V3_lut_10ns | 10.0 | default | 14647 | 6153 | 24015 | 17585 | 4 | 80 | 10 |
| V3_lut_11ns | 11.0 | default | 14637 | 6163 | 24015 | 17585 | 4 | 80 | 10 |
| V3_lut_15ns | 15.0 | default | 14635 | 6165 | 24015 | 17585 | 4 | 80 | 10 |
| V4-H_lut_10ns | 10.0 | default | 14775 | 6025 | 24149 | 17451 | 4 | 80 | 10 |
| V4-R_lut_10ns | 10.0 | default | 14710 | 6090 | 24103 | 17497 | 4 | 80 | 10 |
| V4-RH_base2_10ns | 10.0 | default | 15791 | 5009 | 24373 | 17227 | 4 | 80 | 10 |
| V4-RH_base2_11ns | 11.0 | default | 15778 | 5022 | 24373 | 17227 | 4 | 80 | 10 |
| V4-RH_base2_20ns | 20.0 | default | 15777 | 5023 | 24373 | 17227 | 4 | 80 | 10 |
| V4-RH_lut_10ns | 10.0 | default | 14853 | 5947 | 24237 | 17363 | 4 | 80 | 10 |
| V4-RH_lut_10ns_physopt_post_place | 10.0 | phys_opt_post_place | 14853 | 5947 | 24237 | 17363 | 4 | 80 | 10 |
| V4-RH_lut_11ns | 11.0 | default | 14838 | 5962 | 24237 | 17363 | 4 | 80 | 10 |
| V4-RH_lut_15ns | 15.0 | default | 14839 | 5961 | 24237 | 17363 | 4 | 80 | 10 |

## Negative setup endpoint reconciliation

| config | rows | unique | summary fail | count | wns | tns | hd_clk_src | export_error |
|---|---|---|---|---|---|---|---|---|
| V3_base2_10ns | 51 | 51 | 51 | MATCH | MATCH | MATCH | BUFGCTRL_X0Y16 | none |
| V3_base2_11ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |
| V3_base2_20ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |
| V3_lut_10ns | 66 | 66 | 66 | MATCH | MATCH | MATCH | BUFGCTRL_X0Y16 | none |
| V3_lut_11ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |
| V3_lut_15ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |
| V4-H_lut_10ns | 8 | 8 | 8 | MATCH | MATCH | MATCH | BUFGCTRL_X0Y16 | none |
| V4-R_lut_10ns | 62 | 62 | 62 | MATCH | MATCH | MATCH | BUFGCTRL_X0Y16 | none |
| V4-RH_base2_10ns | 1 | 1 | 1 | MATCH | MATCH | MATCH | BUFGCTRL_X0Y16 | none |
| V4-RH_base2_11ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |
| V4-RH_base2_20ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |
| V4-RH_lut_10ns | 1 | 1 | 1 | MATCH | MATCH | MATCH | BUFGCTRL_X0Y16 | none |
| V4-RH_lut_10ns_physopt_post_place | 1 | 1 | 1 | MATCH | MATCH | MATCH | BUFGCTRL_X0Y16 | none |
| V4-RH_lut_11ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |
| V4-RH_lut_15ns | 0 | 0 | 0 | MATCH | NO_DATA | NO_DATA | BUFGCTRL_X0Y16 | none |

## Run index (new and reused)

| config | version | exp | period | strategy | source | build_id | tool_rc | total_s | report_dir | dcp_sha256 (prefix) | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| V3_base2_10ns | V3 | 1 | 10.0 | default | phase35_reused | p35-ram-1d87c9ee66ac | 0 | 1232.1 | runs/physical/V3_base2_10ns | 2df7b98b75c5bd60 | reused Phase-3.5 identical V3 config; original raw reports/DCP preserved / stage durations derived from report mtimes and command start; total from command.txt |
| V3_base2_11ns | V3 | 1 | 11.0 | default | phase36_new | p35-ram-1d87c9ee66ac | 0 | 974.7 | runs/physical/V3_base2_11ns | 986685c382b51433 | stage durations derived from report mtimes and command start; total from command.txt |
| V3_base2_20ns | V3 | 1 | 20.0 | default | phase35_reused | p35-ram-1d87c9ee66ac | 0 | 1038.0 | runs/physical/V3_base2_20ns | 1cdffc7c803fa6de | reused Phase-3.5 identical V3 config; original raw reports/DCP preserved / stage durations derived from report mtimes and command start; total from command.txt |
| V3_lut_10ns | V3 | 0 | 10.0 | default | phase35_reused | p35-ram-1d87c9ee66ac | 0 | 1683.4 | runs/physical/V3_lut_10ns | da537fdcbc52a719 | reused Phase-3.5 identical V3 config; original raw reports/DCP preserved / stage durations derived from report mtimes and command start; total from command.txt |
| V3_lut_11ns | V3 | 0 | 11.0 | default | phase36_new | p35-ram-1d87c9ee66ac | 0 | 935.6 | runs/physical/V3_lut_11ns | c1abfacc1d01109c | stage durations derived from report mtimes and command start; total from command.txt |
| V3_lut_15ns | V3 | 0 | 15.0 | default | phase35_reused | p35-ram-1d87c9ee66ac | 0 | 1735.9 | runs/physical/V3_lut_15ns | 145f4fa2c3909633 | reused Phase-3.5 identical V3 config; original raw reports/DCP preserved / stage durations derived from report mtimes and command start; total from command.txt |
| V4-H_lut_10ns | V4-H | 0 | 10.0 | default | phase36_new | p36-head-6c9dfef65518 | 0 | 2304.8 | runs/physical/V4-H_lut_10ns | 7f45a6b230eea431 | stage durations derived from report mtimes and command start; total from command.txt |
| V4-R_lut_10ns | V4-R | 0 | 10.0 | default | phase36_new | p36-ram_addr-c9fa3ff6d333 | 0 | 2157.2 | runs/physical/V4-R_lut_10ns | c0c72b0bdd25b98d | stage durations derived from report mtimes and command start; total from command.txt |
| V4-RH_base2_10ns | V4-RH | 1 | 10.0 | default | phase36_new | p36-joint-590ef4d17082 | 0 | 1647.4 | runs/physical/V4-RH_base2_10ns | ff336066f6a8f504 | stage durations derived from report mtimes and command start; total from command.txt |
| V4-RH_base2_11ns | V4-RH | 1 | 11.0 | default | phase36_new | p36-joint-590ef4d17082 | 0 | 1020.9 | runs/physical/V4-RH_base2_11ns | 22f5f2e4602981a5 | stage durations derived from report mtimes and command start; total from command.txt |
| V4-RH_base2_20ns | V4-RH | 1 | 20.0 | default | phase36_new | p36-joint-590ef4d17082 | 0 | 1425.1 | runs/physical/V4-RH_base2_20ns | 793fdd5e6e05c914 | stage durations derived from report mtimes and command start; total from command.txt |
| V4-RH_lut_10ns | V4-RH | 0 | 10.0 | default | phase36_new | p36-joint-590ef4d17082 | 0 | 2257.5 | runs/physical/V4-RH_lut_10ns | 16f8ec025f48d1d1 | stage durations derived from report mtimes and command start; total from command.txt |
| V4-RH_lut_10ns_physopt_post_place | V4-RH | 0 | 10.0 | phys_opt_post_place | phase36_new | p36-joint-590ef4d17082 | 0 | 1540.8 | runs/physical/V4-RH_lut_10ns_physopt_post_place | 2382386340ac3086 | stage durations derived from report mtimes and command start; total from command.txt |
| V4-RH_lut_11ns | V4-RH | 0 | 11.0 | default | phase36_new | p36-joint-590ef4d17082 | 0 | 1477.7 | runs/physical/V4-RH_lut_11ns | 74cbcd5c569aeb5b | stage durations derived from report mtimes and command start; total from command.txt |
| V4-RH_lut_15ns | V4-RH | 0 | 15.0 | default | phase36_new | p36-joint-590ef4d17082 | 0 | 1432.4 | runs/physical/V4-RH_lut_15ns | 2e3fc74b762b8a3a | stage durations derived from report mtimes and command start; total from command.txt |

## Yosys structural cross-check (separate tool; not Vivado)

| tag | top | params | rc | premap_ok | postmap_ok | pre_latches | pre_divmod | post_latches | post_divmod | check_problems | non_memory_warnings | DSP48E1 | RAM32M | FDRE | FDCE | RAMB36E1 | log |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| backend_h | p3_backend | {} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 16 | 47 | 3782 | 12688 |  | runs/physical/yosys_crosscheck36/backend_h/yosys_synth_xilinx.log |
| loader_r | phase2_loader | {"ENABLE_PREFETCH": 1} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 |  | 66 | 96 | 150 |  | runs/physical/yosys_crosscheck36/loader_r/yosys_synth_xilinx.log |
| V3_e0p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 0} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 80 | 113 | 5224 | 19309 |  | runs/physical/yosys_crosscheck36/V3_e0p1c1/yosys_synth_xilinx.log |
| V3_e1p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 1} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 88 | 113 | 4968 | 19309 |  | runs/physical/yosys_crosscheck36/V3_e1p1c1/yosys_synth_xilinx.log |
| V4-H_e0p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 0} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 80 | 113 | 5358 | 19309 |  | runs/physical/yosys_crosscheck36/V4-H_e0p1c1/yosys_synth_xilinx.log |
| V4-H_e1p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 1} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 88 | 113 | 5102 | 19309 |  | runs/physical/yosys_crosscheck36/V4-H_e1p1c1/yosys_synth_xilinx.log |
| V4-R_e0p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 0} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 80 | 113 | 5320 | 19308 |  | runs/physical/yosys_crosscheck36/V4-R_e0p1c1/yosys_synth_xilinx.log |
| V4-R_e1p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 1} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 88 | 113 | 5064 | 19308 |  | runs/physical/yosys_crosscheck36/V4-R_e1p1c1/yosys_synth_xilinx.log |
| V4-RH_e0p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 0} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 80 | 113 | 5454 | 19308 |  | runs/physical/yosys_crosscheck36/V4-RH_e0p1c1/yosys_synth_xilinx.log |
| V4-RH_e1p1c1 | flash_attention_top | {"ENABLE_CROSS_Q": 1, "ENABLE_PREFETCH": 1, "EXP_MODE": 1} | 0 | True | True | 0 | 0 | 0 | 0 | 0 | 0 | 88 | 113 | 5198 | 19308 |  | runs/physical/yosys_crosscheck36/V4-RH_e1p1c1/yosys_synth_xilinx.log |
