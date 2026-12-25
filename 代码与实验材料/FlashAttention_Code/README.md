# FlashAttention 课程大作业 — 代码与实验材料

小组成员：庞凯杰、马壮

## 1. 目录与阅读顺序

本包按课程规定的两类计算代码分类，同时将测试数据、输出和物理验证报告单独归档。正式项目采用 V4-RH（build_id `p36-joint-590ef4d17082`），8×8 共享脉动阵列、UQ8.8；默认 LUT 指数路径，另有 BASE2 可选路径。

| 分类 | 主要内容 |
|---|---|
| `01_Verilog_HDL/main/` | 正式 16 个 RTL、综合/仿真清单、官方 TB 和 SRAM、ROM、BASE2 仿真参数覆写 |
| `01_Verilog_HDL/phase4a/` | 定点量化器、窄点积验证及其历史工程依赖 |
| `01_Verilog_HDL/phase4b/` | 独立 FP8 编码、点积、4×4/8×8 阵列及测试平台 |
| `01_Verilog_HDL/phase4c/` | K 中点平移、直接编码及联测用 RTL / TB |
| `02_Software/main/` | 独立整数 Golden Model 和正式仿真、验收脚本 |
| `02_Software/phase4a/`、`phase4b/`、`phase4c/` | 量化、FP8、中心化软件模型，实验驱动与检查脚本 |
| `02_Software/phase5/` | 逐拍轨迹解析、Softmax 工作量、离散事件调度与数据流分析 |
| `02_Software/phase6/` | Phase 6 完整验收脚本 |
| `03_Evidence/` | 官方输入、逐例结果、原始仿真日志、综合与布线报告、代表性波形和验收记录 |

正式综合请**仅**使用 `01_Verilog_HDL/main/filelist_synth.f` 内的 16 个文件；扩展模块各自独立，不能递归收集整个包内的 Verilog 后一起编译。主系统目录与所有正式 RTL 均保持冻结版本的内容。独立 4A/4B/4C 仍沿用各自测试平台。Phase 3.6/3.6.1 的旧脚本和物理报告仅用于复现历史实验和解释时序演进。

## 2. 主系统：快速复现

Python 3.10+，主系统只需要 Python 标准库；HDL 仿真需要 Icarus Verilog（PATH 中的 `iverilog` 与 `vvp`，或 Windows WSL）或者 Windows Vivado/XSim 2018.1。请把代码包解压到较短的英文路径。

由于本包将 HDL、软件和数据分开，使用根目录 `prepare_project.py` 将某个工程按其原始相对路径复制到一个新目录。复制不会修改提交包或冻结源文件。以下示例从包根目录运行，输出目录应在包外：

```bash
python -B prepare_project.py --verify-only
python -B prepare_project.py --project main --out ../FA_main
cd ../FA_main
python -B scripts/verify_candidate.py
python -B scripts/run_official_sim.py --mode lut --sim icarus --work-dir ../FA_lut_run
python -B scripts/run_official_sim.py --mode base2 --sim icarus --work-dir ../FA_base2_run
```

预期：两个模式均为 512/512 个输出字匹配，1059 compute cycles。Golden 独立生成且检查冻结 SHA-256。若使用 Vivado/XSim，可用以下命令（Windows，按实际工具位置配置 `--vivado-bin` 或 `VIVADO_BIN`）：

```powershell
python -B scripts/run_official_sim.py --mode lut --sim xsim --work-dir C:\fa_lut
python -B scripts/run_official_sim.py --mode base2 --sim xsim --work-dir C:\fa_base2
```

需要单独运行 Golden 时，使用已恢复工程中的 `model/phase3/reference.py --help`，样例输入为 `official/code/build/{q,k,v}.mem`。综合直接使用 `filelist_synth.f`；仿真使用 `filelist_sim.f`，并由脚本在 BASE2 模式加入 `sim/tb_override_base2.v`。详情见恢复出的 `README.md`。

## 3. 软件、拓展与完整证据的复核

各扩展复现需要 Python + NumPy；重绘原图需要 matplotlib。详细的历史运行环境、工具路径与命令见各恢复工程的原 README。4A 的统一驱动会探测 Windows WSL，纯 Python 验收器不需要 WSL。以下均从本包根目录执行：

```bash
python -B prepare_project.py --project phase4a --out ../FA_4A
python -B ../FA_4A/qa4a/check4a.py ../FA_4A
python -B prepare_project.py --project phase4b --out ../FA_4B
python -B ../FA_4B/handoff/qa4b/check.py ../FA_4B/results
python -B prepare_project.py --project phase4c --out ../FA_4C
python -B ../FA_4C/scripts/phase4c/verify_manifest.py
python -B ../FA_4C/scripts/phase4c/matrix4c.py
python -B 02_Software/check_phase4c_numeric.py ../FA_4C
python -B prepare_project.py --project phase6 --out ../FA_6
python -B ../FA_6/verify_phase6.py
```

- 4A：检查 13,984 行矩阵、304 个基线与输出哈希；更完整的重算入口为 `scripts/phase4a/fa4a.py full`，其他实验见其帮助。历史 RTL 仅存在于本独立工程，用于复验已有版本对照。
- 4B：核对 10 个数组、3,000 行量化指标；软件重建入口 `scripts/matrix4b.py full`，硬件入口 `run.ps1`（PowerShell）。原型 handoff 文件仅是冻结检查器所需的输入依赖，正式拓展源码位于 `rtl/`。
- 4C：完整原包的输入、模型、RTL 和结果；软件重算后可比对 `reports/reverify_expected.json` 的输出哈希；跨 NumPy 版本与操作系统产生末位浮点或换行序列化差异时，使用附带的逐字段数值检查器；本阶段最初对个别反例的分析已在 Phase 5 修正，结论以 `FA_6/Phase5_closeout/4c_closeout/corrected_docs/` 与 `4c_row_diagnostics.csv` 为准。
- Phase 5：`prepare_project.py --project phase5 --out ../FA_5` 后运行 `run_phase5.py`，原样复核 G0–G6，包括工作量、访存、真实轨迹和解析/调度模型。
- Phase 6：上述 `--project phase6` 即从本包精确还原整个最终验收包（含 `submission_candidate/` 与 `Phase5_closeout/`），再执行 H0–H6。课程报告附录中的相对路径均以此恢复后的目录为基准。

所有会重新生成数据的操作请在恢复副本中进行。源代码本身无需调整。4A、4B、Phase36/361 为选取关键源码和证据的精简版，重复的中间日志、测试向量和编译缓存未全部放入提交包；恢复时自动生成精简版 SHA-256 清单。同时在 `03_Evidence/_archive_manifests/` 保存原归档清单，便于追溯。Phase 4C、Phase 5、Phase 6 保留完整原始清单。

## 4. 关键验收结果与证据位置

| 项目 | 已有实测结果 |
|---|---|
| V4-RH 官方样例 | Icarus / XSim 两模式各 512/512，1059 cycles |
| 10 ns OOC LUT | LUT 14853，FF 24237，DSP 80，BRAM36 4，WNS +0.063 ns |
| 10 ns OOC BASE2 | LUT 15793，FF 24373，DSP 80，BRAM36 4，WNS +0.008 ns |
| 11 ns OOC 回退 | LUT 模式 14838 LUT，WNS +0.393 ns；BASE2 模式 15778 LUT，WNS +0.359 ns |
| 4C 独立中点硬件 | 200 帧 102400 个编码，51200 个分数与参考一致 |

11 ns 资源数据以原始 Phase36 物理报告为准；旧候选 README 的对应资源数字存在抄录差异（为保留原件校验，其内容不改）。上述物理数据均为 xc7a35tcpg236-1 OOC 报告，完整板级部署不属于本次复现。

- 正式四次仿真原始记录：`03_Evidence/phase6/runs/official_*/`。
- 10 ns 关键物理报告：`03_Evidence/phase361_physical/runs/reopen_A_result/`（LUT）、`reopen_F_result/`（BASE2）。
- 11 ns 物理回退：`03_Evidence/phase36_physical/runs/physical/V4-RH_lut_11ns/`、`V4-RH_base2_11ns/`。
- 报告证据汇总：`03_Evidence/phase6/report_evidence/`；原始逐拍/分析数据：`03_Evidence/phase5/`。

## 5. 完整性

`manifest.sha256` 为整个分类包的文件校验清单；`SOURCE_INDEX.csv` 记录每个已搬运文件的来源、原相对路径、字节数和 SHA-256。`03_Evidence/PATH_REDACTIONS.csv` 记录少量早期日志中 Windows 用户目录名称的脱敏，其它计算结果与源码保持原样。

本包仅包含代码及相应实验材料；课程报告、原始 AI 对话记录作为其他提交物另行提供。本次重新分类后的复核记录见 `03_Evidence/pack_review/`。
