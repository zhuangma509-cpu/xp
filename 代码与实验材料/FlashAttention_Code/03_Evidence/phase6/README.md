# FlashAttention 阶段 6｜最终工程收尾与交付说明

本包（`FlashAttention_Phase6_Review.zip`）为 FlashAttention 课程硬件大作业的最终工程收尾与可复验交付件。所有历史冻结归档（Phase 3.5/3.6/3.6.1/4A/4B/4C/5）保持逐字节未改动，未重跑 Vivado 综合/布局布线，未将 4A/4B/4C 独立研究合入主系统。

## 1. 冻结主系统身份
- **正式版本**：`V4-RH`（`manifests/V4-RH.json`，`build_id = p36-joint-590ef4d17082`），单共享 `8×8` 脉动阵列，定点 `UQ8.8`，`N=16, d=32`，单头，无 mask，无 `1/sqrt(32)`，Q 优先，默认 `P=C=1` 与 `EXP_MODE=0`（LUT），保留同源 `EXP_MODE=1`（BASE2）可选。
- **已测物理参考（冻结未重跑）**：Phase 3.6.1 10 ns OOC 通过 — LUT（A）WNS `+0.063 ns`（14853 LUT / 24237 FF / 4 BRAM36 / 80 DSP）、BASE2（F）WNS `+0.008 ns`（15793 LUT / 24373 FF / 4 BRAM36 / 80 DSP）；Phase 3.6 11 ns 通过档作保守回退。OOC 非板级实测，不推导板级 Fmax 或功耗。

## 2. 本轮交付内容与实测摘要
1. **`Phase5_closeout/`（H1 PASS）**：在 Phase 5 独立副本中完成并传播全部 3 项精确修正（2.1 模型 `P33/P34/P34b/P36` 真实来源与开关一致性复核口径、`model_scheduler.py` 单块 MAC 注释与后端/FIFO 抽象边界；2.2 K 优先核心数值 `1176 B` vs 复制估算 `1400 B/1796 B` 及 loader `3×512 B` 覆盖条件；2.3 Figure 3 横轴改为 `words per beat, UQ8.8` 并标注 64/128/256-bit 与实测/模型区分）。原 `evidence/` 与 `4c_closeout/` 0 文件改动，改动前后哈希见 `Phase5_closeout/closeout_diff_hashes.csv`，修正版通过 G0–G6 与 6/6 负例复验。
2. **`submission_candidate/`（H2–H4 PASS）**：基于冻结 `V4-RH` 清单构建最小正式工程闭包（`filelist_synth.f` 16 个正式可综合 RTL、`filelist_sim.f` 18 个仿真源严格分离；独立 Python Golden `model/phase3/reference.py`；未修改官方 TB/SRAM 与样本）。从独立压缩包干净解压后完成双模式 × 双仿真器 4 组实测：
   - Icarus(WSL) LUT：`PASS`，512/512 逐字匹配，**1059 compute cycles**（digest `559169f8...`）
   - Icarus(WSL) BASE2：`PASS`，512/512 逐字匹配，**1059 compute cycles**（digest `db5c60d0...`）
   - Vivado 2018.1 XSim LUT：`PASS`，512/512 逐字匹配，**1059 compute cycles**（digest `559169f8...`）
   - Vivado 2018.1 XSim BASE2：`PASS`，512/512 逐字匹配，**1059 compute cycles**（digest `db5c60d0...`）
   - 隔离负例（LUT & BASE2 分别篡改 `index=257` 1 bit）：均返回 `rc=1`、`mismatches=1`、首错 `index=257`，原输入/参考未改动。
3. **`report_evidence/`（H5 PASS）**：汇集 18 条程序校验台账（`claim_ledger.csv`，严格区分 `实际仿真/物理/解析/模型`）、`report_index.md`、5 张自动生成图表（PNG+SVG）、19 份可编辑 CSV 及 `advanced_and_ai_index.md`（第 27 页进阶待查证清单与真实阶段分工/AI trace 索引）。
4. **`runs/` 与 `reports/`（H0/H6 PASS）**：保留脱敏后 4 组真实仿真日志/输出、负例报告、7 个冻结包与 16 个 RTL 的 SHA-256 清单（`reports/source_hashes.csv`）、门禁状态（`reports/gate_status.csv`）及边界声明（`reports/failures_and_limits.md`）。

## 3. 一键复验入口
```bash
python -B verify_phase6.py
```
门禁 `H0–H6` 全部在全新短路径解压复验通过；未撰写课程论文成稿，最终报告与合规 AI 对话 trace 提交由项目方另行安排。
