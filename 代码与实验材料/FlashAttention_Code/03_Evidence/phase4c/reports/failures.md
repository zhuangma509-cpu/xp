# 阶段 4C 失败与回退记录

本文件如实记录 4C 过程中遇到的工程失败、原因、修复与复测结果；失败后均未修改 4B 原始包、输入期望值或验收语义。原始 4B 包 `FlashAttention_Phase4B_Review.zip` 与 V4-RH 未改动；复用 `rtl/fp8.v`、`rtl/tile.v` 未改动（SHA-256 与 4B 一致，见 `reports/freeze_rtl.json`）。

## 1. 测试台/仿真失败（均为测试台或工具配置问题，不是 RTL 功能失败）

1. **`tb_k_mid_ctrl.v` 第一次运行 FAIL（expected word 计数与尾部空泡）**：初版期望计数误写为 `9*128`（实际有 10 次接收检查：帧 0..4、5 气泡、6/7 连续、再复验 0/1/2）；同时 `send_frame_with_bubbles` 在最后一个输入 beat 后多加了尾部 idle，导致 DUT 在空泡期已开始输出而被 TB 当作意外输出。修复：计数改为 `10*128`，删除尾部多余 idle；未改任何输入或期望文件。复跑 PASS `frames_checked=10 words_checked=1280 edges=2789 errors=0`。初次 FAIL 的原始日志被同一路径复跑覆盖，此处按实际观察记录，未伪造历史日志。
2. **`tb_k_mid_to_tile4.v` 第一次联合仿真 FAIL（row_id 比较错误）**：TB 用 `tile_row_id !== tile_rows[2:0]` 检查正式 `tile`（N=4）的行号，而 `tile_rows[2:0]` 是模 8 低 3 位，对行 4..7、12..15 等必然不等，首次运行报约 6400 处 row_id 不匹配；同时观察到的 raw SUM 数值已经正确。修复：比较改为 `tile_row_id !== (tile_rows % 4)`，未改 DUT、复用 RTL、输入或期望 Score。复跑 PASS `frames=200 mid_words=25600 mid_bytes=102400 tile_rows=12800 scores=51200 errors=0`，51200 个 Score 与 4B `model.npy[1]` 逐元素相等，首个不匹配为空。初次 FAIL 原始日志被复跑覆盖，仅保留此处记录与当前 PASS 日志。
3. **XSim 首次 xelab 全部 6 个用例失败：XSIM 43-4099 缺 timescale**：新增 `rtl/k_mid_pre.v` 与 `rtl/k_direct4.v` 初版无 `` `timescale``，而设计包含带 timescale 的复用模块，XSim 报 `Module k_mid_pre doesn't have a timescale but at least one module in design has a timescale`。修复：仅给两个 4C 新 RTL 文件顶部加 `` `timescale 1ns/1ps``（4B 复用的 `fp8.v`/`tile.v` 未动，hash 不变）；Icarus 复测与 XSim 六用例全部 PASS。初次失败日志在 `runs/xsim/*` 重跑时被覆盖，错误原文记于此处及会话记录。
4. **`run_icarus.py` direct 测试补丁语法错误**：补丁写入时字符串换行转义错误，`py_compile` 在运行前拦截；改为正常 `\n` 后重跑 `--only all`，四个测试（all200 stream、joint、ctrl、direct）全部 PASS。该错误未产生仿真结果，不涉及任何数据修改。

## 2. 功能失败反例（设计真实存在的最坏误差，保留在结果中）

软件最坏输出误差反例（完整见 `results/counterexamples.json`，均为真实计算结果，没有剔除）：

- `E4-direct`：`fresh_wide_04` 第 11 行第 22 列，原始前二 gap 4673.0，量化后赢家翻转，输出误差 +249.836。
- `E4-mid`：`new_wide_15` 第 7 行第 11 列，原始前二 gap 2277.25，量化后赢家翻转，输出误差 -252.344。
- `E4-first`：`new_wide_12` 第 1 行第 27 列，原始前二 gap 7954.33，量化后赢家翻转，输出误差 +253.176。
- `U8`：`fresh_rare_06` 第 5 行第 14 列，原始前二 gap 6.045，量化后赢家翻转，输出误差 -243.572。
- `Switch-direct` / `Switch-mid`：`fresh_wide_04` 第 7 行第 31 列，触发走 U8 后赢家翻转，输出误差 +213.244。

压力集上 `E4-mid` 在 near 类均值为 6.6748，略差于 `E4-direct` 的 6.5578，且整体略差于 `E4-first`；`Switch-mid` 在 stress 上配对比 `Switch-direct` 差 +0.0142。这些回退均如实写入 `reports/software_report.md`。

## 3. 硬件/物理阶段问题

记录如下，原始报告与日志均保留在 `runs/vivado/`：

1. **对照 `k_direct4`：无失败**。一次跑到布局布线完成，`status=PASS`，`rc=0`，耗时 166.51 s。
2. **`k_mid_pre` 第 0 轮（修复前）时序失败 `TIMING_FAIL`**：首版把读缓存、减中点、取绝对值、编码全部放在一个组合判决链里，Vivado 路线后 WNS = -5.457 ns、TNS = -185.139 ns、148/3625 条 setup 失败；hold WHS = +0.170 ns 满足；布线完成 2220/2220、routing_errors = 0；DRC 2 个 warning（CFGBVS-1、RTSTAT-10，blocking 0）；check_timing 非零项 0、未约束路径 0。最差路径 `rd_idx_reg -> 异步分布式 RAM frame_buf -> r3_18/abs/encoder -> out_word_reg`，数据 15.432 ns（逻辑 6.239 + 走线 9.193），22 级；`frame_buf` 被映射为分布式 LUTRAM（RAMD64E 172、RAM64M 42 等）。失败现场完整归档于 `runs/vivado/repair_round0/k_mid_pre_timing_fail/`（含 summary、日志、报告、Tcl/XDC），修复前源码 SHA-256 `f5ac78ce0b49c38e2a385116c1e5693e6443155049f72494baa0b067fcadc8e4`。
3. **唯一一轮针对性时序修复（round1）**：只改新增 `rtl/k_mid_pre.v`，将单周期链拆成 A（读 64 bit 缓存字并打拍 4 组 min/max）→ B1（显式 18 位有符号残差、取绝对值与符号）→ B2（规格化与 RNE 进位判决）→ B3（加进位、附符号、打包输出），保留同一套功能语义和握手，未动约束、未降频、未用时序例外，也未改复用 `fp8.v`/`tile.v`。功能复测全部逐字一致（Icarus all200/joint/ctrl/direct、XSim 6 用例），见 `rtl_report.md`。综合后最差路径 `b1_abs2_reg[7] -> b2_eu2_reg[8]` 曾报 -0.086 ns（未路由），布局后 WNS +0.511 ns，最终布线后 **`status=PASS`**：WNS = +0.399 ns、TNS = 0、setup 失败 0/2850；WHS = +0.056 ns、hold 失败 0/2850；WPWS = +4.5 ns、0/1334；布线完成 2133/2133、routing_errors = 0；DRC warning 1 个（CFGBVS-1，blocking 0）；check_timing 非零项 0、未约束路径 0。最差路径变为 `u_dut/b1_abs0_reg[6]/C -> u_dut/b2_eu0_reg[8]/D`，数据 9.622 ns（逻辑 3.329 + 走线 6.293，65.4% 为走线），11 级，slack +0.399 ns。修复后 `frame_buf` 映射为 1 个 RAMB36E1（8192 bit）。按任务书“最多一轮针对性时序修复”，未做第二轮；工具已满足约束，未再改动源码。
4. **与非阻断告警说明**：两个目标均出现标准 OOC 告警 `[Route 35-198] Port ... HD.PARTPIN_LOCS ... timing ... not accurate`，与 4B 同一 OOC 流程日志中的告警相同；`route_complete=true`、`check_timing` 无非零项，未借此隐藏任何时序问题。DRC 仅有板级配置属性 `CFGBVS-1` 警告，未发现设计规则阻塞项。
