# 课程报告证据索引（report_evidence/report_index.md）

本目录汇集各阶段（Phase 3.5 / 3.6 / 3.6.1 / 4A / 4B / 4C / 修正版 Phase 5 / Phase 6）可直接用于课程报告撰写与核验的精简数据、图表与台账。**本目录不代写课程成稿，所有数值严格区分“实际仿真 / 物理 / 解析 / 模型”。**

## 1. 核心台账

| 文件 | 用途 | 复现/校验入口 |
|---|---|---|
| `report_evidence/claim_ledger.csv` | 18 条核心结论与关键数值台账（含分类、源路径/行号、局限与图表 ID） | 由 `Phase5_closeout/run_phase5.py` + `submission_candidate/scripts/` 追溯 |
| `report_evidence/advanced_and_ai_index.md` | 第 27 页进阶讨论交接清单 + 真实阶段开发与 AI 对话记录索引 | 仅索引，进阶学术回答与正式 AI trace 由项目方整理 |

## 2. 可重绘图表（`report_evidence/figures/`，PNG + SVG，均由修正版 Phase 5 CSV 自动生成）

| 图号 | 文件名 | 核心内容 | 数据来源表 | 重绘入口 |
|---|---|---|---|---|
| FIG1 | `figures/fig1_exp_resources_accuracy.{png,svg}` | LUT vs BASE2 10 ns OOC 物理资源（3.6.1 A/F）与同输入/同参考误差（4A） | `tables/exp_comparison.csv` | `Phase5_closeout/scripts/phase5/make_figures.py` |
| FIG2 | `figures/fig2_software_fp8_distributions_counterexamples.{png,svg}` | 4C 200 例与 96 压力集 MAE 分布 + `case172 row7`（权重失真）vs `case170 row9`（赢家翻转） | `tables/4c_row_diagnostics.csv`, `Phase5_closeout/evidence/phase4c/cases_all.csv` | `Phase5_closeout/scripts/phase5/make_figures.py` |
| FIG3 | `figures/fig3_array_scale_bandwidth.{png,svg}` | 阵列规模 `s∈{4,8,16}` × 接口带宽 `M∈{4,8,16}`（`words per beat, UQ8.8`，标注 64/128/256-bit 与实测/模型区分，标识 `s=16` DSP 不可实现） | `tables/schedule_model.csv`, `tables/array_scaling.csv` | `Phase5_closeout/scripts/phase5/make_figures.py` |
| FIG4 | `figures/fig4_v4rh_ablation_timeline.{png,svg}` | V4-RH 2×2 P/C 真实开关消融柱图 + `E0 P=C=1 normal` 1059 拍逐通道时间线与真实重叠窗 | `tables/schedule_ablation.csv`, `Phase5_closeout/results/cycle_flags.csv`, `tables/overlap_windows.csv` | `Phase5_closeout/scripts/phase5/make_figures.py` |
| FIG5 | `figures/fig5_softmax_reuse_table.{png,svg}` | Softmax 复用 A0（实测）vs A1（P·1 解析）vs A2（文本映射）工作量/周期/扩展约束对比表 | `tables/softmax_reuse_model.csv` | `Phase5_closeout/scripts/phase5/make_figures.py` |

## 3. 可编辑数据表（`report_evidence/tables/`）

| 文件 | 覆盖主题 | 性质 |
|---|---|---|
| `tables/cycle_accounting.csv` | V4-RH 16 组 `E×P×C×profile` 逐拍账本、总线拍数、四格互斥重叠分区与端到端利用率 | 实际仿真 |
| `tables/schedule_ablation.csv` | V0→V4-RH 历史周期、2×2 P/C 主效应/交互、10/11/15/20 ns OOC 物理档位与参考时长 | 实际仿真 + 物理 |
| `tables/overlap_windows.csv` | 6 个真实重叠窗（预取/跨组/输出 FIFO）与 2 个 stress 注入窗（含原 CSV 行号） | 实际仿真 |
| `tables/metrics361.csv` | Phase 3.6.1 A（LUT PASS）、F（BASE2 PASS）、E（V3 FAIL）及 REPLAY_A 原始过程重开指标 | 物理 |
| `tables/exp_comparison.csv` | LUT vs BASE2 同输入/同未量化参考精度（含逐例 P95 MAE、扫描区间、加权 P/A） | 实际仿真 + 物理 |
| `tables/summary4a.csv`, `tables/synth4a.csv` | Phase 4A 13984 行定点量化汇总（含 `MIX444` holdout）与窄位宽点积微模块综合/布线 | 实际仿真 + 物理 |
| `tables/phase4b_synth.csv` | Phase 4B 独立 FP8 (E4M3FN) `tile4`/`tile8` 与三种 dot 的 10 ns OOC 物理结果（DSP=0） | 物理（独立浮点） |
| `tables/phase4c_summary_groups.csv`, `tables/phase4c_physical.csv`, `tables/4c_row_diagnostics.csv`, `tables/preprocess_boundary.csv` | Phase 4C 200+96 压力集分组统计、`row7`/`row9` 逐列诊断、局部 K 预处理 `k_direct4` vs `k_mid_pre` 物理与周期边界 | 实际仿真 + 物理（局部模块） |
| `tables/softmax_ops.csv`, `tables/softmax_reuse_model.csv` | 5A Softmax 14 类算子工作量与 A0/A1/A2 复用模型 | 实际仿真 + 解析 |
| `tables/array_scaling.csv` | 5B `s=4/8/16` 理想下界、波前代理、条件 DSP（`32/80/272 vs 90`）与 4B 独立参考 | 解析 + 物理锚点 |
| `tables/schedule_model.csv`, `tables/model_validation.csv` | 5C 18 行调度模型（12 可行 + 6 `s=16` 留空）、normal 开关一致性复核与 stress 边界偏差 | 模型 |
| `tables/traversal_traffic.csv` | 5C Q 优先（实测 384 拍/6144 B）vs K 优先（条件 320 拍/5120 B）、loader `3×512 B` 覆盖条件与额外 1 组 Q 状态成本（核心数值 `1176 B` vs 复制估算 `1400 B / 1796 B`） | 实际仿真 + 解析 |
| `tables/figure_data.csv` | FIG1–FIG5 全部绘图数值点（可由 `Phase5_closeout/run_phase5.py` 自动重算比对） | 派生校验 |

## 4. 关键边界提醒（撰写报告时不可混用）

- **整机实测 vs 模型/局部模块**：理论调度估算（如 `s=4` `2187` 拍、`s=8 M=16` `1027` 拍、strict serial `1322` 拍）、4C 局部 K 预处理周期（`260` / `128` 拍）、4B 独立 FP8 `tile4`/`tile8` 均**不得**表述为整机实测结果。
- **OOC 物理边界**：3.6.1 A/F 10 ns OOC PASS（以及 3.6 11 ns 回退档）不代表器件封装 IOB 满足上板条件，也不代表板级实测 Fmax、比特流或动态功耗结论。
- **验证口径**：调度模型在 normal 各 P/C 组合的精确命中属于**开关配置一致性复核**，非七组独立留出验证；K 优先 `1176 B` 仅为核心数值字段（`u_mem+d1_arr+m0`），不含有效位/标签/控制/多路与潜在端口开销，`1400 B`/`1796 B` 为特定复制估算而非严格下界。
