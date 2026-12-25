# 进阶讨论交接与 AI 使用记录索引（report_evidence/advanced_and_ai_index.md）

本文件仅做事实索引与交接，不代写课程最终报告，不编造论文引用或学术结论，不编造模拟提问或隐去真实分工。

## 1. 课件第 27 页进阶讨论：已有证据与待项目方查证项

### 本工程已具备的可引用数据
- **定点 vs FP8（E4M3FN）对比**：主系统冻结 `UQ8.8` 定点 8×8 整机（`metrics361.csv`, `exp_comparison.csv`）对比 Phase 4B 独立 FP8 `tile4`/`tile8`（`phase4b_synth.csv`，DSP=0 浮点模块）及 Phase 4C 200+96 软件与局部 K 预处理（`phase4c_summary_groups.csv`, `preprocess_boundary.csv`, `4c_row_diagnostics.csv`）。
- **FlashAttention 工程化演进事实**：`V0→V1→V2→V3→V4-RH` 周期/资源/时序消融（`schedule_ablation.csv`）、分块在线 Softmax 算子与历史状态账本（`softmax_ops.csv`, `traversal_traffic.csv`）。

### 待项目方查阅原论文/文献自行组织的部分（DS 不杜撰）
1. **FP16 / MXFP8 对比**：本工程无 FP16 或 MXFP8 的综合、仿真或软件实测，不可由 4B/4C 的 E4M3FN 结果直接外推；需项目方结合原规范与文献补充。
2. **FlashAttention-1 / 2 / 3 / 4 算法演进细节**：需项目方对照原论文（如并行维度、warp 划分、异步流水、FP8 块缩放等）与本课程 8×8 硬件实现的对应/差异进行综述。
3. **课件中关于矩阵乘法理论下界（如 `O(N^{9/4})` 表述）**：保持为**待核查项**，不将其当作已证硬件结论，也不以渐近复杂度替代本工程实测的 `1059` cycles、`384` beats、`6144 B` 与资源数据；请项目方核查原始文献及适用假设后自行定稿。

## 2. 真实阶段开发与 AI 协作记录索引

本项目采用“**项目方（课程团队与设计审阅）负责任务书、架构决策、审阅验收与课程报告；执行方 Agent（DS）负责按任务书执行工程脚本、RTL 集成、仿真验证与证据归档**”的明确分工：

| 阶段 | 任务书与范围 | 执行归档（工作区冻结原件） | 主要产出与审阅状态 |
|---|---|---|---|
| Phase 1 | `FlashAttention_DS_第一阶段工程准备与开源验证任务书.md` | `FlashAttention_Phase1_Review.zip` | 环境、官方 SRAM/TB 故障注入、6 个开源项目复现（通过） |
| Phase 2 | `FlashAttention_DS_补测与第二阶段任务书.md` | `FlashAttention_Phase2_Review.zip` | XSim 补测、核心子模块与软件桥接串联（通过） |
| Phase 3 | `FlashAttention_DS_第三阶段任务书.md` | `FlashAttention_Phase3_Review.zip` | 整机集成（1229 拍）、82/82 矩阵、综合与 IOB 边界诊断（通过） |
| Phase 3.5 | `FlashAttention_DS_Phase35_任务书.md` | `FlashAttention_Phase35_Review.zip` | V0→V3 四版消融（1229→1059 拍）、分布式 RAM 与 OOC 布线（通过） |
| Phase 3.6 | `FlashAttention_DS_Phase36_任务书.md` | `FlashAttention_Phase36_Review.zip` | V4-R/H/RH 时序优化、106/106 矩阵、11 ns 通过（通过，待 10 ns 物理优化） |
| Phase 3.6.1 | `FlashAttention_DS_Phase361_任务书.md` | `FlashAttention_Phase361_Review.zip` | `phys_opt_design` 后 V4-RH LUT (+0.063 ns) 与 BASE2 (+0.008 ns) 10 ns OOC 收敛（冻结主基线） |
| Phase 4A | `FlashAttention_DS_Phase4A_任务书.md` | `FlashAttention_Phase4A_Review.zip` | 13984 行定点量化矩阵、Exp 精度对照、窄位宽点积与 102 组联仿（通过） |
| Phase 4B | `FlashAttention_DS_Phase4B_任务书.md` | `FlashAttention_Phase4B_Review.zip` | 独立 FP8 (E4M3FN) 数值分析、3 种 dot、`tile4`/`tile8` 10 ns OOC（通过） |
| Phase 4C | `FlashAttention_DS_Phase4C.md` | `FlashAttention_Phase4C_Review.zip` | K 列中点 200+96 软件对照、独立 `k_mid_pre`/`k_direct4` 10 ns OOC（技术通过，Phase 5 完成两项归因与复验收尾） |
| Phase 5 | `FlashAttention_DS_Phase5_任务书.md` | `FlashAttention_Phase5_Review.zip` | 4C 收尾、16 组逐拍账本、5A/5B/5C 量化分析与 G0–G6 验收（通过，Phase 6 完成 3 项精确修正） |
| Phase 6 | `FlashAttention_DS_Phase6_工程收尾任务书.md` | `FlashAttention_Phase6_Review.zip`（本轮） | Phase 5 三项精确修正、`submission_candidate/` 最小正式闭包与双仿真器实测、`report_evidence/` 汇总 |

### 原始 AI 对话 Trace 提交说明
- Phase 1–5 的原始执行会话记录由项目方在工具界面原生导出（例如桌面导出记录 `阅读作业指导与任务书_2026-12-23_16-22.md`），Phase 6 由接手执行 Agent 完成并在当前会话中保留完整工具调用轨迹。
- **合规边界**：为避免泄露个人绝对路径或无关私人聊天记录，本工程回传包不内嵌原生对话全文；正式课程提交所需的 AI 使用说明与脱敏后的原始对话 trace 由项目方按课件第 2–4 页要求另行审定并随最终 Canvas 包提交。
