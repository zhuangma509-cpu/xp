# Vivado 2018.1 OOC 物理实现汇总

- 器件：`xc7a35tcpg236-1`，顶层：`flash_attention_top`，模式：`out_of_context`，固定层次 `-flatten_hierarchy none`，`opt_design/place_design/route_design -directive Default`，`general.maxThreads=4`。
- 约束：单时钟 `clk`，周期按实验配置；全部非时钟输入与全部输出均设置 max/min 2.000 ns 边界延迟；未使用 false_path/multicycle/删端点。XDC 在 `synth_design` 前由 `read_xdc` 读入，综合后设置 `HD.CLK_SRC=BUFGCTRL_X0Y16`（32 个可用 BUFGCTRL 站点中固定选择，所有配置相同）。
- 口径：OOC 把 402 位正式接口视作芯片内部边界；**不解决 xc7a35t cpg236 封装可用用户 IOB 不足的问题，也不代表上板成功或实测 Fmax**。
- 通过判定：工具完成、`route_status` 显示所有 routable nets 全部布通且 routing_errors=0、setup/hold/pulse-width 的 WNS/WHS/WPWS≥0 且 TNS/THS/TPWS=0、`check_timing` 无未约束/无时钟等异常、DRC 无阻断项、无未解释未约束路径；本表将工具完成/布线完成/时序达标/OOC 口径通过分开记录。

## 1. 各实验阶段结果（route 报告）

| 实验 | 模式 | 周期(ns) | 阶段状态 | 工具完成 | 布线完成 | 时序达标 | OOC口径通过 | WNS(ns) | TNS(ns) | WHS(ns) | THS(ns) | WPWS(ns) | PW fail | 未约束端口检查 | DRC 阻断/告警 |
|---|---|---:|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| V0_base2_10ns | BASE2 | 10 | OK | 是 | 是 | 否 | 否 | -13.652 | -141683.641 | 0.011 | 0 | 4.02 | 0 | 0 | 0/390 |
| V0_base2_20ns | BASE2 | 20 | OK | 是 | 是 | 否 | 否 | -4.521 | -520.154 | 0.01 | 0 | 9.02 | 0 | 0 | 0/390 |
| V0_lut_10ns | LUT | 10 | OK | 是 | 是 | 否 | 否 | -7.108 | -39149.922 | 0.021 | 0 | 4.02 | 0 | 0 | 0/390 |
| V0_lut_15ns | LUT | 15 | OK | 是 | 是 | 否 | 否 | -3.357 | -179.325 | 0.01 | 0 | 6.52 | 0 | 0 | 0/390 |
| V0_lut_20ns | LUT | 20 | OK | 是 | 是 | 是 | 是 | 0.057 | 0 | 0.022 | 0 | 9.02 | 0 | 0 | 0/390 |
| V1_base2_10ns | BASE2 | 10 | OK | 是 | 是 | 否 | 否 | -14.035 | -120234.547 | 0.03 | 0 | 4.02 | 0 | 0 | 0/390 |
| V1_lut_10ns | LUT | 10 | OK | 是 | 是 | 否 | 否 | -6.163 | -37597.547 | 0.015 | 0 | 4.02 | 0 | 0 | 0/390 |
| V2_base2_10ns | BASE2 | 10 | OK | 是 | 是 | 否 | 否 | -1.019 | -52.602 | 0.023 | 0 | 4.02 | 0 | 0 | 0/390 |
| V2_base2_20ns | BASE2 | 20 | OK | 是 | 是 | 是 | 是 | 4.397 | 0 | 0.007 | 0 | 9.02 | 0 | 0 | 0/390 |
| V2_lut_10ns | LUT | 10 | OK | 是 | 是 | 否 | 否 | -0.95 | -55.187 | 0.019 | 0 | 4.02 | 0 | 0 | 0/390 |
| V2_lut_20ns | LUT | 20 | OK | 是 | 是 | 是 | 是 | 4.342 | 0 | 0.01 | 0 | 9.02 | 0 | 0 | 0/390 |
| V3_base2_10ns | BASE2 | 10 | OK | 是 | 是 | 否 | 否 | -1.177 | -20.107 | 0.021 | 0 | 3.75 | 0 | 0 | 0/391 |
| V3_base2_20ns | BASE2 | 20 | OK | 是 | 是 | 是 | 是 | 3.149 | 0 | 0.005 | 0 | 8.75 | 0 | 0 | 0/391 |
| V3_lut_10ns | LUT | 10 | OK | 是 | 是 | 否 | 否 | -0.621 | -13.229 | 0.021 | 0 | 3.75 | 0 | 0 | 0/391 |
| V3_lut_15ns | LUT | 15 | OK | 是 | 是 | 是 | 是 | 1.588 | 0 | 0.015 | 0 | 6.25 | 0 | 0 | 0/391 |
| V3_lut_20ns | LUT | 20 | OK | 是 | 是 | 是 | 是 | 3.308 | 0 | 0.013 | 0 | 8.75 | 0 | 0 | 0/391 |

阶段状态列取自 `tcl_stage_result.txt`（synth/opt/place/route 与 NOT_RUN）；数值缺失保持空白/—，不填 0。DRC 中的 `CFGBVS-1`（缺配置 bank 电压属性）与 `RTSTAT-10`（无 routable load 的线网提示）在本 OOC 边界为 Warning；具体规则按各 run 的 `<stage>_drc.rpt` 分类记录。

## 2. 资源用量与预算余量（route，未布通则最后成功阶段）

| 实验 | 统计阶段 | LUT | LUT 余量(20800) | LUTRAM | FF | FF 余量(41600) | BRAM36等效 | BRAM余量(50) | DSP | DSP余量(90) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| V0_base2_10ns | route | 20503 | 297 | 0 | 35302 | 6298 | 4 | 46 | 80 | 10 |
| V0_base2_20ns | route | 20250 | 550 | 0 | 35302 | 6298 | 4 | 46 | 80 | 10 |
| V0_lut_10ns | route | 18371 | 2429 | 0 | 35303 | 6297 | 4 | 46 | 80 | 10 |
| V0_lut_15ns | route | 18218 | 2582 | 0 | 35303 | 6297 | 4 | 46 | 80 | 10 |
| V0_lut_20ns | route | 18219 | 2581 | 0 | 35303 | 6297 | 4 | 46 | 80 | 10 |
| V1_base2_10ns | route | 20505 | 295 | 0 | 35298 | 6302 | 4 | 46 | 80 | 10 |
| V1_lut_10ns | route | 18361 | 2439 | 0 | 35299 | 6301 | 4 | 46 | 80 | 10 |
| V2_base2_10ns | route | 18471 | 2329 | 0 | 36437 | 5163 | 4 | 46 | 80 | 10 |
| V2_base2_20ns | route | 18461 | 2339 | 0 | 36437 | 5163 | 4 | 46 | 80 | 10 |
| V2_lut_10ns | route | 17539 | 3261 | 0 | 36301 | 5299 | 4 | 46 | 80 | 10 |
| V2_lut_20ns | route | 17533 | 3267 | 0 | 36301 | 5299 | 4 | 46 | 80 | 10 |
| V3_base2_10ns | route | 15569 | 5231 | 264 | 24151 | 17449 | 4 | 46 | 80 | 10 |
| V3_base2_20ns | route | 15566 | 5234 | 264 | 24151 | 17449 | 4 | 46 | 80 | 10 |
| V3_lut_10ns | route | 14647 | 6153 | 264 | 24015 | 17585 | 4 | 46 | 80 | 10 |
| V3_lut_15ns | route | 14635 | 6165 | 264 | 24015 | 17585 | 4 | 46 | 80 | 10 |
| V3_lut_20ns | route | 14636 | 6164 | 264 | 24015 | 17585 | 4 | 46 | 80 | 10 |

Vivado 的 `LUT as Logic` 与 `LUT as Distributed RAM` 分开列在原始 `*_util.rpt`；上表 `lut` 为 `Slice LUTs`（含 LUT as Memory），`lutram` 为 `LUT as Distributed RAM`。超出预算的差值会显示为负数。

## 3. 综合/实现配置与结构复核（来自每个 run 的 `*_design_checks.txt`）

| 实验 | 读取阶段 | 顶层端口数 | 输出位 | 输入位(非clk) | IOB buffer 单元 | clk 数/周期 | HD.CLK_SRC | systolic_array 实例 | mul35 实例 | DSP 总/阵列/VPU | RAM32M/RAM64M/RAM128X1D | RAMB18/36 | FDRE/FDCE | ROM LUT 单元(含非零 INIT) |
|---|---|---:|---:|---:|---:|---|---|---:|---:|---|---:|---|---|---|
| V0_base2_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 472 (472) |
| V0_base2_20ns | synth | 402 | 227 | 174 | 0 | 1/20.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 472 (472) |
| V0_lut_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 448 (448) |
| V0_lut_15ns | synth | 402 | 227 | 174 | 0 | 1/15.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 448 (448) |
| V0_lut_20ns | synth | 402 | 227 | 174 | 0 | 1/20.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 448 (448) |
| V1_base2_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 472 (472) |
| V1_lut_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 448 (448) |
| V2_base2_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 472 (472) |
| V2_base2_20ns | synth | 402 | 227 | 174 | 0 | 1/20.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 472 (472) |
| V2_lut_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 448 (448) |
| V2_lut_20ns | synth | 402 | 227 | 174 | 0 | 1/20.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 0/0/0 | 0/4 | —/— | 448 (448) |
| V3_base2_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 66/0/0 | 0/4 | —/— | 472 (472) |
| V3_base2_20ns | synth | 402 | 227 | 174 | 0 | 1/20.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 66/0/0 | 0/4 | —/— | 472 (472) |
| V3_lut_10ns | synth | 402 | 227 | 174 | 0 | 1/10.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 66/0/0 | 0/4 | —/— | 448 (448) |
| V3_lut_15ns | synth | 402 | 227 | 174 | 0 | 1/15.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 66/0/0 | 0/4 | —/— | 448 (448) |
| V3_lut_20ns | synth | 402 | 227 | 174 | 0 | 1/20.000 ns | BUFGCTRL_X0Y16 | 1 | 8 | 80/64/16 | 66/0/0 | 0/4 | —/— | 448 (448) |

所有 run 的 `io_buffer_cells` 应为 0（OOC 未插入 IBUF/OBUF），顶层业务端口保留；`params_bound` 由 `vivado.log` 中综合参数绑定行解析后写入 `reports/physical.csv` 的 notes。ROM 的 `INIT` 逐 LUT 记录在各 run 的 `<stage>_rom_init.tsv`，上表括号内为非零 INIT 的 LUT 数。

## 4. 独立 loader Vivado OOC 复核（Stage D/F 交叉核对）

| 实验 | 源文件 | 周期(ns) | 阶段 | 布线完成 | 时序达标 | OOC口径通过 | WNS/WHS/WPWS(ns) | LUT/LUTRAM/FF | RAM32M(util/check) | FDRE/FDCE | 说明 |
|---|---|---:|---|---|---|---|---|---|---|---|---|---|
| loader_v2_10ns | `rtl/phase2/phase2_loader.v` | 10 | OK | 是 | 是 | 是 | 0.268/0.096/4.5 | 3830/0/12438 | —/0 | 12288/150 | prim_RAM32M=0, LUT_as_Distributed_RAM=0 |
| loader_v3_10ns | `rtl/phase35/phase2_loader_ram.v` | 10 | OK | 是 | 是 | 是 | 0.024/0.148/3.75 | 888/264/150 | —/66 | —/150 | prim_RAM32M=66, LUT_as_Distributed_RAM=264 |

loader 实验使用同一器件/时钟站点/2 ns 边界 XDC 口径，但顶层为 `phase2_loader`，仅作 V2 vs V3 cache 存储映射与资源交叉核对，不计入 12 个整机主实验，也不写入 25 列 `reports/physical.csv`。

## 5. 最差路径摘要（route，来自 `route_timing.rpt`/`route_paths_*.rpt`）

| 实验 | WNS(ns) | Setup 起点 → 终点 | 逻辑级数 | 数据路径(ns) | 逻辑(ns/%) | 布线(ns/%) | Hold 起点 → 终点 | WHS(ns) |
|---|---:|---|---:|---:|---|---|---:|---:|
| V0_base2_10ns | -13.652 | u_core/u_softmax/mfinal_r_reg[1]/C → u_core/u_softmax/u_exp8/out_exp_reg[107]/D | 40 | 23.527 | 9.988/42.453% | 13.539/57.547% | u_core/u_backend/u_vpu/g_mul[5].u_mul/hi_reg[5]/C → u_core/u_backend/u_vpu/g_mul[5].u_mul/hi2_reg[5]/D | 0.011 |
| V0_base2_20ns | -4.521 | u_core/u_softmax/mfinal_r_reg[0]/C → u_core/u_softmax/u_exp8/out_exp_reg[13]/D | 41 | 24.377 | 10.481/42.996% | 13.896/57.004% | u_core/u_backend/u_vpu/alpha8_s1_reg[52]/C → u_core/u_backend/u_vpu/alpha8_s2_reg[52]/D | 0.01 |
| V0_lut_10ns | -7.108 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[36]/D | 30 | 17.168 | 6.747/39.299% | 10.421/60.701% | u_core/u_backend/u_vpu/u_s0_reg[213]/C → u_core/u_backend/u_vpu/u_s1_reg[213]/D | 0.021 |
| V0_lut_15ns | -3.357 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[28]/D | 26 | 18.34 | 6.859/37.398% | 11.481/62.602% | u_core/u_backend/u_vpu/alpha8_s1_reg[66]/C → u_core/u_backend/u_vpu/alpha8_s2_reg[66]/D | 0.01 |
| V0_lut_20ns | 0.057 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[13]/D | 27 | 19.818 | 7.022/35.433% | 12.796/64.567% | u_core/u_backend/d_arr_reg[3][1]/C → u_core/u_backend/u_inv/d_lat_reg[64]/D | 0.022 |
| V1_base2_10ns | -14.035 | u_core/u_softmax/s_r_reg[148]/C → u_core/u_softmax/u_exp8/out_exp_reg[65]/D | 39 | 23.888 | 10.159/42.527% | 13.729/57.473% | u_core/u_backend/u_vpu/u_s0_reg[91]/C → u_core/u_backend/u_vpu/u_s1_reg[91]/D | 0.03 |
| V1_lut_10ns | -6.163 | u_core/sm_row_reg[1]/C → u_core/u_softmax/mfinal_r_reg[0]/D | 28 | 16.04 | 6.794/42.356% | 9.246/57.644% | u_core/u_backend/d_arr_reg[2][12]/C → u_core/u_backend/u_inv/d_lat_reg[54]/D | 0.015 |
| V2_base2_10ns | -1.019 | u_core/u_backend/fifo_f_reg[10][0]/C → sram_addr[65] | 8 | 7.379 | 2.332/31.602% | 5.047/68.398% | u_core/u_backend/u_vpu/alpha8_s0_reg[58]/C → u_core/u_backend/u_vpu/alpha8_s1_reg[58]/D | 0.023 |
| V2_base2_20ns | 4.397 | u_core/h_cnt_reg[0]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[9]/D | 6 | 15.539 | 5.091/32.762% | 10.448/67.238% | u_core/u_backend/u_vpu/res_u_s3_reg[135]/C → u_core/u_backend/u_vpu/out_scaled_reg[135]/D | 0.007 |
| V2_lut_10ns | -0.95 | u_core/u_backend/fifo_rd_reg[0]/C → sram_addr[65] | 9 | 7.303 | 2.636/36.097% | 4.667/63.903% | u_core/u_backend/u_vpu/d2_s0_reg[56]/C → u_core/u_backend/u_vpu/d2_s1_reg[56]/D | 0.019 |
| V2_lut_20ns | 4.342 | u_core/FSM_sequential_state_reg[2]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[7]/D | 6 | 15.569 | 4.758/30.56% | 10.811/69.44% | u_core/u_backend/u_vpu/d2_s0_reg[39]/C → u_core/u_backend/u_vpu/d2_s1_reg[39]/D | 0.01 |
| V3_base2_10ns | -1.177 | u_core/u_backend/fifo_rd_reg[1]_rep__2/C → sram_addr[32] | 9 | 7.588 | 2.498/32.918% | 5.09/67.082% | u_core/u_backend/u_vpu/g_mul[7].u_mul/hi2_reg[15]/C → u_core/u_backend/u_vpu/g_mul[7].u_mul/p_reg[49]/D | 0.021 |
| V3_base2_20ns | 3.149 | u_core/u_array/FSM_sequential_state_reg[1]/C → u_core/u_array/g_row[5].g_col[2].u_pe/a_out_data_reg[0]/D | 2 | 16.677 | 0.704/4.221% | 15.973/95.779% | u_core/u_backend/u_vpu/g_mul[6].u_mul/hi_reg[14]/C → u_core/u_backend/u_vpu/g_mul[6].u_mul/hi2_reg[14]/D | 0.005 |
| V3_lut_10ns | -0.621 | u_core/u_backend/fifo_f_reg[7][0]/C → sram_addr[21] | 9 | 6.964 | 2.742/39.373% | 4.222/60.627% | u_core/u_backend/u_vpu/g_mul[4].u_mul/hi2_reg[14]/C → u_core/u_backend/u_vpu/g_mul[4].u_mul/p_reg[48]/D | 0.021 |
| V3_lut_15ns | 1.588 | u_core/u_backend/fifo_rd_reg[3]/C → sram_wdata[37] | 2 | 9.755 | 1.135/11.635% | 8.62/88.365% | u_core/u_softmax/g_lane[5].u_lane/lut.val3_reg[7]/C → u_core/u_softmax/g_lane[5].u_lane/lut.z_reg[7]/D | 0.015 |
| V3_lut_20ns | 3.308 | u_core/u_backend/fifo_rd_reg[0]/C → sram_addr[32] | 9 | 12.92 | 2.85/22.058% | 10.07/77.942% | u_core/u_backend/u_vpu/d1_s1_reg[82]/C → u_core/u_backend/u_vpu/d1_s2_reg[82]/D | 0.013 |

完整各阶段（synth/opt/place/route）见 `reports/key_paths.csv` 与 `reports/key_path_comparison.md`；15 条最差 setup/hold 路径在各自 run 的 `<stage>_paths_max.rpt`/`<stage>_paths_min.rpt`。
