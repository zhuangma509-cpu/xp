# Phase 5 关键问题与高级讨论证据索引（仅索引，不做新工程实验）

本文件只列本包已经收集到的证据和仍需项目方/原始论文回答的问题。不新增 RTL、Vivado 综合布局布线、板级、功耗或 Fmax 实验；不编造引用，不改写正式结论。

## 1. 定点 vs FP16/FP8/MXFP8 的已有证据边界

- 主系统冻结基线是 UQ8.8 定点、单个共享 8x8 脉动阵列、默认 LUT Exp、可选 BASE2 Exp；证据见 `evidence/phase36/V4-RH.json`、`evidence/phase361/metrics361.csv`、`evidence/phase4a/exp4a.csv`。
- 已有 FP8 类证据来自独立阶段 4B 的 E4M3FN 原型（4x4 / 8x8 tile，浮点无 DSP），不是定点 s=4/s=8 同条件测量：`evidence/phase4b/synth.csv`、`evidence/phase4b/summary4b.json`，在 `results/array_scaling.csv` 中仅作 `measured_original_phase4b_report_reference` 引用（tile4 LUT2085 FF2898 DSP0 WNS+3.864ns；tile8_full LUT7998 FF11232 DSP0 WNS+1.683ns，均为 10ns OOC）。
- 已有 4C 量化/软件证据是 E4M3FN 风格直接/中心化两遍 K 量化、Switch 策略和 U8 输出的软件分布比较，以及 K 预处理局部 OOC 物理结果：`evidence/phase4c/cases_all.csv`、`results/4c_row_diagnostics.csv`、`results/preprocess_boundary.csv`、`results/exp_comparison.csv`。4C 不是主系统芯片增益证明（见 `reports/limitations.md`）。
- 本包没有 FP16 或 MXFP8 的实际综合、仿真或软件样例测量文件；因此不提供二者与定点的伪造数值对比。若课程讨论需要它们，只能列为“待项目方补充/原始资料”，不能把 FP8 结果外推成 FP16/MXFP8。

## 2. 与 FlashAttention 版本相关的可解释工程变化（只列已观测事实）

- 3.5→3.6 的版本变化（V0→V1→V2→V3→V4-R→V4-H→V4-RH）及周期/资源/时序证据见 `results/schedule_ablation.csv`、`evidence/phase35/phase35_anchors.txt`、`evidence/phase36/physical36.csv`：样本基线 1229→1139→1059 cycles，V3 引入分布式 RAM，V4-R/V4-H 为时序优化，最终 V4-RH 在 10ns OOC 下 LUT Exp 的 WNS=+0.063 ns、BASE2 WNS=+0.008 ns（`evidence/phase361/metrics361.csv`）；V3 在 10ns 下 LUT 失败（WNS=-0.584 ns），不能把未通过时序的 V3 当作可用基线。
- 块在线 Softmax 的两个 key block、历史最大/分母合并、P cache 单块单读口、后端 D/U/HIST/EST/输出 FIFO 以及双反演单元的实际工作计数见 `results/softmax_ops.csv`、`model/events_params.csv`、`evidence/rtl_excerpts/SOURCE.txt`；这些是理解算法版本落地方式的证据，不代表本包发明或修改了算法。
- 4C 的 Switch 触发条件和两遍中心化预处理真实成本（局部帧 260 cycles、8192 bit 缓存、4096 bit 同一 K 载荷）见 `results/preprocess_boundary.csv`、`results/4c_row_diagnostics.csv`；不能把 260 与 1059 相加当成整芯片时间。

## 3. 向项目方/原始论文/答辩需确认的问题（不在此作答）

1. 所实现 FlashAttention 的具体论文版本（如 FA1/FA2/FA3 或自定义在线块版本）及块大小、无 mask、无 1/sqrt(d) 缩放、Q 优先、kb0 后 kb1 的原始定义是否与任务书一致？相关证据：`model/assumptions.md`、`model/dependency_graph.md`。
2. 原始论文/答辩中对 FP8（E4M3FN/缩放/中心化两遍）与固定点 UQ8.8 的公平比较条件是什么？是否要求同一输入形状、同一整数累加/舍入、同外部 128-bit 总线、同一黄金输出？本包只能给出已有独立证据（见第 1 节），不能代替原始论文设定。
3. 论文/答辩中“矩阵乘理论下界 O(N^9/4)”的严格含义、量纲和适用假设是什么？本包将该表述保持为“待核验问题”，不把它当作硬件延迟，也不以复杂度替代本包实测的 1059 cycles、384 beats、6144 B、吞吐/资源数字；请项目方给出原始推导/引用版面后再决定是否写入最终报告。
4. 4C 行归因修正后，原始课件/报告是否已把 `fresh_wide_04` 行 7 的“排序保留但权重失真”与 `fresh_wide_02` 行 9 的“真正换赢家”分开表述？依据见 `4c_closeout/corrected_docs/README.md`、`software_report.md` 与 `results/4c_row_diagnostics.csv`。
5. 4C Switch 在 stress 上 mid 略差于 direct（2.179581 vs 2.165353）、最大绝对误差变大，项目方是否仍只把它定位为分布/架构讨论而非主芯片收益？依据 `evidence/phase4c/summary4c.json` 与 `results/exp_comparison.csv`。
6. K 优先遍历在条件假设（K/V 每块只读一次、Q 按 K 块重读且可跨 K 块保留状态）下可把物理读 beat 从 320 降到 256（总 384→320，6144→5120 B，不宣称整机提速），但额外保留 1 组 Q 的核心数值字段 `U/D1/m0` 需 9408 bit = 1176 B（不含有效位/标签/控制/多路与潜在端口开销；1400 B `U+hist` 与 1796 B 全切片仅特定复制估算，非严格下界，见 `results/traversal_traffic.csv`）；论文/课程报告是否愿意明确写出 loader 缓存覆盖条件、跨块状态保留成本与数据依赖，而不是只比较流量？
7. s=16 同固定块映射需 256+16=272 DSP > 器件 90 DSP（`results/array_scaling.csv`），若论文讨论更大阵列，需说明是换架构/时分复用/仅理论代理，不能把 s=16 当作同条件可实现硬件。
8. s=4/s=8/s=16 的模型数字（`results/schedule_model.csv`、`model_validation.csv`）与 4C 局部预处理、Phase4B 浮点实验的适用范围需在最终报告中分栏，不能混为同一实测实验。
