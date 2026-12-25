# 微模块 OOC 综合、布线设置与结果说明

对应脚本 `scripts/phase4a/synth4a.py`、约束模板 `constraints/phase4a_ooc.template.xdc`，汇总表 `reports/synth4a.csv`（8 行），逐配置原始报告在 `runs/phase4a/synth/<id>/`（含实际运行的 `run.tcl`、`design.xdc`、`vivado.log`、synth/route 报告）。

## 1. 统一设置

- Vivado 2018.1，器件 `xc7a35tcpg236-1`，Out-of-Context 综合，目标时钟 **100 MHz（10.000 ns）**。
- 统一 `clk` 10 ns，`HD.CLK_SRC = BUFGCTRL_X0Y16`；所有非时钟输入（含 `rst_n`）与全部输出使用 2.000 ns max/min 边界延迟；**无** `false_path`、`multicycle_path`、`clock_group` 或其他时序例外，无删除端点、无改端口/器件/时钟源、无 `DONT_TOUCH`。
- 不强制 LUT/DSP 映射；乘法器为真实可变输入端口运算，无常数折叠乘、无除/concat 除法或取模。
- 4 个点积版本做独立 OOC 综合 + 同策略 place/route（`dot_ref/dot_qkv4/dot_qkv2/dot_qkv0`）；4 个量化器配置只做综合（**synthesis-only，无布线**，表中 `route_status=NOT_RUN_SYNTHESIS_ONLY`）：`quant_uq8_4_rne`、`quant_uq8_4_floor`、`quant_uq2_6_rne`、`quant_uq1_15_to_uq1_7_rne`。
- 时钟周期到首结果：`first_latency_periods=32`、`first_latency_edges=33`（32 输入拍 + 1 输出寄存沿），II=1。

## 2. 实测汇总（`reports/synth4a.csv`）

| 配置 | 阶段 | LUT | FF | DSP | BRAM | ACC位宽 | 乘法输入位 | II | 首延迟沿 | WNS(ns) | TNS | setup失败/总 | WHS(ns) | hold失败/总 | pulse失败/总 | 布线 | 状态 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---:|---|---|---|
| dot_ref | synth+place/route | 8 | 45 | 1 | 0 | 37 | 16 | 1 | 33 | 4.932 | 0.0 | 0/240 | 0.231 | 0/240 | 0/45 | fully_routed 50/50 | PASS |
| dot_qkv4 | synth+place/route | 8 | 37 | 1 | 0 | 29 | 12 | 1 | 33 | 4.932 | 0.0 | 0/192 | 0.146 | 0/192 | 0/37 | fully_routed 43/43 | PASS |
| dot_qkv2 | synth+place/route | 8 | 33 | 1 | 0 | 25 | 10 | 1 | 33 | 4.932 | 0.0 | 0/168 | 0.231 | 0/168 | 0/33 | fully_routed 38/38 | PASS |
| dot_qkv0 | synth+place/route | 111 | 66 | 0 | 0 | 21 | 8 | 1 | 33 | 3.288 | 0.0 | 0/214 | 0.217 | 0/214 | 0/66 | fully_routed 138/138 | PASS |
| quant_uq8_4_rne | synthesis only | 9 | 14 | 0 | 0 | n/a | 16 | 1(reg) | 1 | 5.679 | 0.0 | 0/66 | 1.863 | 0/66 | 0/14 | NOT_RUN_SYNTHESIS_ONLY | PASS |
| quant_uq8_4_floor | synthesis only | 2 | 13 | 0 | 0 | n/a | 16 | 1(reg) | 1 | 5.679 | 0.0 | 0/62 | 1.840 | 0/62 | 0/13 | NOT_RUN_SYNTHESIS_ONLY | PASS |
| quant_uq2_6_rne | synthesis only | 12 | 10 | 0 | 0 | n/a | 16 | 1(reg) | 1 | 4.735 | 0.0 | 0/46 | 1.863 | 0/46 | 0/10 | NOT_RUN_SYNTHESIS_ONLY | PASS |
| quant_uq1_15_to_uq1_7_rne | synthesis only | 11 | 10 | 0 | 0 | n/a | 16 | 1(reg) | 1 | 5.679 | 0.0 | 0/46 | 1.858 | 0/46 | 0/10 | NOT_RUN_SYNTHESIS_ONLY | PASS |

所有 8 行：`routing_errors=0`、`constraint_exceptions` 仅记录无例外、`div_mod_cells=0`、`rtl_div_tokens=0`、`rtl_mod_tokens=0`、`status=PASS`。WNS/TNS 为对应阶段最差 setup 与总负裕量（TNS=0），WHS/THS 为 hold 结果，WPWS 为 pulse width 结果。

## 3. 关键路径与映射说明

- `dot_ref`：关键路径 `u_dot/sum_r_reg[22]/C -> s_raw[22]` slack **+4.932 ns**；另报告 reg-to-reg `u_dot/next_sum/CLK -> u_dot/sum_r_reg[21]/D` +6.649 ns。
- `dot_qkv4`：关键路径 `u_dot/sum_r_reg[2]/C -> s_raw[10]` +4.932 ns；reg-to-reg +6.648 ns。
- `dot_qkv2`：关键路径 `u_dot/sum_r_reg[2]/C -> s_raw[14]` +4.932 ns；reg-to-reg +6.627 ns。
- `dot_qkv0`：关键路径 `b[3] -> u_dot/prod_r_reg[15]/D` slack **+3.288 ns**（9 级），reg-to-reg `acc_r -> acc_r` +7.061 ns（2 级）；8 位乘法输入端口扇出 116、DSP 单元 0、映射为 LUT 级（111 LUT/66 FF）。这一非单调资源变化（位宽变窄但 DSP 从 1 降到 0、LUT 从 8 增到 111）是器件 DSP 切片对窄乘法的真实映射结果，**没有强制约束为 LUT 或 DSP**，也不把 8/111 LUT 直接推断到 ×64 阵列或整机面积。
- 量化器：关键路径分别为 `u_q/narrow_reg[6]/C -> backfill[10]` +5.679 ns（UQ8.4 RNE）、同路径 +5.679 ns（UQ8.4 floor）、`x[3] -> u_q/sat_reg/D` +4.735 ns（UQ2.6 RNE）、`u_q/narrow_reg[2]/C -> backfill[10]` +5.679 ns（UQ1.15→UQ1.7 RNE）；均仅综合，未布线。
- 时序度量仅为独立单输出微模块在给定 OOC 设置下的结果，不是整机 100 MHz 结论，不与原 V4-RH 10 ns 整机 WNS 排名或相乘；无上板、bitstream、功耗、实测 Fmax 声明。

## 4. 与整机/Phase 3.6.1 的关系

- 本阶段**没有**运行新的整机物理实现。`reports/exp4a.csv` 中导入的 Phase 3.6.1 整机结果（`source_phase=phase3.6.1`，原报告打包在 `runs/phase4a/phase361_reference/`）仅用于与 Exp 算子/微模块结果一同展示：A（V4-RH LUT 10 ns）LUT 14853、FF 24237、DSP 80、BRAM 4、WNS +0.063 ns、0/67957 setup 失败、1059 周期；F（V4-RH BASE2 10 ns）LUT 15793、FF 24373、DSP 80、BRAM 4、WNS +0.008 ns、0/68333 setup 失败、1059 周期。原报告与本阶段微模块资源不可直接相加或相减当作联合优化收益。
- `runs/phase4a/synth/synth_summary.json` 的 `elapsed_s=375.7` 是本次 8 配置 Vivado 批次的真实总墙钟时间；曾因仅重置报告模式短暂误写为 0.3，已修正并保留说明（见 `reports/failures.md`）；结果本身未受影响。
