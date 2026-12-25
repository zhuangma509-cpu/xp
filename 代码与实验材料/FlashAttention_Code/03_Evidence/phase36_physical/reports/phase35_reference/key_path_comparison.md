# 关键路径实测对比（由 Vivado 报告自动抽取）

数据直接来自 `runs/physical/<exp>/<stage>_timing.rpt` 的首条最差 setup/hold 路径与 `summary.json`。WNS/WHS 单位 ns；逻辑/布线延迟占比按四舍五入原值。

## LUT 模式

| 实验 | 周期(ns) | 阶段 | WNS | WHS | 最差 Setup 起点 → 终点 | 级数 | 逻辑/布线(ns, 占比) |
|---|---:|---|---:|---:|---|---:|---|
| V0_lut_10ns | 10.0 | synth | -5.144 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.33 (48.88%) / 7.666 (51.12%) |
| V0_lut_10ns | 10.0 | opt | -5.144 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.33 (48.88%) / 7.666 (51.12%) |
| V0_lut_10ns | 10.0 | place | -5.47 | -0.05 | u_core/score_buf_reg[7][192]/C → u_core/u_softmax/mfinal_r_reg[36]/D | 30 | 7.015 (45.162%) / 8.518 (54.838%) |
| V0_lut_10ns | 10.0 | route | -7.108 | 0.021 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[36]/D | 30 | 6.747 (39.299%) / 10.421 (60.701%) |
| V0_lut_15ns | 15.0 | synth | -0.139 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.324 (48.856%) / 7.667 (51.144%) |
| V0_lut_15ns | 15.0 | opt | -0.139 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.324 (48.856%) / 7.667 (51.144%) |
| V0_lut_15ns | 15.0 | place | -1.367 | -0.141 | u_core/score_buf_reg[3][3]/C → u_core/u_softmax/mfinal_r_reg[10]/D | 30 | 7.285 (44.606%) / 9.047 (55.394%) |
| V0_lut_15ns | 15.0 | route | -3.357 | 0.01 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[28]/D | 26 | 6.859 (37.398%) / 11.481 (62.602%) |
| V0_lut_20ns | 20.0 | synth | 4.861 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.324 (48.856%) / 7.667 (51.144%) |
| V0_lut_20ns | 20.0 | opt | 4.861 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.324 (48.856%) / 7.667 (51.144%) |
| V0_lut_20ns | 20.0 | place | 1.539 | -0.086 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[12]/D | 25 | 7.009 (38.126%) / 11.375 (61.874%) |
| V0_lut_20ns | 20.0 | route | 0.057 | 0.022 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[13]/D | 27 | 7.022 (35.433%) / 12.796 (64.567%) |
| V1_lut_10ns | 10.0 | synth | -5.144 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.33 (48.88%) / 7.666 (51.12%) |
| V1_lut_10ns | 10.0 | opt | -5.144 | 0.265 | u_core/score_buf_reg[7][186]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 30 | 7.33 (48.88%) / 7.666 (51.12%) |
| V1_lut_10ns | 10.0 | place | -4.799 | -0.107 | u_core/score_buf_reg[7][9]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 28 | 7.095 (48.43%) / 7.555 (51.57%) |
| V1_lut_10ns | 10.0 | route | -6.163 | 0.015 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 28 | 6.794 (42.356%) / 9.246 (57.644%) |
| V2_lut_10ns | 10.0 | synth | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_lut_10ns | 10.0 | opt | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_lut_10ns | 10.0 | place | -0.685 | -0.054 | u_core/FSM_sequential_state_reg[3]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[27]/D | 6 | 4.758 (44.701%) / 5.886 (55.299%) |
| V2_lut_10ns | 10.0 | route | -0.95 | 0.019 | u_core/u_backend/fifo_rd_reg[0]/C → sram_addr[65] | 9 | 2.636 (36.097%) / 4.667 (63.903%) |
| V2_lut_20ns | 20.0 | synth | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_lut_20ns | 20.0 | opt | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_lut_20ns | 20.0 | place | 5.08 | -0.083 | u_core/FSM_sequential_state_reg[4]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[3]/D | 6 | 4.946 (33.351%) / 9.884 (66.649%) |
| V2_lut_20ns | 20.0 | route | 4.342 | 0.01 | u_core/FSM_sequential_state_reg[2]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[7]/D | 6 | 4.758 (30.56%) / 10.811 (69.44%) |
| V3_lut_10ns | 10.0 | synth | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_lut_10ns | 10.0 | opt | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_lut_10ns | 10.0 | place | -0.16 | -0.081 | u_core/u_backend/fifo_f_reg[7][0]/C → sram_addr[32] | 8 | 2.501 (38.453%) / 4.003 (61.547%) |
| V3_lut_10ns | 10.0 | route | -0.621 | 0.021 | u_core/u_backend/fifo_f_reg[7][0]/C → sram_addr[21] | 9 | 2.742 (39.373%) / 4.222 (60.627%) |
| V3_lut_15ns | 15.0 | synth | 5.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_lut_15ns | 15.0 | opt | 5.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_lut_15ns | 15.0 | place | 1.087 | -0.137 | u_core/FSM_sequential_state_reg[4]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[27]/D | 6 | 5.136 (37.153%) / 8.688 (62.847%) |
| V3_lut_15ns | 15.0 | route | 1.588 | 0.015 | u_core/u_backend/fifo_rd_reg[3]/C → sram_wdata[37] | 2 | 1.135 (11.635%) / 8.62 (88.365%) |
| V3_lut_20ns | 20.0 | synth | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_lut_20ns | 20.0 | opt | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_lut_20ns | 20.0 | place | 4.566 | -0.054 | u_core/u_backend/fifo_rd_reg[0]/C → sram_addr[65] | 9 | 2.698 (23.133%) / 8.965 (76.867%) |
| V3_lut_20ns | 20.0 | route | 3.308 | 0.013 | u_core/u_backend/fifo_rd_reg[0]/C → sram_addr[32] | 9 | 2.85 (22.058%) / 10.07 (77.942%) |

## BASE2 模式

| 实验 | 周期(ns) | 阶段 | WNS | WHS | 最差 Setup 起点 → 终点 | 级数 | 逻辑/布线(ns, 占比) |
|---|---:|---|---:|---:|---|---:|---|
| V0_base2_10ns | 10.0 | synth | -12.308 | 0.265 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 33 | 9.05 (40.839%) / 13.11 (59.161%) |
| V0_base2_10ns | 10.0 | opt | -12.308 | 0.265 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 33 | 9.05 (40.839%) / 13.11 (59.161%) |
| V0_base2_10ns | 10.0 | place | -12.1 | -0.134 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[110]/D | 36 | 9.524 (43.189%) / 12.528 (56.811%) |
| V0_base2_10ns | 10.0 | route | -13.652 | 0.011 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 40 | 9.988 (42.453%) / 13.539 (57.547%) |
| V0_base2_20ns | 20.0 | synth | -2.414 | 0.265 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 34 | 9.32 (41.858%) / 12.946 (58.142%) |
| V0_base2_20ns | 20.0 | opt | -2.414 | 0.265 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 34 | 9.32 (41.858%) / 12.946 (58.142%) |
| V0_base2_20ns | 20.0 | place | -3.617 | -0.047 | u_core/u_softmax/mfinal_r_reg[0]/C → u_core/u_softmax/u_exp8/out_exp_reg[64]/D | 38 | 10.573 (45.059%) / 12.892 (54.941%) |
| V0_base2_20ns | 20.0 | route | -4.521 | 0.01 | u_core/u_softmax/mfinal_r_reg[0]/C → u_core/u_softmax/u_exp8/out_exp_reg[13]/D | 41 | 10.481 (42.996%) / 13.896 (57.004%) |
| V1_base2_10ns | 10.0 | synth | -12.308 | 0.265 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 33 | 9.05 (40.839%) / 13.11 (59.161%) |
| V1_base2_10ns | 10.0 | opt | -12.308 | 0.265 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 33 | 9.05 (40.839%) / 13.11 (59.161%) |
| V1_base2_10ns | 10.0 | place | -12.621 | -0.058 | u_core/u_softmax/mfinal_r_reg[0]/C → u_core/u_softmax/u_exp8/out_exp_reg[58]/D | 34 | 8.831 (39.151%) / 13.725 (60.849%) |
| V1_base2_10ns | 10.0 | route | -14.035 | 0.03 | u_core/u_softmax/s_r_reg[148]/C → u_core/u_softmax/u_exp8/out_exp_reg[65]/D | 39 | 10.159 (42.527%) / 13.729 (57.473%) |
| V2_base2_10ns | 10.0 | synth | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_base2_10ns | 10.0 | opt | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_base2_10ns | 10.0 | place | -0.693 | -0.12 | u_core/u_backend/fifo_f_reg[10][0]/C → sram_addr[32] | 9 | 2.637 (37.383%) / 4.417 (62.617%) |
| V2_base2_10ns | 10.0 | route | -1.019 | 0.023 | u_core/u_backend/fifo_f_reg[10][0]/C → sram_addr[65] | 8 | 2.332 (31.602%) / 5.047 (68.398%) |
| V2_base2_20ns | 20.0 | synth | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_base2_20ns | 20.0 | opt | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V2_base2_20ns | 20.0 | place | 3.98 | -0.112 | u_core/FSM_sequential_state_reg[3]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[9]/D | 6 | 4.761 (29.966%) / 11.127 (70.034%) |
| V2_base2_20ns | 20.0 | route | 4.397 | 0.007 | u_core/h_cnt_reg[0]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[9]/D | 6 | 5.091 (32.762%) / 10.448 (67.238%) |
| V3_base2_10ns | 10.0 | synth | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_base2_10ns | 10.0 | opt | 0.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_base2_10ns | 10.0 | place | -0.957 | -0.134 | u_core/u_backend/fifo_f_reg[2][0]/C → sram_addr[32] | 8 | 2.436 (33.062%) / 4.932 (66.938%) |
| V3_base2_10ns | 10.0 | route | -1.177 | 0.021 | u_core/u_backend/fifo_rd_reg[1]_rep__2/C → sram_addr[32] | 9 | 2.498 (32.918%) / 5.09 (67.082%) |
| V3_base2_20ns | 20.0 | synth | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_base2_20ns | 20.0 | opt | 10.046 | 0.265 | u_core/u_backend/fifo_f_reg[7][1]/C → u_core/unique_cnt_reg[15]/D | 13 | 3.398 (34.652%) / 6.408 (65.348%) |
| V3_base2_20ns | 20.0 | place | 4.429 | -0.142 | u_core/FSM_sequential_state_reg[4]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[17]/D | 6 | 4.943 (32.0%) / 10.504 (68.0%) |
| V3_base2_20ns | 20.0 | route | 3.149 | 0.005 | u_core/u_array/FSM_sequential_state_reg[1]/C → u_core/u_array/g_row[5].g_col[2].u_pe/a_out_data_reg[0]/D | 2 | 0.704 (4.221%) / 15.973 (95.779%) |

完整各阶段（含 opt/place）字段见 `reports/key_paths.csv`；逐项报告文本见 `runs/physical/<exp>/{synth,opt,place,route}_timing.rpt`。
