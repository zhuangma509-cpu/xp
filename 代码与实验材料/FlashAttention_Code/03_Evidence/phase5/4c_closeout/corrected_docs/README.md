> **Phase 5 归因修正说明**：本文件为原 4C `README.md` 的修正副本，仅修正 `fresh_wide_04` 第 7 行说明并同步派生表述；其余结论与数据未改，原 4C ZIP 未改动。

# FlashAttention 阶段 4C 回传包：K 列中点平移的精度收益与预处理成本

## 一页结论

本轮只做 4C 收尾实验：在 4B 的 UQ8.8 输入、无缩放 QK、Float64 稳定 Softmax、原始 O64 参考、RNE/E4M3FN 语义下，比较 **E4-mid（K 减整列极值中点）**、E4-direct、E4-first、U8 与两种软件 Switch，并实现/实测四通道中点预处理硬件及其直接编码对照。结论按实测如实给出，不要求中点必胜：

1. **精度收益存在但不均匀，且不是无代价的严格等价改进。** 全 200 例（旧 152 + fresh 48）平均 MAE：E4-direct 0.957、**E4-mid 0.704**（下降约 26.5%，配对胜/平/负 140/40/20），E4-first 0.926；fresh 48 上 mid 0.892 对 direct 1.268。把 V 固定为原始精度分离 QK 后（Vref），mid 0.302 对 direct 0.563（配对 147/36/17，均值差 -0.262），说明多数改善来自 QK 量化。但 mid 的最坏绝对误差 252.344 略大于 direct 的 249.836，并在 `fresh_wide_02` 第 9 行把原本正确的赢家翻错（mid 行 MAE 81.997，direct 2.365）；`fresh_wide_04` 第 7 行则是“赢家排序保留但权重失真”的反例：原始前二 Score 仅差 2.0976（概率约 89.067%/10.933%），QK 量化把间距拉大到 2878（direct）/554（mid），概率几乎全压到 Key 8，完整量化行 MAE 8.9565；主因是 QK 端 Softmax 权重偏移而非 V 量化（V 固定原始后仍为 8.3367，第 28 列总误差 +25.7760 可逐元素分解为 QK +18.9400 与 V 量化增量 +6.8359；细节见 Phase 5 `results/4c_row_diagnostics.csv` 与修正后的软件报告）。**mid 降低平均误差、减少赢家变化行（均值 0.610 对 3.090、原唯一最大被移出的总行数 102 对 487），但不能保证逐例更好，尾部反例必须保留。**
2. **列中点不改变硬件载荷，增加的是预处理成本。** 中点与直接 FP8 的 K 输出同为 **4096 bit/帧（512 字节）**；`k_mid_pre` 必须缓存 8192 bit 原始 K、维护 32 列 min/max、两遍读写并等待帧边界排空。实测（Vivado 2018.1，xc7a35tcpg236-1，10 ns OOC，2 ns 边界延迟）：`k_mid_pre` PASS，2264 LUT、1332 FF、1 BRAM36、0 DSP，WNS +0.399 ns；直接流式对照 `k_direct4`（4×正式 `enc8`，无缓存）PASS，207 LUT、114 FF、0 BRAM，WNS +4.317 ns。连续帧周期 260 拍对 128 拍，首输入到首输出 132 拍对 1 拍。中点方案没有降低 K 载荷，也没有据此声称任何整机速度/功耗收益。
3. **格式切换（Switch）与平移的贡献要分开看。** 按 Q 原码中 ≥4096 的数量 ≥256 触发：全 200 例触发 33/200（16.5%，全部为 fresh_wide），压力集 41/96（42.7%，随幅度升高触发）；触发本身基本是在识别分布，不能当作精度修复。Switch-mid 全 200 均值 0.119、Switch-direct 0.150，Switch-mid 相对 Switch-direct 仅均值差 -0.030（131/53/16），而 Switch 相对各自 FP8 路径的改善大部分来自整例切到 U8（U8 全 200 均值 0.412）。阈值未调，也未把 U8 当作 FP8 输入。硬件若同时支持 U8 需双数据通路和每帧 1 bit 模式标记，本包**未综合**该 Switch 路径。
4. **压力集提示边界。** 合成 96 例上 E4-mid 整体均值 2.893 对 direct 3.179，但 near-tie 类 6.675 对 6.558 略差，幅度 32 档 1.667 对 1.148 明显更差，且 E4-first 在压力集整体更好（2.453）。压力集为合成分布，不能外推真实模型。
5. **硬件验证范围。** Icarus 对全部 200 帧逐字比对 102400 个中点编码全一致；经 TB 重排缓冲接正式 `tile4` 读回 51200 个 Score 与 4B `model.npy[1]` 全一致；控制边界、气泡、复位打断、连续帧与 XSim 6 用例 PASS；Vivado 两个目标均完成布局布线（唯一一轮时序修复针对首次 `k_mid_pre` 的 -5.457 ns 失败，失败现场已归档）。**重排缓冲未综合，板级/整机/真实吞吐功耗尚未验证**；到此停止，选型与课程分析归项目方。

## 关键实测一览

软件（每例 16×32 输出相对原始参考，完整表见 `reports/software_report.md`）：

| 配置 | 旧152 均值 MAE | fresh48 均值 MAE | 全200 均值 MAE | 全200 P95 | 全200 最大 MAE | 全200 最大绝对误差 |
|---|---|---|---|---|---|---|
| E4-direct | 0.858996 | 1.268093 | 0.957179 | 7.571218 | 14.135229 | 249.836 |
| E4-mid | 0.644471 | 0.892117 | **0.703906** | 3.042461 | 13.539963 | 252.344 |
| E4-first | 0.878513 | 1.078140 | 0.926424 | 7.630035 | 21.274277 | 253.176 |
| U8（非 FP8 输入） | 0.306287 | 0.748140 | 0.412331 | 0.996094 | 5.674084 | 243.572 |
| Switch-direct | 0.092430 | 0.330452 | 0.149556 | 0.505341 | 4.490583 | 213.244 |
| Switch-mid | 0.076694 | 0.254052 | 0.119260 | 0.326956 | 4.490583 | 213.244 |

压力集整体均值 MAE：direct 3.179、mid 2.893、first 2.453、U8 2.267、Switch-direct 2.165、Switch-mid 2.180；分幅度/分类及配对胜平负详见软件报告与 `results/cases_stress.csv`。Vref 200 例均值：direct 0.563、mid 0.302。`fresh_wide_02` 第 9 行（真正赢家翻转）与 `fresh_wide_04` 第 7 行（排序保留但权重失真）的原始前二、完整 Score/概率、逐列输出与差值见 Phase 5 `results/4c_row_diagnostics.csv` 及 `4c_closeout/`。

硬件/物理（详见 `reports/rtl_report.md`、`reports/physical4c.json/csv`）：

| 项目 | 中点 `k_mid_pre` | 直接 `k_direct4` |
|---|---|---|
| 功能 | Icarus 200 帧 + 联测 + 控制 + XSim 全 PASS | Icarus 200 帧 PASS（102400 编码一致） |
| LUT / FF / BRAM / DSP | 2264 / 1332 / 1 / 0 | 207 / 114 / 0 / 0 |
| WNS / TNS / setup 失败 | +0.399 ns / 0 / 0 | +4.317 ns / 0 / 0 |
| WHS | +0.056 ns | +0.144 ns |
| 首输入→首输出 / 末输入→首输出 | 132 / 5 拍 | 1 / —（直通） |
| 连续帧周期 / 输出 K 载荷 | 260 拍 / 4096 bit | 128 拍 / 4096 bit |
| 额外成本 | 8192 bit 缓存（1 RAMB36E1）、1024 bit min/max 寄存器、两遍处理 | 无缓存、单遍、4×enc8 |

## 包内入口与文件

- **复现入口**：`run.ps1`（PowerShell：`software/stress/icarus/xsim/vivado/reverify/check`）；等价命令也可直接调用 `scripts/phase4c/*.py`。未安装的依赖不随包分发，版本见 `reports/tool_versions.json`。
  - 软件汇总：`python scripts/phase4c/matrix4c.py`
  - 压力生成（固定 `default_rng(42317)`）：`python scripts/phase4c/gen_stress.py`
  - Icarus：`python scripts/phase4c/run_icarus.py --only all`（需要 WSL Ubuntu 中 `iverilog`）
  - XSim：`python scripts/phase4c/xsim_runner4c.py`（需要 Vivado Simulator 2018.1）
  - Vivado：`python scripts/phase4c/vivado4c.py --target all`（需要 Vivado 2018.1；环境变量 `FA4C_VIVADO_BIN`、`FA4C_VIVADO_WORK`、`FA4C_XSIM_WORK` 可覆盖本机路径）
  - 复验：`python scripts/phase4c/reverify_checks.py`（校验 manifest、重算软件汇总并比对冻结哈希、重跑 1 帧 mid→tile4 联测；在包根运行后生成 `runs/reverify/reverify_result.json`）
  - 仅校验：`python scripts/phase4c/verify_manifest.py`；重建清单：`python scripts/phase4c/make_manifest.py`
- **一页结论/报告**：本文件；`reports/software_report.md`（软件全表与解释）；`reports/rtl_report.md`（RTL/仿真/物理/成本）；`reports/failures.md`（失败、回退、时序修复记录）；`reports/tool_versions.json`；`reports/freeze.json`（软件/压测冻结记录）；`reports/stress_generation.json`；`reports/freeze_rtl.json`（RTL/TB/约束哈希与一轮修复记录）；`reports/reverify_expected.json`。
- **代码**：`model/model4c.py`；`scripts/phase4c/*.py`；新增 RTL `rtl/k_mid_pre.v`、`rtl/k_direct4.v`、`rtl/synth4c_tops.v`；复用的 4B 正式 RTL `rtl/fp8.v`、`rtl/tile.v`；测试台 `tb/tb_k_mid_stream.v`、`tb/tb_k_mid_ctrl.v`、`tb/tb_k_mid_to_tile4.v`、`tb/tb_k_direct_stream.v`；约束 `constraints/phase4c_ooc.xdc`。
- **必要输入及来源**：
  - `inputs/raw/{qkv.npy,fresh.npy,cases.csv,fresh.csv,digests.json}`：旧 152 + fresh 48 原始 QKV 与清单，取自 4B 交接包；哈希见 `reports/freeze.json`。
  - `inputs/baseline4b/results/{codes.npy,mid.npy,model.npy,matrix.csv}`：4B 正式结果拷贝，仅用于独立模型对拍与联测，原包未修改（原包 SHA-256 `02b08a16ff083a483aa25f0829fe11b185d3b834dfaea948f1d7e8abd859947c`）。**复用 4B 输入/结果仅为本实验必要来源，不代表这些文件是 4C 新生成。**
  - `inputs/stress.npy`、`inputs/stress_meta.csv`：按任务书固定种子生成的 96 例，哈希与生成顺序见 `reports/stress_generation.json`。
- **逐例 CSV 与摘要**：`results/cases_all.csv`、`cases_oldfresh.csv`、`cases_qk_vref.csv`、`cases_stress.csv`、`summary_groups.csv`、`summary_pairs.csv`、`summary4c.json`、`fresh_wide_explain.json`、`counterexamples.json`、`switch_analysis.json`、`model_crosscheck.json`。
- **实际 RTL 输出与仿真证据**：`runs/icarus/all200_stream/actual_mid_codes.npy`、`trace.txt`、日志/摘要；`runs/icarus/joint_all200/{actual_tile_scores.npy,mid_actual.txt,tile_rows.txt,sim.log,summary.json}`；`runs/icarus/ctrl/`、`runs/icarus/direct_all200/`；`runs/icarus/datasets/`（TB 重排与输入数据）。重排缓冲仅在 `tb/tb_k_mid_to_tile4.v` 中，未综合。
- **XSim 与波形**：`runs/xsim/{sample,edge_k_lsb,fresh_near_00,fresh_wide_02,ctrl,consecutive}/` 日志/trace；关键波形 `runs/xsim/sample/sim4c.wdb`；`runs/xsim/summary_xsim.json`。
- **两份物理报告与原始文件**：`reports/physical4c.json`、`reports/physical4c.csv`；`runs/vivado/k_mid_pre/` 与 `runs/vivado/k_direct4/` 下 Vivado 日志、summary、util/route/timing/DRC/check_timing/路径报告、`run.tcl`、`design.xdc`；第 0 轮失败归档 `runs/vivado/repair_round0/k_mid_pre_timing_fail/`。
- **失败记录**：`reports/failures.md`（测试台早期失败、软件最坏反例、第 0 轮时序 TIMING_FAIL 与唯一一轮修复、标准非阻断告警）。
- **工具版本**：Python 3.13.16、NumPy 2.5.4、Icarus Verilog 12.0 (stable, WSL Ubuntu)、Vivado/Simulator 2018.1；原始版本行保留在 `runs/tools/iverilog_version.log` 与各日志。个人路径仅可能出现在原始工具日志中，不含密钥/凭据/许可证/安装包。
- **SHA256 清单**：`manifest.sha256`，覆盖除自身外全部相对路径文件；复验命令为 `reverify_checks.py`，运行后生成 `runs/reverify/reverify_result.json`。

## 复现性与限制

- 软件输出确定性：`results/` 中逐例与汇总文件哈希在 `reports/reverify_expected.json` 冻结；重跑 `matrix4c.py` 输出哈希一致（`reverify_checks.py` 自动比对）。`summary4c.json` 的耗时字段会随运行变化，不参与冻结哈希。
- 仿真/物理原始日志为真实本地运行；Icarus 需要 WSL 与 `iverilog`，Vivado/XSim 2018.1 需本机安装和许可，故包内只提供脚本、日志、报告与输出，不捆绑工具或旧压缩包。
- 样本限制：旧 152 与 fresh 48 均曾参与探索；压力集是固定种子的合成边界，分类与幅度效应不能外推到真实模型或其它 Softmax/头维度；中点相对 direct 的赢面在全量与压力集方向大致一致但尾部/近并列例有回退。
- 尚需硬件验证的环节：TB 重排缓冲硬件化、预处理器与 tile4 的真实流水整合（本包仅分段联测）、与调度/存储系统的带宽和帧率、板级时序/功耗/整机性能；未生成比特流，未做板上测试。

到此停止于阶段 4C。
