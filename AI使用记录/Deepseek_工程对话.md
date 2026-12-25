
## 01　作业要求与第一阶段准备

**提问者**

请先阅读工作区里的作业指导、配套代码和第一阶段任务书，梳理课程要求与本阶段需要完成的工作。

**DS**

已读完所有资料，当前理解如下。

## 一、课程大作业要求（[大作业-FA模块.pdf] + [FlashAttention大作业指南.pdf]）

- **目标**：单头 Prefill FlashAttention，N=16 tokens、d=32，Q/K/V/O 均为 16 位无符号定点 Fix_8_8（UQ8.8，范围 0–255.99609375）；所有矩阵乘共用一块 8×8 脉动阵列，外加 Softmax 单元、内部 SRAM 和控制逻辑。
- **架构与接口**：官方给出空壳顶层 `flash_attention_top`（只有端口）、8 端口 SRAM 模型 `simple_sram_8port`（8 路共享存储，共用 `wr_mode`，0=异步读、1=上升沿写，同拍写地址须互异）、官方 Testbench `tb_flash_attention` 和 `build/{q,k,v}.mem`。外部 SRAM 2048×16：Q 0–511、K 512–1023、V 1024–1535、O 1536–2047。TB 负责装载 QKV、放 `start` 一拍，DUT 完成后 `done` 拉高一拍、`busy` 拉低，TB 接管 SRAM 逐字与 `build/expected.mem` 比对并写出 `rtl_output.mem`。
- **提交物**：Verilog RTL、Python Golden Model、实验报告、AI 对话 trace（Markdown/JSON 导出 + AI 使用说明）、分工说明；截止第 17 周周四 23:59。严禁抄袭。
- **评分**：基础部分（Golden 20 + Verilog 50 + 报告与 AI 说明 10）+ 两个附加硬件题（Exp 算子另类实现 10、量化位宽/FP8 计算单元 10）+ 三道附加分析思考题（Softmax 资源复用、阵列规模影响、计算访存调度，需定量分析）+ 进阶思考（V2/V3/V4、FP8/MXFP8、矩阵乘法下界等）。三人组最低要求：基础 + 全部两道附加硬件题 + 至少三道附加思考题。

## 二、我的第一阶段任务（[FlashAttention_DS_第一阶段工程准备与开源验证任务书.md]）

我是 **DeepSeek（DS）**，只做**第一阶段工程准备与开源验证**，交付可复跑工程、日志和审查包，然后**停在第一阶段**，不写正式 FA RTL。任务分六块：

- **A 环境与资料保护**：核对资料指纹；建 `official/ scripts/ model/ tests/ verification/phase1/ third_party/ runs/ reports/ evidence/ ai_traces/` 目录；探测 Windows/Python/Git/NumPy/pytest/Icarus/Vivado 并记录（个人路径匿名化）；项目专用 `.venv`，不动全局环境；实现统一入口 `scripts/phase1.ps1 -Task Doctor/AllCore/External/Package`，每次运行独立编号、日志、返回码，禁止复用旧输出。
- **B 数据与软件参考**：解析 512 行十六进制 `.mem`，按 `raw/256` 解码为 Float64，规范化大端 SHA-256 校验（现有 Q/K/V 已核对与任务书指纹一致，均值极值也一致）；两条**独立**浮点路径（普通参考 + 8×8 分块在线 softmax 交叉检查），两种缩放（1 与 1/√32）、无 Mask、atol=1e-10/rtol=1e-12；复现 B3 数值锚点（未缩放/缩放末端原码 SHA-256 与统计值）；B4 补边界/随机最小测试矩阵（种子 20261219）；**不得覆盖正式 expected.mem**。
- **C 独立验证官方 SRAM**：不改 `simple_sram_8port.v`，写自检 TB，覆盖 512×16/ADDR_W=9 和 2048×16/ADDR_W=11 两种实例，S01–S06（写读回、异步读、使能、写模式与跨沿、随机压力、双写同址违规检测），保留波形和文字时序表。
- **D 验证官方 TB 可信度**：D1 原样编译三 .v（空壳、缺 expected.mem 属预期）；D2 在 `verification/phase1` 写一个 `BUS_SMOKE_ONLY` 临时 XOR DUT 薄封装（同名替换、二选一编译，不得混编，不碰官方 TB/判定），Python 独立生成 XOR 期望并旁路协议监视；D3 必做故障注入 T0–T6（尤其 T2 翻 expected[257] 应报 O[257]/字地址 1793 恰好 1 字不同、T3 双写冲突、T4 越界写 1535、T5 禁 done 触发 MAX_CYCLES=100000、T6 非法 golden `xxxx`），区分真正的 EXPECTED_FAIL_OK 与启动/编译失败；D4 可选 Yosys/Vivado 综合演练，不冒充正式数据。
- **E 六个开源项目定向验证**：ml_dtypes、Systolic-Array-Output-Stationary、fp8-multiplier-adder（P0）；flashattn-accelerator、PULP ITA、ATTENTION_ACCELERATOR（P1）。要求记录 URL/commit/许可/命令/日志，按 REPRODUCED/PARTIAL/STATIC_ONLY/BLOCKED/FAILED 定性；E3 给出 FP8 E4M3FN/E5M2 编码检查（0x38=1、0x01=2⁻⁹、0x7e=448、0x7f=NaN 等）、外部乘法器重点用例、FP8 输入量化敏感度复核（预实验值 0.03791/0.02150/0.04613 等）；第三方代码隔离、不进课程工程、不上传老师数据。
- **F 验收打包回传**：根 README、`reports/phase1_review.md`、`reports/tests.csv`、`reports/opensource.csv`、`reports/questions.md`（≤5 个优先讨论问题）、生成 `FlashAttention_Phase1_Review.zip`（排除第三方全文、venv、大波形、个人路径），并做一次全新目录的干净复跑以排除假成功。最后按“命令与结果 → 失败与阻塞 → 审查包路径 → 待共同决定的问题”简报，然后暂停等架构讨论。

## 三、当前工作区状态（只读检查）

- 已有：任务书 md、两份 PDF、[code/rtl/flash_attention_top.v]（空壳）、[code/rtl/simple_sram_8port.v]、[code/tb/tb_flash_attention.v]、`code/build/{q,k,v}.mem`（各 512 行，CRLF，规范化 SHA-256 与任务书完全一致）。
- 缺失/未建：`official/ scripts/ model/ tests/ verification/ runs/ reports/ evidence/ ai_traces/ README、.venv、expected.mem`（官方本就不提供，由 Golden 生成）；未见 `资料包.zip`（仅有已解压的 `code/`）；PATH 中无 `iverilog/vvp/vivado/xvlog`，仅有 `git` 和 Python 3.13.16（无 NumPy/pypdf 等）；当前目录不是 Git 仓库。

尚未开始任何实现改动。如需我按任务书从 A（目录结构、Doctor、venv）开始执行第一阶段，请告诉我即可。

---

## 02　第一阶段执行

**提问者**

工作区里的文件就是课程资料包。Vivado 还没有安装完成，依赖它的测试暂缓。其余工作按第一阶段任务书执行。

**DS**

## 已运行命令与结果

- `python scripts/phase1_cli.py -Task Doctor`：PASS；环境、官方原件校验与脱敏正常，Vivado/XSim 为 `PENDING_INSTALL`。
- `-Task AllCore` 两次干净重跑：各 51 项，均为 PASS 44 / EXPECTED_FAIL_OK 6 / COMPILE_OK 1 / FAIL 0；状态与关键指纹一致。覆盖 A/B1–B4、C SRAM 自检（checks=2224 errors=0 expected violations=2）、D0–D3/T0–T6 官方 TB 可信度与故障注入。
- `-Task SynthDrill`（D4）：Yosys 独立加法器演练完成，74 cells，check 无问题、无警告；明确仅为临时环境验证，不代表 FA 资源或时序收敛。
- `-Task External`（E1–E3）：六项开源项目 5 项 REPRODUCED、1 项 PARTIAL，0 FAILED/BLOCKED；FP8 乘法器 65536 组全分类完成（exact=40122），上游原始失败单独保留。
- `-Task E4Diag`：LUT 采样诊断完成，T=6/8/12 的 MAE 为 0.001909 / 0.002519 / 0.003961，与任务书预期一致。
- `-Task Package`：PASS；生成并解压自检通过，301 entries，无个人路径/令牌泄露、无第三方全文/venv/vvp 混入，CSV 日志路径全部存在，解压后 Python 编译、PowerShell 解析及 Doctor 均通过。

## 失败与阻塞

- 唯一硬件阻塞：Vivado/XSim 尚未安装完整，`PENDING_INSTALL`；未重装、未改全局环境。
- 范围限制：`flashattn-accelerator` 与 PULP ITA 的本机环境只能复现 golden/生成器，RTL 仿真依赖未安装工具，已在报告中标为 PARTIAL/静态定位，未伪造 PASS。
- `ai_traces/` 原生对话需你在 Qoder 界面导出，脚本无法替代。

## 审查包路径

[FlashAttention_Phase1_Review.zip]  
SHA-256：`e82c6f665538e9c2ea791ab5efa2f80923f369b63d959bbf3b23dc28dbc6a949`  
自检记录：[evidence/package_selftest.json]

## 需要共同决定的问题

详见 [reports/questions.md]（按优先级最多 5 项）：外部存储与 8×8 双侧供数、在线更新/缓存位宽与 LUT、FP8 定位与零点/饱和/舍入语义、总线 monitor 与顶层接口契约、Vivado/XSim 缺口与综合时序边界。

第一阶段到此停止，等待架构讨论；未开始正式 FA RTL，也未混入临时 XOR 期望文件。

---

## 03　第二阶段与补测

**提问者**

附件　FlashAttention_DS_Phase2_完整交接包.zip、FlashAttention_DS_补测与第二阶段任务书.md

请将第二阶段交接包和补测任务书对照阅读，把前一阶段的补测纳入本轮开发。

**DS**

本阶段任务已全部完成，最终审查包也已生成，并已通过打包自检。

**回传包**
- 文件：[FlashAttention_Phase2_Review.zip]
- SHA-256：`368bede322dffbdd32f1d39bb8678300473d9e9e8d75fbdcce4bbaa2962b6370`
- 包内包含 3,482 个文件；未发现泄漏、禁用路径或缺失文件，CRC 校验通过。

**具体通过项**
- **XSim 补测**：在全新目录中，Doctor 项为 PASS（XSim 实测可用，Vivado 2018.1 的许可证探针可用）；AllCore 的 Icarus 与 XSim 均为 PASS（51 项 = 44 项 PASS + 6 项预期失败 + 1 项仅编译，0 项 FAIL），两个后端的 51/51 项逐例结果一致。
- **软件与 Golden**：Golden 套件为 PASS，共 624 个用例与模式的组合行；官方样例在 LUT、BASE2 两种模式下的输出都逐位对齐参考结果；ROM 的两种生成路径得到的 512 项结果一致。
- **单元与负例**：Icarus 与 XSim 两个后端均为 PASS，各 43 项（9 项 PASS + 34 项预期失败）；首错定位负例为 PASS，共 11 项；短波形为 PASS，VCD 文件与三个时间窗的逐拍 CSV 文件均齐全。
- **真实串联**：在 Icarus 上运行的串联矩阵为 PASS，共 82 项；在 XSim 上运行的串联流程为 PASS，共 19 项；四种配置的双后端周期表一致；SOFTWARE_BRIDGE 输出 512/512 与独立 Golden 一致，0 处不匹配。
- **初步综合**：探针与 6 个 target 合计 7 项全部 PASS，没有出现锁存器、组合除法或取模，也未发现多驱动或位宽问题；`synth_array` 使用 LUT 3367、FF 5107、DSP 64，WNS 为 +0.031 ns；其余 target 为 10 ns 探索约束下的预布局负 WNS（loader −3.305 ns、p_cache −0.565 ns、exp8 LUT −0.139 ns、exp8 base2 −9.780 ns），已如实标注为探索性估算，并非完成布局布线后的时序结论。
- **打包自检**：PASS；从新解压的临时目录中重新运行 Golden 与官方样例，均成功，且校验项全部通过。

**剩余阻塞：无。**

**待评审事项**
- 本阶段只推进到既定停止点：未集成正式 FA 顶层，未实现正式 VPU、历史 U/D 硬件及 FP8 硬件，也未作出整机通过的结论；串联末端明确标注为 `SOFTWARE_BRIDGE`。
- 综合部分仅有预布局探索结果，负 WNS 留待下一阶段做时序收敛；综合告警已逐类记录原因（见 `evidence/synth/warnings.json`）。
- XSim 调度单测为 MOCKED，真实 XSim 证据以实际运行日志为准。
- 原生 AI 会话轨迹未放入回传包，需按课程要求在 Qoder 中另行导出并单独保存。

详细内容见包内 `README.md`、`reports/review.md` 与 `reports/decisions_needed.md`。

---

## 04　第三阶段整机开发

**提问者**

附件　FlashAttention_DS_第三阶段完整交接包.zip、FlashAttention_DS_第三阶段任务书.md

附件是第三阶段完整交接包，请先阅读 README_FIRST.md 和第三阶段任务书，在现有第二阶段工程上继续开发。

reference 目录包含已经过独立验证的联合架构原型，允许复用其算术实现，但必须按照任务书补齐正式工程所需的握手、反压、缓存生命周期和全局控制逻辑。

请完整执行3A至3I，充分利用本机已经安装的 Vivado 2018.1。所有结论必须有真实运行证据，不得用理论预测替代整机实测。完成后按照任务书要求回传 FlashAttention_Phase3_Review.zip。

**DS**

已完成 3A–3I 的全流程执行、证据归档与最终打包复验。

**回传包**
- [FlashAttention_Phase3_Review.zip]
- 大小：9,578,179 字节
- 最终 SHA-256（包外另记）：`7e5dc1ed8ec9fa73f083f38a3a6220c6608f3d9942598c1db6ab32762111e5f9`
- 包外记录文件：`C:/fa3tmp/FlashAttention_Phase3_Review.sha256.txt`
- 说明文档：[README.md]、[reports/review.md]

**实测结果摘要**
- 最终归档解压后 1696 个文件，`SHA256SUMS.txt` 全部匹配、无缺失、无额外文件、无 `.dcp/.vvp/.zip/.pdf` 等排除项及个人路径/用户名残留。
- 最终归档从包外不同盘符目录完成干净解压复跑并通过：`qa/check_return.py`（82 行）、`qa/make_matrix.py` 再生比对（字节一致）、Doctor、两种 Exp 官方样例、一次压力运行，5 步全部 `PASS`（`rc=0`）。
- 功能矩阵 **82/82 PASS**：默认 `e0p1c1`（LUT 指数、P=1、C=1、Icarus、未修改官方 TB/SRAM）；同 Exp 下双指数模式、P/C 配置、Icarus/XSim、正常/压力输出逐字一致；生命周期、协议负例、中间量全对照与回放均 0 mismatch。
- 性能与压力：默认 1360→1229 拍（1.106591×，降幅 9.6324%）；访存拍数保持 384 不变；五类压力注入与极端满队列/仲裁争用均独立实测并记录真实命中计数与关键窗口波形/逐拍 CSV。
- 综合（Vivado 2018.1，固定 `xc7a35tcpg236-1`，10 ns 预布局估算）：
  - `p3_mul35` Pass（WNS +1.546 ns）；
  - 整机 LUT `P=C=1` WNS -5.258 ns（TNS -830.103，391 失败端点）；BASE2 `P=C=1` WNS -12.533 ns；LUT `P=C=0` WNS -5.258 ns；`p3_backend` WNS -1.765 ns；
  - hold 全部无失败，`check_timing` 未约束/无时钟/组合环均为 0，0 锁存、0 组合除法/取模；
  - 20 ns 放宽分层预布局 WNS +4.742 ns、TNS 0，但仅作证据分层；
  - LUT `P=C=1` 实现尝试 `opt_design` 完成，`place_design` 因 402 个逻辑端口超过器件 106 个用户 IOB 失败（Place 30-415），未进入 route，**不声称布线后 Fmax/功耗**；
  - Yosys 0.33 交叉检查全部完成且通过 `check -assert`；Vivado 整机总 DSP=80（预算 90），但 Yosys 对 BASE2 映射为 96 DSP-like（8 个 `exp_lane_base2` 各 2 个），该跨工具差异已如实记录在 `reports/synth.csv`、报告和决策文档中。

本阶段在 Phase-3 边界停止，未开展 FP8、压缩、混合精度、反序 KV 或最终课程报告。

---

## 05　阶段 3.5

**提问者**

附件　FlashAttention_DS_Phase35_完整交接包.zip、FlashAttention_DS_Phase35_任务书.md

开始执行阶段 3.5。

请解压附件，先阅读 README_FIRST.md 和完整任务书，再结合第三阶段现有工程开展工作。

本阶段的架构优化方案已经由我们讨论确定，附件中也提供了经过初步实验验证的 RTL 原型。请严格遵守任务书中的版本划分、实验对照和验证要求，保留第三阶段原始工程。

常规工程问题自行解决，不需要逐项向我确认。遇到物理实现失败时，按照任务书进行诊断并保存证据，继续完成其他可执行工作。

完成后按要求回传 FlashAttention_Phase35_Review.zip 及简短总结，暂不进入下一阶段。

**DS**

阶段 3.5 已完成并打包，未进入下一阶段。

**推荐候选与最大风险**
- 推荐 **V3（ram）**：周期与 V2 相同，均为 1059；但资源明显更小。V3 的 LUT 模式通过 15ns，BASE2 通过 20ns；V2 的 LUT 模式和 BASE2 模式都只通过 20ns。
- 最大风险：OOC 只把 402-bit 业务接口当作内部边界，不解决 `xc7a35tcpg236-1` 封装中 IOB 数量不足的问题，也不代表可上板或实测 Fmax。10ns 下 V3 的输出接口路径仍差 0.62–1.18 ns。

**四版周期（官方样例，实测）**

| 版本 | 周期 | 相对上一版 |
|---|---:|---:|
| V0 base | 1229 | — |
| V1 sched | 1139 | −90 |
| V2 pipe | 1059 | −80 |
| V3 ram | 1059 | 0 |

**验证结果**
- 冻结矩阵：`reports/phase35_matrix.csv` 的 106 行全部 PASS，其中 V0、V1、V2 各 8 行，V3 82 行。
- 额外测试：`reports/extra_tests.csv` 的 85 行全部 PASS。
- 在干净解压目录中，`verify_manifest35.py` 输出 `MANIFEST_PASS`；`qa/check35.py .` 退出码为 0，并输出 `OK: 106 evidence rows`。
- 清洁解压重建的 smoke 测试：V0 官方样例 PASS 1229，V3 官方样例 PASS 1059，V3 BASE2 压力 PASS 1233；`docs/smoke_record.md` 和 `runs/smoke_clean_unpack/` 有记录。

**两种模式的资源（route 阶段，V3 与 V2 对比）**

| 版本 | 模式 | LUT | FF | BRAM36 | DSP |
|---|---|---:|---:|---:|---:|
| V3 | LUT | 14636 | 24015 | 4 | 80 |
| V3 | BASE2 | 15566 | 24151 | 4 | 80 |
| V2 | LUT | 17539 | 36301 | 4 | 80 |
| V2 | BASE2 | 18471 | 36437 | 4 | 80 |

全部实验满足 LUT≤20800、FF≤41600、BRAM36 等效≤50、DSP≤90；V3 的 66 个 RAM32M 来自 loader 缓存，V2 为 0。

**OOC 时序结果**
- 通过：V3 LUT 15ns（WNS +1.588）、V3 LUT 20ns（+3.308）、V3 BASE2 20ns（+3.149）、V2 LUT 20ns（+4.342）、V2 BASE2 20ns（+4.397）、V0 LUT 20ns（+0.057）。
- 未通过但完成布线：V3 10ns（−0.621/−1.177）、V2 10ns（−0.950/−1.019）、V0 10ns（−7.108/−13.652）、V1 10ns（−6.163/−14.035）、V0 BASE2 10ns/20ns（−13.652/−4.521）。失败均来自 setup 时序；hold、脉宽、DRC 阻断和布线未通数量均为 0。

**证据路径（相对 zip 根目录）**
- 结论与说明：`README.md`、`docs/design_notes.md`、`docs/physical_notes.md`、`docs/from_zero.md`、`docs/smoke_record.md`
- 报告：`reports/review.md`、`reports/decisions_needed.md`、`reports/physical.csv`、`reports/physical_summary.md`、`reports/key_path_comparison.md`、`reports/cycles35.md`、`reports/warnings.md`、`reports/yosys_vivado.md`
- 原始证据：`runs/physical/`、`runs/physical_loader/`、`runs/matrix/`、`runs/extra/cycles/`、`runs/smoke_clean_unpack/`
- 检查器输出：`reports/check35_final.log`

**未解决事项**
- 10ns 时序尚未收敛：V3/V2 差约 1 ns。若必须追求该频率，需要接口时序或物理优化实验，并重新验证。
- 未做动态功耗/能耗测量，也未做上板与全芯片 IOB 验证；DCP 本地保留并索引于 `reports/dcp_index.csv`。

压缩包位置：`./FlashAttention_Phase35_Review.zip`
SHA-256：`e9cc44abd31a69358dce4f21e3d463fa463869b712dbd51925d627c75aea7ecb`

---

## 06　阶段 3.6

**提问者**

附件　FlashAttention_DS_Phase36_任务书.md、FlashAttention_DS_Phase36_完整交接包.zip

请解压附件，阅读 README_FIRST.md 和完整任务书，在上一阶段工程的基础上开展工作。

本次优化架构已经由我们研究确定，附件中包含经过实际 RTL 仿真验证的联合原型、实验记录及验收工具。请按照任务书完成正式集成、四版本消融、阶段 3.5 遗留补测和 Vivado 物理实现。

本阶段重点是保持现有计算周期与功能正确性的同时，争取达到 100 MHz。即使未能达到目标，也要完成任务书规定的关键路径分析和回退实验。

常规工程问题自行解决，无需逐项确认。严格保留原版工程和实验记录，完成后回传 FlashAttention_Phase36_Review.zip 及简短总结。暂不进入下一阶段。

**DS**

LUT 10 ns 未通过（四个版本都完整布通，但 setup 裕量为负，未达到 100 MHz）；按任务书 F5，正式候选保留 V3。V4-RH 在 11 ns LUT/BASE2 均通过，但同档 V3 对照也通过，未形成可验证的档位或频率提升，且资源更高，因此不替换 V3。

**四版本同条件 10 ns（E1 LUT，主对比；资源=LUT/FF/BRAM/DSP）**

| 版本 | WNS/TNS (ns) | 失败端点 | 失败端点类别（最差裕量） | 资源 | 10 ns 最差路径/关键类别 | 已通过物理档位 |
|---|---:|---:|---|---|---|---|
| V3（REUSED） | -0.621/-13.229 | 66 | sram_addr 33(-0.621)、sram_en 8(-0.470)、internal 25(-0.164) | 14647/24015/4/80 | `fifo_f_reg[7][0]→sram_addr[21]`，FIFO→地址输出 | LUT 11/15 ns；BASE2 11/20 ns |
| V4-R | -0.994/-16.163 | 62 | sram_addr 36(-0.994)、internal 26(-0.422) | 14710/24103/4/80 | `fifo_f_reg[6][0]→sram_addr[43]`，FIFO→地址输出 | 无 |
| V4-H | -0.425/-3.397 | 8 | sram_en 8(-0.425) | 14775/24149/4/80 | `u_loader/cur_kind_reg[0]→sram_en[0]`，loader→使能输出 | 无 |
| V4-RH | -0.055/-0.055 | 1 | internal 1(-0.055) | 14853/24237/4/80 | `pending_row_reg[0]→u_vpu/g_mul[7].u_mul/lo_reg/B[3]`（7 级，route 6.688/8.074 ns=82.8%） | LUT 11/15 ns；BASE2 11/20 ns |

**两模式补测**：BASE2 10 ns 中 V3 为 -1.177/-20.107 ns、失败 51（sram_addr 38、sram_en 8、internal 3、sram_wdata 2；15569/24151/4/80），V4-RH 为 -0.022/-0.022 ns、失败 1（internal 1，最差 `d_rescale_issued_reg→u_vpu/g_mul[4].u_mul/lo_reg/A[5]`；15791/24373/4/80）。回退按 F2 止于首个合格档：V4-RH LUT 11 ns +0.393/0、V3 LUT 11 ns 对照 +0.186/0；V4-RH BASE2 11 ns +0.359/0、V3 BASE2 11 ns 对照 +0.092/0；V4-RH/V3 LUT 15 ns +1.974/+1.588，BASE2 20 ns +4.850/+3.149。V4-RH 同档 WNS 略高，但较 V3 多约 200 LUT、222 FF 且 BRAM/DSP 相同，未构成可验证频率收益。F3 `phys_opt_post_place` 分支与默认 place DCP 存在差异，post-physopt 仅 max 分析 WNS +0.509，但最终 route 仍为 -0.055/-0.055、失败 1、资源不变，判无改善并停止，默认流程保留。12.5 ns 与 BASE2 15 ns 未运行，不判失败；两次超时重跑的原日志与完整重跑记录均保留。

**功能/协议**：矩阵 106/106 PASS（V3 8、V4-R 8、V4-H 8、V4-RH 82；Icarus 78/XSim 28；E0 53/E1 53），normal 1059 拍、stress 1233 拍；逐拍差分 12/12 PASS；额外测试 35/35 PASS；生命周期 12/12 PASS；负例 8 类定向故障均检出；Yosys 10/10 PASS（与 Vivado 分开）；smoke35 4/4；smoke36 5/5。全部物理配置 15 个完整布通、路由错误 0、阻断 DRC 0、hold/pulse/async 通过、staged 哈希与端点核对全 MATCH。

**不可验证项/边界**：未做上板、bitstream、功耗或实测 Fmax 测量，未从 WNS 外推 Fmax；未运行档位不判失败，LUT 不外推 BASE2；`clock_skew_ns` 等缺失属性按 N/A；H 定向 TB 采用已记录的 Icarus 模块级夹具限制；DCP 只保留本机并按索引 `reports/dcp_index.csv` 排出压缩包。

**最终压缩包**：`./FlashAttention_Phase36_Review.zip`，14,117,059 字节，4,623 条目，SHA-256 `3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae`。候选包 A（SHA-256 `2e1f86536315e1990cc2fefe833cdb5ac3a300410d0ee353fbb976bcb1f00507`）干净解压 smoke36 5/5 PASS；A/B 受保护输入 148 个文件逐项哈希相同（仅 A/B 0、差异 0、RESULT=PASS）；独立解压 B 最终校验 RESULT=PASS（check36、12 对 compare36、15 个物理路由行对原始报告/CSV 抽验、smoke35/36 原始日志与 DCP 索引保留）。已完成，不进入下一阶段。

---

## 07　阶段 3.6.1

**提问者**

附件　FlashAttention_DS_Phase361_完整交接包.zip、FlashAttention_DS_Phase361_任务书.md

对阶段3.6做收尾（即阶段3.6.1）

请解压附件，阅读 README_FIRST.md 和完整任务书。

上一阶段审阅时发现，Vivado 虽然成功调用了物理优化命令，但由于布局后的 WNS 达到了自动跳过条件，实际并没有执行物理综合优化。具体日志位置和原因已写入任务书。

本阶段优先利用已有 DCP 进行布线后物理优化，争取解决剩余的时序违例，达到 100 MHz。

严格遵守实验顺序、次数上限、触发条件和停止条件。保持原有功能、计算周期、器件和约束不变。常规工程问题自行解决。

完成后回传 FlashAttention_Phase361_Review.zip 及简短总结，不要提前进入阶段 4。

**DS**

**结论：V4-RH LUT 10 ns 通过（A，WNS +0.063 ns，0/67957 失败），V3 同策略未通过（E，WNS −0.584 ns，66/67513 失败），V4-RH BASE2 同策略通过（F，WNS +0.008 ns，0/68333 失败）。**

- **A（V4-RH LUT）**：有实际改动；`u_mul_i_32` LUT5→LUT6、`u_mul_i_69` LUT6→LUT5 的替换改名及引脚重排，资源不变（LUT 14853/FF 24237/BRAM4/DSP80）。原最差路径 `pending_row_reg[0]→g_mul[7].u_mul/lo_reg/B[3]` 由 −0.055 提升到 +0.654 ns；当前最小正裕量路径为 `pending_row_reg[0]→g_mul[5].u_mul/lo_reg/B[4]` **+0.063 ns**（7 级，近临界 2 条）。REPLAY_A 同输入同命令复演，报告/时序/资源/路径均一致通过，但结果 DCP 字节 SHA 不同（已记录）。
- **B**：A 首次严格通过后按停止条件未运行，无实际改动；C/D 同样未运行。**F（V4-RH BASE2）**：实际改动，原最差路径由 −0.022 提升至 +0.168 ns，当前最差 `a_arr_reg[1][7]→g_mul[4].u_mul/lo_reg/A[5]` **+0.008 ns**；额外硬件代价为 **+2 个 LUT3**（总 LUT 15791→15793，其余不变）。
- **E（V3）**：实际执行并改动（WNS Gain 0.037 ns），仍失败；最差失败路径 `fifo_f_reg[3][0]→sram_addr[21]` **−0.584 ns**，失败 66 条，TNS −12.595 ns。
- **建议保留版本**：优先 **V4-RH LUT 10 ns（A）**，BASE2 10 ns（F）也可并列保留；Phase 3.6 的 11 ns 原始通过档与所有原始输入 DCP 未改动，可回退。
- **执行数量**：新增策略/复演 **4 次**（A、REPLAY_A、E、F）；默认 DCP 恢复 **0 组**；B/C/D 因 A 已严格通过而停止，G 记为 `G_NOT_TRIGGERED`（未建 V4-RH-G、未跑仿真）；未进入阶段 4。证据仅限冻结 OOC 物理边界，不宣称上板、实测 Fmax 或功耗收益。

**回传包**：[FlashAttention_Phase361_Review.zip]（1,587,877 字节，636 条，SHA-256 `9a121d6bdbda3b213933fcb96483f8e67a212b1199e4e813eaa1b41f777c71f4`）；已解压至空目录完成 manifest 全量哈希、路径、跳过状态、审计 CSV 与复验核对。详细内容见包内 `README.md` 与 [reports/review.md]。

---

## 08　阶段 4A 定点量化

**提问者**

附件　FlashAttention_DS_Phase4A_完整交接包.zip、FlashAttention_DS_Phase4A_任务书.md

请按阶段 4A 任务书和交接包继续开展定点量化实验与硬件验证。

**DS**

## 阶段 4A 完成回传

**交付包**：[FlashAttention_Phase4A_Review.zip]
**SHA-256**：`2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431`
**大小/条目**：24,111,952 字节，4143 个 zip 条目（清单 4142 项）；清单哈希、相对路径、重复条目、CRC、禁止产物检查全部通过。

### 三项主要观察（含数据与反例）
1. **输入量化敏感性随分布翻转，不能简单认定“K 最敏感”**  
   全量 E0 LUT：K6 MAE `0.0076625` > V6 `0.0032980` > Q6 `0.0016662`；E1 BASE2 同序。但 legacy/small/rare 中 V6 最差（legacy E0 `V6 0.0047785 > K6 0.0030967`）；wide 中 Q6/K6 仅 `1.016e-11`、V6 `0.0038628`；极端例 `edge_k_lsb` K6 全 512 输出误差均为 `0.5`（真值 1.0 变 0.5），而 V6 仅 `0.0013624`。等总 8 bit 逐例严格配对 E0 为 Q83/K3/V20/平46，但均值仍 K 最差（`0.0075464` vs Q `0.0011271`），均值被少数 K 敏感例拉高。最敏感内部位置为 `S4`（MAE 0.002107, max 0.2002）、`P7`（0.001639, max 0.2835）、`A7`（0.001797, max 0.1780）、`D4`（0.031383, max 7.4698）、`TR_P`（max 1.6260）及守卫 `GUARD_U11/U10`（MAE 1.6849/3.4885, max 127.996/191.996）。
2. **同载荷下 RANGE 灾难性饱和，MIX444 保留集保持最优**  
   E0 RANGE6/4/2 MAE 高达 `20.44/27.21/29.32`、源饱和 32k–40k 次，而 QKV4 仅 `0.02748`、饱和 6294 次；Q6/K6/V6 饱和分别 1543/1031/3622 次。MIX 三组在 dev 冻结选择（六新分布等权、两模式平均、平局优先 MIX444），holdout48 未参与选择：E0 MAE `MIX444 0.0230397 < MIX228 0.0445280 < MIX660 0.167944`，E1 同序；反例是 holdout 最大单点误差 `MIX660 0.5547 < MIX444 0.5617 < MIX228 2.4531`，MIX228 在 rare/wide 有尖峰风险（dev max 191.945）。
3. **Exp/边界/硬件转换与 FP8 风险**  
   Exp 152 例 BASE2 胜 105、平 47、LUT 胜 0；LUT 在 `d>8` 归零、BASE2 在 `d≥16` 归零；引入 Phase 3.6.1 A/F 报告仅导入引用：A 14853 LUT/24237 FF/WNS +0.063 ns，F 15793 LUT/24373 FF/WNS +0.008 ns（DSP80/BRAM4 不变，无新整机物理）。微点积 REF/QKV4/QKV2 为 8 LUT/1 DSP/45-33 FF/WNS +4.932 ns，QKV0 为 111 LUT/66 FF/0 DSP/WNS +3.288 ns（非单调）；量化器 4 配置仅综合、不布线。**精度节省目前只在单点积微模块观察到 FF 小幅下降，不能宣称 ×64 或整机资源收益**。FP8 E4M3 max448、E5M2 max57344 均不能直接覆盖 S（需 21 整数位、最大约 2,097,088 raw）和 U（12 位、最大约 4096），P/A 零率高（LUT P 零 38.2%、BASE2 33.59%）且需细小数值；后续 FP8 必须按站点/分块指数缩放、共享指数或混合格式并重测饱和与尾码。

### 验证计数汇总
- 冻结：qa4a 11 文件与 V4-RH 22 条哈希未变；模型/输出哈希保持。
- 软件：全量 13984 行、92 signatures、304 references；官方验收器 `OK 13984 rows, 304 exact references, output hashes, paired errors and MIX444 control`；独立标量 1196/1196 PASS。
- Exp：两模式各穷举 1,048,577 点；加权 P/A、软件-only 零控制、RTL Exp lane 1,049,097 次比较 0 error；Phase 3.6.1 A/F 同表（source_phase=phase3.6.1）。
- 量化器：27/27 格式 Icarus + 4 XSim PASS，779,406 向量、5,456,058 断言；变异预期失败已检出。
- 窄点积：4×38,912 = 155,648 点积 PASS，控制含 II=1/气泡/末拍前复位等；XSim 每版本 3 例 PASS。
- 联合：100 普通 + 2 压力 = 102 行全部 PASS；Icarus 84 普通 + 2 压力、XSim 16 普通；`integration.csv` 唯一覆盖 102 条；普通 1059 拍，`edge_k_lsb K6 BASE2` 压力 1233 拍。仅输入 Q/K/V 真实量化器 + 原始未改核心，预处理单独计时。
- 综合/布线：8/8 PASS；4 个点积全布线（WNS +4.932/+4.932/+4.932/+3.288 ns），4 个量化器 synthesis-only（WNS +5.679/+5.679/+4.735/+5.679 ns）；无除法/取模、无时序例外、无强制 LUT/DSP。
- 新短路径候选包复验：`reverify_summary.json` `ok=true`，六步均 rc=0（全量软件、验收器、量化器 1 格式、QKV0 窄点积、MIX660 sample XSim 联合、K6 edge_k_lsb BASE2 Icarus 联合），真实日志已带回 `runs/phase4a/recheck/`。

### 失败与未决
- 首版候选包复验发现测试驱动 `dot4a.py --only` 局部运行仍返回 rc=1 并覆盖局部 `dot_summary.json`，且 `fa4a.py` reverify 对 `icarus=PASS/full=PASS` 的通过字符串判定有误；已修正为单版本返回 0/1、不覆盖全量摘要，重建候选包并整包重跑六步通过。该问题不涉及受测模型/RTL/TB/冻结数据，未隐瞒产品失败。
- 未决/边界：不实现 FP8；不集成 P/A/U/D 窄化到整机；不改 SRAM/带宽；不做新整机物理/DCP/bitstream/上板/功耗/Fmax；Exp `d>8` 强制零及 K 列平移控制仅软件/实验对照；Phase 3.6.1 A/F 为导入报告。

本阶段严格停止在 4A，不进入 4B/4C。

---

## 09　阶段 4B FP8

**提问者**

附件　FlashAttention_DS_Phase4B_完整交接包.zip、FlashAttention_DS_Phase4B_任务书.md

请解压附件，首先阅读 README_FIRST.md，然后严格按照阶段 4B 任务书执行。

包内包含项目方前期硬件可行性审计的 Verilog 原型和实验结果，允许复用，但必须独立验证，并完成本机 Vivado 的实际综合与布局布线。

此前的阶段 4A 工程和反馈包可以继续使用。注意保护原有正式版本，按照任务书划定的范围开展工作。遇到常规工程问题自行解决，真实保留失败结果。

完成后按照任务书要求复验，打包为唯一的 FlashAttention_Phase4B_Review.zip 回传。

**DS**

已完成阶段 4B：最终唯一压缩包已验证并通过交付检查。

**交付物：** [FlashAttention_Phase4B_Review.zip]  
**ZIP SHA-256（包外）：** `02b08a16ff083a483aa25f0829fe11b185d3b834dfaea948f1d7e8abd859947c`

在独立新目录解压后复验：`manifest.sha256` 的 2165 个文件全部 PASS，官方 `check.py results` 三项 PASS，`run.ps1 -Action check` 返回 0。

- **4A 纠错：** 重建 27 行量化器单元表；GUARD_U11 E1 完整 MAE≈1.684435689，站点饱和 1024；Q6/K6/V6 为 UQ8.6、共 14 位、RNE；宽动态组 Q6/K6 各 5120 个分数变化，但最大索引集合改变行数为 0；E5M2 范围覆盖 U 上界 4095.9375，不覆盖原始 S 上界 2097088.000488。
- **两个精度反例（实际 200 例结果）：**
  1. `fresh_wide_04`（idx172）row11 col22：原始 top2 为 Key1/Key12，差约 4673；E4 量化后最大值变为 Key12，差约 3142，V 输出误差 +242.08984，该行 MAE 83.7124。
  2. `new_wide_14`（idx80）row10 的 Key1/Key6：原始差约 861.914，E4 后最大值由 Key1 变为 Key6，差约 5736.4375，输出列1误差 +240.640625，该行 MAE 92.0729。多数样本变好（168）与整体均值变差同时存在。
- **三种 dot 差异：** MODE0 单次移位，WNS 4.921 ns、reg2reg 5.026 ns；MODE1 先低3位后高2位分段移位，WNS 4.591 ns、reg2reg 4.591 ns（12级）；MODE2 尾数扩到18位乘法，使用1个DSP，WNS 4.281 ns、reg2reg 4.281 ns（11级）。三者均通过位精确功能回归和完整布局布线。
- **4×4 是否真正达到 100 MHz：** 是。本机 Vivado 2018.1 默认映射、规定约束、无强制 DSP/LUT，完整综合+布局布线通过：LUT 2085、FF 2898、DSP 0、BRAM 0、CARRY4 208，WNS 3.864 ns、TNS 0、WHS 0.015 ns、THS 0，布线完成 4614/4614（100%），16 个 PE。
- **8×8 停止位置：** 先综合（LUT 8000、FF 11232、64 PE），随后按任务书只做了一次默认完整实现并实际通过：LUT 7998、FF 11232、DSP 0、BRAM 0、CARRY4 832，WNS 1.683 ns、WHS 0.022 ns，布线完成 17751/17751；随后停止，未追频率。
- **仿真覆盖：** Icarus 121 项通过，另有 2 个隔离负向变异按预期报错（量化平局、阵列通道顺序）；XSim 110 项通过，三 dot 两 tile 共 5 模块×5 样本×2 模式×2 节奏×2 模拟器，200 次运行/100 个逻辑比较全部匹配；保留 XSim enc8→tile4 全流程与 mid 负值回读波形及 3 次失败重试记录。
- **旧接口不兼容：** direct 模式 old152 高溢出 512 行（fresh48 为 0）、非网格 0；mid 模式 old152 负数 19458 行、非网格 421 行；V 往返出现 value=256 共 4593 行（old152 为 4466），与旧 8 位/原始值语义不兼容，需加宽或截断并单独汇报。旧接口仅做软件级桥接检查，不声称完整 RTL 集成。
- **未解决/限制：** E5M2 仅软件比较；fresh48 为可见留出集非盲测；mid 仅离线有符号算术验证，硬件未加极值缓存或在线中心选择；阵列吞吐仅统计预编码无气泡 QK，未计入在线编码供数停顿；未进入 4C、FP8 PV、全芯片集成，未做功耗/比特流/最大 Fmax 声明。所有真实失败与重试保留在 `reports/failures.md` 和 `runs/`。

---

## 10　阶段 4C 中心化

**提问者**

附件　FlashAttention_DS_Phase4C.md

请按 4C 任务书继续开发，完成 K 中心化实验与预处理器验证。

**DS**

阶段 4C 已完成，唯一回传包位于：

[FlashAttention_Phase4C_Review.zip]

- 大小：3,787,857 字节，318 个条目
- SHA-256：`08432b4ee4b7b602f1978c683cf0eaff18b0bc95ca0ab037e1b522c5027b2e41`
- 已用 Python zipfile 在新目录解压复验：`manifest.sha256` 317 个文件 PASS；软件汇总结果哈希一致；1 帧 mid→tile4 联测 PASS（128 个中文字/512 字节，256 个 Score 与 4B `model.npy[1]` 一致），`REVERIFY PASS`。

**主要实测结论**

- 软件 200 例平均 MAE：E4-direct 0.957，**E4-mid 0.704**（配对胜/平/负 140/40/20）；固定 V 为原始精度后 mid 0.302 对 direct 0.563。但 mid 最坏绝对误差 252.344 略大于 direct 的 249.836，`fresh_wide_02` 第 9 行 mid 行 MAE 81.997 而 direct 2.365，存在真实尾部反例。
- 压力集 96 例：mid 整体 2.893 对 direct 3.179，但 near-tie 类与幅度 32 档更差，且 E4-first 整体更好（2.453）；该结果仅反映合成边界，不能外推真实模型。
- Switch 触发在全 200 例为 33/200，压力集 41/96，主要是在识别分布；Switch-mid 对 Switch-direct 均值仅差 -0.030，格式切换贡献远大于平移。
- 硬件功能全量逐字一致：200 帧 102400 个 K 编码、联测 51200 个有符号 Score 与 4B 完全一致；控制边界、气泡、复位打断、连续帧及 XSim 6 用例均 PASS。
- 物理结果（Vivado 2018.1，10 ns OOC）：中点预处理器最终 `PASS`，WNS +0.399 ns，2264 LUT、1332 FF、1 BRAM36、0 DSP；直接对照 `PASS`，WNS +4.317 ns，207 LUT、114 FF、0 BRAM。两者 K 输出载荷同为 4096 bit/帧；中点连续帧周期 260 拍、首输入到首输出 132 拍，直接对照为 128 拍/帧、1 拍延迟。
- 中点首轮布线曾 WNS -5.457 ns 失败，已归档；仅做一轮针对改流水线修复后功能保持逐字一致并通过时序，未再改源码或约束，未做第二轮。

**限制与未完成硬件验证**

TB 中用于接正式 `tile4` 的重排缓冲未综合；当前只是分段联测，未做整机整合、板级、比特流、真实吞吐与功耗测试。原始 `FlashAttention_Phase4B_Review.zip` 未改动（SHA-256 `02b08a16ff083a483aa25f0829fe11b185d3b834dfaea948f1d7e8abd859947c`），V4-RH 未改动。到此停止于 4C。

---

## 11　阶段 5 分析与验证

**提问者**

附件　FlashAttention_DS_Phase5_任务书.md

上一阶段已完成审阅，请按第五阶段任务书开始架构分析和实验验证。

**阶段 5 验证输出**

```text
[PASS] G0_baseline_protection {"archives": 3, "rtl_excerpts": 6}
[PASS] G1_4c_closeout {"diagnostic_rows": 18, "cases_all": 1776}
[PASS] G2_trace_ledger {"runs": 16, "flags_rows": 19468, "critical_windows": 384, "overlap_windows": 8}
[PASS] G3_softmax {"exp_rows": 26, "ops": 14, "p_checks": 35, "reuse_rows": 9}
[PASS] G4_array_scaling {"array_rows": 5, "fixed_s": [4, 8, 16]}
[PASS] G5_scheduling {"model_rows": 18, "event_rows": 642, "ablation_rows": 58, "validation_rows": 34, "traversal_rows": 28}
[PASS] G6_package {"manifest_files": null, "ledger_rows": 77, "tables": 19, "figure_data_rows": 158}
PHASE5 VERIFY PASS
rc=0
total 8
-rw-r--r-- 1 <USER> 197609 1596 Dec 23 15:50 verify_result.json
-rw-r--r-- 1 <USER> 197609    0 Dec 23 15:50 verify_stderr.txt
-rw-r--r-- 1 <USER> 197609  631 Dec 23 15:50 verify_stdout.txt
```

---

## 12　阶段 5 进度检查

**提问者**

先暂停执行，帮我判断第五阶段还剩哪些工作，是否有必要提前准备交接文档。

**DS**

阶段 5 主体已完成并通过验证：`PHASE5 VERIFY PASS`（G0–G6）、6 个负向测试全 PASS，工作目录 `C:/fa5/pkg` 已齐备，只剩最终封包，大约还需 4 个短步骤、少量额度：

1. 生成根目录 `manifest.sha256`（脚本 `scripts/phase5/make_manifest.py`）。
2. 在封包前用只读验证再确认一次（已保存 `runs/final_reverify_pkg`）。
3. 生成工作区根目录唯一的 `FlashAttention_Phase5_Review.zip`，记录 ZIP 的 SHA-256、大小、条目数。
4. 解压到全新短路径（如 `C:/fa5_final_20261223`），运行 `python -B run_phase5.py --json <外部路径>` 做最终独立复验，保存真实 stdout/stderr/rc。

建议提前留一份很短的交接说明，成本很低，防止中途额度耗尽：写明工作目录、当前已验证状态、上述 4 步命令、ZIP 目标路径以及原始冻结包未改动。交接说明可放在工作区外部临时状态文件，不必塞进最终 ZIP；最终 ZIP 生成后仍以新解压复验为准。目前我先暂停，不执行任何操作。

---

## 13　阶段 5 封包确认

**提问者**

我想确认一下，当前是否已经完成计算和验证，只剩整理回传包与最终复验？

**DS**

对，主体开发和全部验证已经跑完，现在只差最后的“封包 + 新解压独立复验”，还没有生成最终 ZIP。

已完成：
- 阶段 5 全部数据、模型、表格、图、报告和脚本已在 `C:/fa5/pkg`
- 正向验证 `PHASE5 VERIFY PASS`，G0–G6 全过
- 6 个负向测试全过，原始结果未被改动
- 预封包复验日志已存到 `runs/final_reverify_pkg`

剩余（都不涉及新实验或 RTL/Vivado，只需少量额度）：
1. 生成根目录 `manifest.sha256`
2. 打出 `FlashAttention_Phase5_Review.zip`
3. 解压到全新短路径做独立复验并保存日志
4. 给出最终简短中文回复

如果额度现在就紧张，可以停在当前已验证状态；后续照这几步收尾即可。

---

## 14　阶段 5 最终回传

**提问者**

请优先完成必要的交付工作，将第五阶段需要反馈的材料打包回传。

**DS**

阶段 5 已完成打包，并在全新的解压目录中复验通过：

- 反馈包：[FlashAttention_Phase5_Review.zip]
- 包内包含 330 个文件，共 4,595,505 字节
- SHA-256：`4b6012ae8f006d945a58c03efbf16f0f7ac856508da42dca070edbc00ab8dd6a`
- 已全新解压到 `C:/fa5_final_20261223`，独立复验的结果为 `PHASE5 VERIFY PASS`，G0–G6 全部 PASS，退出码为 0，stderr 为空
- 复验记录保存在 `C:/fa5_final_20261223_ext/`；原始冻结包和项目目录未改动

真实失败或边界已按实际保留：16×16 的同映射方案因 DSP 272>90 标为 BLOCKED；压力场景下调度模型标为 PARTIAL 边界；4C 归因已修正，但 4C 的结论没有改变。阶段 5 到此停止。

---

## 15　阶段 6 工程收尾

**提问者**

请依据 FlashAttention_DS_Phase6_工程收尾任务书.md 完成第六阶段的工程收尾与最终交付验收。

**DS**

阶段 6 工程收尾与最终交付验收已全部完成，唯一交付包已在全新解压目录中完成独立复验并全部通过。

## 一、唯一回传包与完整性校验

文件：FlashAttention_Phase6_Review.zip

大小与条目：5,937,208 字节，共 435 个文件（根 manifest.sha256 涵盖 434 项，无自引用）

SHA-256：5a1a6cdd3ff44da14da20cea50b2d8a6c7b40e3a53d1df5357fe8c239a612388

ZIP CRC 与洁净复验：ZIP CRC 校验通过；解压至全新短路径执行 python -B verify_phase6.py 返回 rc=0（PHASE6 VERIFY PASS）；全包 404 个文本文件扫描 0 个人绝对路径/用户名、0 密钥/凭据/许可证、0 编译垃圾。工作区原有 7 个冻结审查包（Phase 3.5/3.6/3.6.1/4A/4B/4C/5）SHA-256 全部未改动。

## 二、门禁验收结果（H0–H6 全部 PASS）

|门禁|结果|关键实测与证据路径（包内相对路径）|
|---|---|---|
|H0 基线与来源核验|PASS|reports/source_hashes.csv 校验 7 个冻结包、16 个 V4-RH RTL 与官方 TB/SRAM/QKV 逐字节未改|
|H1 Phase 5 三项修正与复验|PASS|Phase5_closeout/ 完成全部 3 项精确修正并逐项传播（31 个文件改动见 closeout_diff_hashes.csv，原 evidence/ 与 4c_closeout/ 0 文件改动），重跑 run_phase5.py G0–G6 全 PASS、6/6 负例全 PASS|
|H2 正式编译闭包|PASS|submission_candidate/ 基于冻结 V4-RH（build_id = p36-joint-590ef4d17082）构建：filelist_synth.f 仅含 16 个正式可综合 RTL、filelist_sim.f 含 18 个仿真源严格分离，0 重复模块、0 FP8/XOR/验证封装混入综合源，ROM 与 Golden 校验通过|
|H3 双模式×双仿真器 512 字实测|PASS|从独立压缩包干净解压后实测 4 组均通过官方未改 TB（均 512/512 逐字匹配、1059 compute cycles、独立 Golden 比对 0 mismatch）：Icarus(WSL) LUT/BASE2、Vivado 2018.1 XSim LUT/BASE2，日志与输出存档于 runs/official_{icarus,xsim}_{lut,base2}/|
|H4 负例与干净提取复验|PASS|runs/negative_check/ 隔离副本篡改 index=257（0215→0214），LUT 与 BASE2 均检出 rc=1、mismatches=1、首错定位 257，原输入未改；根清单与 submission_candidate/manifest.sha256 均全量通过|
|H5 报告证据与台账|PASS|report_evidence/ 包含 18 条程序校验台账（claim_ledger.csv，严格区分 实际仿真/物理/解析/模型）、report_index.md、advanced_and_ai_index.md、5 张自动生成图（PNG+SVG）及 19 份可编辑 CSV|
|H6 卫生与合规检查|PASS|0 密钥、0 许可证、0 个人绝对路径/用户名、0 编译二进制产物|

## 三、Phase 5 三项精确修正要点（Phase5_closeout/）

2.1 模型来源与验证口径：修正 model/events_params.csv 中 P33/P34/P36 为真实 V4-RH_e0p0c0_normal / V4-RH_e0p1c0_normal 轨迹路径与行号并补充 P34b（request_v1_late_latency）及冻结 RTL 触发规则行号（共 47 行）；将 normal P/C 命中统一改为开关配置一致性复核（switch_consistency_check_normal，非七组独立留出验证，E1 同周期非独立架构变化）；修正 model_scheduler.py 单块 MAC 注释（QK 2048、PV 单 feature 512/四 feature 2048、整帧 8192）；明确后端/FIFO 为聚合偏移与屏障近似，并区分 PV prepare/wait 与有效计算起点。

2.2 K 优先遍历成本：保留条件性 384→320 beats（6144→5120 B，不宣称整机提速）；基于冻结 RTL 核算额外 1 组 Q 核心数值字段 u_mem(1120 B) + d1_arr(19 B) + m0(37 B) = 9408 bit = 1176 B（明示不含有效位/标签/控制/多路与端口开销，非完整硬件成本），将 1400 B (u_mem+hist_mem) 与 1796 B 全切片明确重标为特定存储复制估算而非严格下界，并补齐 loader q/a/b_cache（3×512 B）容量与跨 Q 组覆盖条件分析（traversal_traffic.csv 共 31 行）。

2.3 Figure 3 标注：将 Panel A 横轴改为 Interface bandwidth M (words per beat, UQ8.8)，刻度标明 4 (64-bit, hyp.)、8 (128-bit, actual)、16 (256-bit, hyp.)，显式区分 s=8, M=8 实测基线（1059）与模型估计（如 1027、2187）。

## 四、保留边界与交接说明（详见 reports/failures_and_limits.md）

未美化项：s=16 同映射因 DSP 272>90 维持 BLOCKED；stress 调度模型欠预测 75/136/113/174 拍维持 PARTIAL；OOC（3.6.1 10 ns A/F 与 3.6 11 ns 回退档）不覆盖器件 106 IOB 封装限制，不推导板级 Fmax/比特流/功耗；4A/4B/4C 独立拓展未合入主系统。

排错记录：Icarus 仿真初版 -P tb_flash_attention.dut.EXP_MODE=1 未覆写子实例参数，已统一改为仿真专用 submission_candidate/sim/tb_override_base2.v（不进综合源）+ vvp -n，未修改任何正式 RTL 与官方 TB。

交接项目方：最终课程报告成稿、课件第 27 页进阶学术查证（FP16/MXFP8、FA 版本文献对照、O(N^{9/4}) 待核查项）及合规脱敏 AI 对话 trace 随 Canvas 包最终提交由项目方负责。阶段 6 到此停止。
