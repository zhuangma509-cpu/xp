# Phase 3.5 Stage F 物理实现记录（Vivado 2018.1 OOC）

## 1. 口径、模板验证与 2018.1 适配

- 器件 `xc7a35tcpg236-1`，顶层固定 `flash_attention_top`，`-mode out_of_context`，`-flatten_hierarchy none`，`opt_design/place_design/route_design -directive Default`，`general.maxThreads=4`。所有实验使用相同配置、相同脚本、相同约束与相同时钟站点，仅 `version/EXP_MODE/prefetch/cross/clock period` 变化。
- `reference/ooc.tcl` 是未执行模板。正式脚本 `scripts/physical35.py` 从 manifest 显式源文件生成每个 run 的 `design.xdc`、`run.tcl`、`command.txt`：在 `synth_design` 前 `read_xdc`；时钟与输入/输出延迟在综合前生效；显式传 `-generic EXP_MODE=<0|1> -generic ENABLE_PREFETCH=<0|1> -generic ENABLE_CROSS_Q=<0|1>`；固定时钟站点并在 `synth.json`/`summary.json` 记录实际参数、顶层、part、源文件 SHA-256。
- 与模板的差异及原因：模板在 `synth_design` 后建时钟/设延迟且仅设 max 输入输出延迟；正式流程改为综合前读入完整 XDC（单个 `create_clock`，非时钟输入 174 bit（含 `rst_n`）与 227 bit 输出均设 max 和 min 2.000 ns 边界延迟），不添加 false_path/multicycle，不删端点，不降 DRC 等级。模板仅传递 `EXP_MODE`；正式流程传递全部三个 generics。模板只有 post_synth/post_place/post_route 三段，正式流程增加 `opt` 阶段快照，并在失败时保留最后成功阶段、未执行阶段记 `NOT_RUN`。
- 时钟站点：先用探针列出全部 32 个可用 `BUFGCTRL` 站点（`runs/physical/clock_site_probe/qsite_probe.log`），固定选择 `BUFGCTRL_X0Y16`，所有配置一致，综合后设置 `HD.CLK_SRC`。
- Vivado 2018.1 不支持模板/常用命令 `report_qor`，以及带 `-transition_time/-nets/-capacitance` 的 `report_timing`；`report_high_fanout_nets` 参数为 `-load_types` 而非 `-load_type`；`remove_from_collection`/`foreach_in_collection` 在该版本批处理环境不可用，已用等价 Tcl 过滤实现。首次尝试错误与探针日志保存在 `runs/physical/attempt_log/` 与 `runs/physical/clock_site_probe/`，正式 run 不含未成功命令。
- 结构复核（每个 run 的 `synth_design_checks.txt`/`route_design_checks.txt`）：402 顶层端口（227 输出 + 174 非时钟输入 + clk），`io_buffer_cells=0`（OOC 不插入 IBUF/OBUF，不把 402 bit 业务接口常量传播删掉），`clk_count=1`，`systolic_array_instances=1`，`mul35_instances=8`，DSP 总 80 = 阵列 64 + VPU 16；BRAM36 等效 4；V3 loader 三块缓存映射为 66 个 `RAM32M`（V0/V1/V2 为 0，OOC 全机 `RAM32M=66` 仅 V3）。
- ROM 初始化：每个 run 的 `<stage>_rom_init.tsv` 记录可映射 LUT 的 `INIT`。V0/V1/V2/V3 的 LUT 模式均为 8 个 `exp_rom_lut` 实例、640 leaf（448 LUT + 192 MUXF）、448 个 LUT INIT 全部非零；BASE2 模式均为 8 个 `exp_rom_base2` 实例、736 leaf（472 LUT + 264 MUXF）、472 个 LUT INIT 全部非零。早期 6 个 run（`V0_lut_10ns/V0_lut_20ns/V3_lut_20ns/V2_base2_10ns/V3_base2_10ns/V3_base2_20ns`）的原始 filter 未覆盖 `.rom/` 层级或把同级局部算术 LUT 计入，已用独立 `scripts/rom_probe.tcl` 对已保存 DCP 探测并归档证据，再只在派生 `summary.json` 中修正；原始 `*_design_checks.txt`、`run.tcl` 与日志未改写，具体说明见各 run `summary.json` 的 `rom_probe_note` 与 `reports/physical.csv` notes。

## 2. 约束与检查覆盖

- XDC 在 `synth_design` 前读入：`create_clock -name clk -period <period> [get_ports clk]`；`set_input_delay -max/-min 2.000 -clock clk` 覆盖所有非时钟输入（含异步复位 `rst_n`）；`set_output_delay -max/-min 2.000 -clock clk` 覆盖全部输出。无 false path、无 multicycle、无 clock group 例外、无删端点。
- 每个 run 保存 `synth/opt/place/route` 四阶段 `*_util.rpt`、`*_util_hier.rpt`、`*_timing.rpt`、`*_paths_max.rpt`、`*_paths_min.rpt`、`*_clock_util.rpt`、`*_clocks.rpt`、`*_check.rpt`、`*_drc.rpt`、`*_ram.rpt`、`*_design_checks.txt`、`*_rom_init.tsv`，以及 `route_status.rpt`、`route_congestion.rpt`、`route_high_fanout.rpt`、`tcl_stage_result.txt`、`summary.json`、`run_info.json`。所有 run 4 阶段均为 `OK`，无 `NOT_RUN`。
- 通过判定见 `reports/physical_summary.md`：工具完成、route_status 全部 routable 线网布线完成且 routing_errors=0、setup/hold/pulse-width 的 WNS/WHS/WPWS≥0 且 TNS/THS=0、`check_timing` 无未约束/无时钟异常、DRC 无阻断项。DRC 告警仅 `CFGBVS-1`、`CHECK-3`、`DPIP-1/DPOP-1/DPOP-2`、`REQP-1839`、`RTSTAT-10` 等在 OOC 边界下的 Warning，各 run 阻断项均为 0；`route_complete`、`route_timing_met`、`ooc_pass` 分开记录在 `reports/physical.csv`。

## 3. 实验结果（route 报告）

| 实验 | 模式 | 周期(ns) | 布线完成 | OOC 时序达标 | OOC 通过 | WNS(ns) | TNS(ns) | WHS(ns) | WPWS(ns) | LUT | LUTRAM | FF | BRAM36 | DSP | 最差 setup 路径（起 → 终，级数） |
|---|---|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| V0_lut_10ns | LUT | 10 | 是 | 否 | 否 | -7.108 | -39149.922 | 0.021 | 4.02 | 18371 | 0 | 35303 | 4 | 80 | `sm_row_reg[1]` → `u_softmax/mfinal_r_reg[36]`（30） |
| V0_lut_20ns | LUT | 20 | 是 | 是 | 是 | 0.057 | 0 | 0.022 | 9.02 | 18219 | 0 | 35303 | 4 | 80 | `sm_row_reg[1]` → `u_softmax/mfinal_r_reg[13]`（27） |
| V0_lut_15ns（补） | LUT | 15 | 是 | 否 | 否 | -3.357 | -179.325 | 0.010 | 6.52 | 18218 | 0 | 35303 | 4 | 80 | `sm_row_reg[1]` → `u_softmax/mfinal_r_reg[28]`（26） |
| V3_lut_10ns | LUT | 10 | 是 | 否 | 否 | -0.621 | -13.229 | 0.021 | 3.75 | 14647 | 264 | 24015 | 4 | 80 | `u_backend/fifo_f_reg[7][0]` → `sram_addr[21]`（9） |
| V3_lut_20ns | LUT | 20 | 是 | 是 | 是 | 3.308 | 0 | 0.013 | 8.75 | 14636 | 264 | 24015 | 4 | 80 | `u_backend/fifo_rd_reg[0]` → `sram_addr[32]`（9） |
| V3_lut_15ns（补） | LUT | 15 | 是 | 是 | 是 | 1.588 | 0 | 0.015 | 6.25 | 14635 | 264 | 24015 | 4 | 80 | `u_backend/fifo_rd_reg[3]` → `sram_wdata[37]`（2） |
| V0_base2_10ns | BASE2 | 10 | 是 | 否 | 否 | -13.652 | -141683.641 | 0.011 | 4.02 | 20503 | 0 | 35302 | 4 | 80 | `u_softmax/mfinal_r_reg[1]` → `u_exp8/out_exp_reg[107]`（40） |
| V0_base2_20ns | BASE2 | 20 | 是 | 否 | 否 | -4.521 | -520.154 | 0.010 | 9.02 | 20250 | 0 | 35302 | 4 | 80 | `mfinal_r_reg[0]` → `out_exp_reg[13]`（41） |
| V3_base2_10ns | BASE2 | 10 | 是 | 否 | 否 | -1.177 | -20.107 | 0.021 | 3.75 | 15569 | 264 | 24151 | 4 | 80 | `u_backend/fifo_rd_reg[1]_rep__2` → `sram_addr[32]`（9） |
| V3_base2_20ns | BASE2 | 20 | 是 | 是 | 是 | 3.149 | 0 | 0.005 | 8.75 | 15566 | 264 | 24151 | 4 | 80 | `u_array/FSM_sequential_state_reg[1]` → `u_pe/a_out_data_reg[0]`（2） |
| V1_lut_10ns | LUT | 10 | 是 | 否 | 否 | -6.163 | -37597.547 | 0.015 | 4.02 | 18361 | 0 | 35299 | 4 | 80 | `sm_row_reg[1]` → `u_softmax/mfinal_r_reg[0]`（28） |
| V1_base2_10ns | BASE2 | 10 | 是 | 否 | 否 | -14.035 | -120234.547 | 0.030 | 4.02 | 20505 | 0 | 35298 | 4 | 80 | `s_r_reg[148]` → `u_exp8/out_exp_reg[65]`（39） |
| V2_lut_10ns | LUT | 10 | 是 | 否 | 否 | -0.950 | -55.187 | 0.019 | 4.02 | 17539 | 0 | 36301 | 4 | 80 | `u_backend/fifo_rd_reg[0]` → `sram_addr[65]`（9） |
| V2_base2_10ns | BASE2 | 10 | 是 | 否 | 否 | -1.019 | -52.602 | 0.023 | 4.02 | 18471 | 0 | 36437 | 4 | 80 | `u_backend/fifo_f_reg[10][0]` → `sram_addr[65]`（8） |
| V2_lut_20ns（补） | LUT | 20 | 是 | 是 | 是 | 4.342 | 0 | 0.010 | 9.02 | 17533 | 0 | 36301 | 4 | 80 | `FSM_sequential_state_reg[2]` → `u_pe/c_out_reg[7]`（6） |
| V2_base2_20ns（补） | BASE2 | 20 | 是 | 是 | 是 | 4.397 | 0 | 0.007 | 9.02 | 18461 | 0 | 36437 | 4 | 80 | `h_cnt_reg[0]` → `u_pe/c_out_reg[9]`（6） |

- 全部 16 个 run 均完成完整布线：`route_status` 中全部 routable 线网已布通、`routing_errors=0`、unrouted=0；全部 setup/hold 路径检查覆盖（setup 路径数 67513–88910），通过的 run 失败端点数均为 0，hold 全部为 0 失败，pulse-width 失败为 0。10ns/15ns 失败仅属于 setup 时序未达标，不是 I/O、资源、拥塞、许可或脚本失败。
- 资源预算：所有 run LUT ≤20800（最大 20503，V0_base2_10ns）、FF ≤41600（最大 36437，V2_base2_20ns）、BRAM36 等效 4 ≤50、DSP 80 ≤90。余量见 `reports/physical_summary.md` 第 2 节。
- 两工具 DSP 分别报告、不取较小值：Vivado 全部为 80（阵列 64 + VPU 16）；Yosys 0.33 在 E0 全为 80，E1 下 V0/V1 为 96、V2/V3 为 88（见 `reports/yosys_vivado.md`）。Vivado BASE2 对常量乘法/ROM 的 DSP 映射路径与 Yosys 不同，差异原样保留并说明。
- loader 独立 OOC 复核：V2 旧 loader 与 V3 RAM loader 均在 10ns 完成布线并通过 OOC（WNS 0.268 / 0.024 ns）；V2 为 3830 LUT、12438 FF、FDRE 12288/FDCE 150、0 RAM32M；V3 为 888 LUT（Logic 624, Memory 264）、150 FF（FDRE 0/FDCE 150）、66 `RAM32M`。V3 整机较 V2 在 LUT 模式少约 2900 LUT、约 12200 FF，在 BASE2 模式少约 2900 LUT、约 12300 FF；V3 的 66 RAM32M 来自 loader 三块缓存，V2 为 0。

## 4. 最差路径变化与失败诊断

- V0/V1（LUT）：最差路径集中在旧 `softmax_frontend` 的长组合路径，从 `score_buf`/`sm_row` 经 max/减法/旧 Exp 查表到 `mfinal_r`；26–30 级逻辑，route setup 数据路径约 16–18 ns，10ns 下 WNS -6 至 -7 ns，20ns 下 V0 仅 +0.057 ns 通过而 V1 在 10ns 失败。BASE2 下旧 `exp_lane_base2` 组合路径更长（`mfinal_r` → `out_exp_reg`，39–41 级，约 23–24 ns），V0/V1 在 10ns 和 20ns 均失败（V0_base2_20ns WNS -4.521）。
- V2/V3：早归约与四级 Exp 流水移除了旧 Softmax/Exp 长路径，10ns 最差路径转移到后端输出到外部 SRAM 接口的组合路径（`u_backend/fifo_*` → `sram_addr/sram_wdata`），9 级左右、数据路径 7.0–7.6 ns，逻辑 2.3–2.7 ns、布线 4.2–5.1 ns；V2 的 10ns WNS -0.950/-1.019，V3 为 -0.621/-1.177，均因 2 ns 输出延迟边界下输出端口路径余量不足。20ns/15ns 时 V3 最差路径转为内部阵列/高扇出路径（如 V3_base2_20ns 的 `FSM→PE c_out` 2 级、布线占 95.8%，V3_lut_15ns 的 `fifo_rd→sram_wdata` 2 级、布线占 88.4%），说明瓶颈从逻辑级数转为布局布线延迟/端口边界。
- 失败 run 均已按任务书尝试并完成布线，保留原始 `route_timing.rpt`、`route_paths_max.rpt`、`route_status.rpt`、`summary.json` 与日志；没有因为时序失败跳过布线或隐藏失败。
- 未额外做 retiming/phys_opt/属性实验；四版消融结果均来自相同 baseline 脚本与指令，未混入实验性优化。

## 5. 候选选择与执行时间口径

- V3（ram）与 V2（pipe）功能周期相同（官方样例 1059 拍），但 V3 资源明显更小（LUT 14636 vs 17539 于 LUT/10ns，FF 24015 vs 36301；V3 66 RAM32M、loader FDRE 0 vs 12288），且 V3 在 LUT 模式通过 15ns（WNS +1.588）与 20ns，V2 未验证 15ns（10ns 失败约 1 ns；20ns 通过）。两者 10ns 均因输出接口路径差约 1 ns 未通过。因此建议采用 **V3**；如项目需要 V2 对比，V2 20ns 配对实验已补齐并保存在 `reports/physical.csv`。
- 官方样例周期数 N 使用本工作区实测：V0=1229，V1=1139，V2=1059，V3=1059。
- 共同通过档（LUT 20ns，V0 与 V3 均通过）：V0 1229×20 ns=24.58 µs，V3 1059×20 ns=21.18 µs，周期数比 1229/1059≈1.1605（同频约 1.161×，周期减少 13.83%）。
- 各自已验证最快 LUT 档：V3 在 15ns 通过，1059×15 ns=15.885 µs；V0 最快仅 20ns 通过，1229×20 ns=24.58 µs。BASE2 仅 V3 在 20ns 通过（1059×20 ns=21.18 µs），V0 BASE2 无通过周期，故不给出 BASE2 成对执行时间收益。以上只是 OOC 周期×拍数的算例，不代表实测 Fmax 或上板性能。

## 6. 限制与风险

- OOC 把 402-bit 正式业务接口视为芯片内部边界，不解决 `xc7a35tcpg236-1` 封装可用用户 IOB 数量不足的问题，也不代表可上板或实测 Fmax；IOB buffer 数为 0 是 OOC 设置的结果。
- 10ns 下 V3/V2 失败端点集中在外设接口 `sram_addr/sram_wdata` 输出路径，在完整芯片中需要 I/O 寄存器/引脚约束或更低频率；V3 在 15ns（LUT）/20ns（BASE2）通过仅证明该 OOC 边界与 2 ns 边界延迟假设下时序收敛。
- 未评估动态功耗/能耗或旁路活动率，不把旁路计数或 batch 数写成节能实测；未做额外物理优化/重定时实验。
- DCP 体积较大未放入交付 zip，索引见 `reports/dcp_index.csv`；原始 ROM filter 的历史差异已通过独立 DCP 探测和 `rom_probe_note` 说明，未删除失败记录。
