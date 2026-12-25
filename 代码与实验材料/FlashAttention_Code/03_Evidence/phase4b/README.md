# FlashAttention Phase 4B 复核包

本目录是阶段 4B 的独立复核包：E4M3FN 输入、精确宽累加、分级移位点积、4×4 独立 QK 阵列；E5M2 仅做软件数值对照；8×8 做强制功能验证并尝试一次默认物理实现；旧接口软件桥接检查；Phase 4A 勘误与单元表重建。范围止于 4B，不包含 4C、FP8 PV、在线中心/压缩/在线存储调度或整机 RTL 集成。

## 目录结构

- `handoff/`：原交接包只读副本（含 `SHA256SUMS`、原型和 4A 原反馈包），文件未改动。
- `model/`：独立 NumPy/Float64 参考模型与 E4M3FN/E5M2 编解码模型。
- `rtl/`：正式 RTL（`fp8.v`、`tile.v`、`synth4b_tops.v`、`dot32_4a.v`）及 `CHANGES.md`（来源、改动和哈希）。
- `tb/`：Icarus/XSim 测试平台源码。
- `scripts/`：软件矩阵、仿真驱动、组合回归、Vivado 流程、负向变异、桥接、图表数据与复验脚本。
- `constraints/phase4b_ooc.xdc`：统一 OOC 约束。
- `results/`：官方式结果数组与 3000 行 `matrix.csv`（本包原始产物）。
- `reports/`：`review.md`（总复核）、`errata4a.md`、`rtl4a.csv`、`freeze.json`、`summary.csv`、`rtl.csv`、`synth.csv`、`bridge.csv`、`failures.md`、`limitations.md` 及原始结构化统计。
- `figures/`：四组 CSV 数据、SVG/PNG 和 `rebuild_figures.py`。
- `runs/`：各工具原始日志、仿真原始输出/波形、Vivado 报告、失败尝试与 `clean_reverify/` 独立复验记录。
- `manifest.sha256`：除自身外全部文件的 SHA-256（相对 POSIX 路径）。

## 实际环境与依赖

本包在原工作环境记录并验证：

- Windows 10/11 x64，PowerShell 5+；
- Python 3.13.16，NumPy 2.5.4（官方 checker 与软件矩阵只需 NumPy）；matplotlib 3.11.2 仅用于 `-Action figures` 重画图；
- WSL Ubuntu，Icarus Verilog 12.0（`iverilog -g2012`、`vvp`，经 `wsl.exe` 调用）；
- Vivado / XSim 2018.1（批处理 `vivado.bat -mode batch`，`xvlog`/`xelab`/`xsim`，器件 `xc7a35tcpg236-1`；默认工具目录 `D:/Xilinx/Vivado/2018.1/bin`，可用 `FA4B_VIVADO_BIN` 覆盖；临时构建根默认 `C:/fa4b_work`，可用 `FA4B_WORK_ROOT` 覆盖）。

Python 依赖只有 NumPy；本机未安装 `ml_dtypes`，本包模型/检查不需要它。Icarus 与 Vivado 只在对应动作需要；`check`/`software` 不依赖它们。脚本内路径均相对本目录（或通过上述环境变量配置工具/临时目录），含空格路径请按 PowerShell 习惯加引号；所有 Python 入口使用 `-X utf8` 以正确读取中文交接文件。

## 入口与预计耗时

在 PowerShell 中进入解压后的包根目录（或任意目录调用脚本绝对路径）：

```powershell
.\run.ps1 -Action check
```

默认动作 `check` 校验 `manifest.sha256` 并运行官方检查器：

```powershell
python -X utf8 handoff/qa4b/check.py results
```

预期输出包括 `handoff hashes PASS`、`exact arrays PASS 10`、`3000 paired metrics PASS`。官方 checker 只核 NumPy 结果数组与矩阵；仿真日志、波形、Vivado 综合/布局布线需结合 `reports/rtl.csv`、`reports/synth.csv` 与 `runs/` 审查。

| 动作 | 作用 | 预计耗时（本机实测/估计） | 依赖 |
|---|---|---|---|
| `check`（默认） | 校验 manifest（若存在）+ 官方 checker | 2–5 秒 | Python/NumPy |
| `software` | 重建 15 配置×200 例软件矩阵 `results/matrix.csv` + checker | 15–60 秒 | Python/NumPy |
| `icarus` | `enc8` 65536 穷举+200 例序列、`dot0/1/2` 穷举/随机/NaN/数据集回读/映像、`tile4/8` 数据集、定向控制、checker | 1–3 分钟 | WSL Icarus |
| `xsim` | 全套 Icarus+XSim 组合回归（5 模块×5 样本×2 模式×2 节拍，共 100 逻辑测试/200 次运行），重写 `reports/xsim_combos.*` | 10–20 分钟 | WSL Icarus + Vivado/XSim 2018.1 |
| `xsim-quick` | `dot1/tile4` × `sample/fresh_near_00` × `direct/mid` × pace0 子集（16 次运行、8 个比较），会重写组合报告 | 1–2 分钟 | WSL Icarus + XSim |
| `vivado -Target <t>` | 单个目标 OOC 综合+布局布线（P0 `enc8/dot1/tile4`，P1 `dot0/dot2/dot_ref/dot_qkv0`，P2 `tile8`）；`-Tile8Full` 或 `-Target tile8_full` 做一次默认完整实现；`-Force` 强制重跑 | 每目标约 4–5 分钟；`tile8` 综合约 3.5 分钟、完整实现约 8–13 分钟 | Vivado 2018.1 |
| `reverify` / `all` | 独立复验：manifest（若有）→软件矩阵→Icarus `enc8` 全码与 200 例→Icarus `dot/tile` 定向控制→`dot1/tile4` 的 Icarus+XSim 组合子集→官方 checker；日志写入 `runs/clean_reverify/`，组合子集报告另存并恢复原完整 `reports/xsim_combos.*` | 2–4 分钟 | Python/NumPy + WSL Icarus + XSim |
| `mutation` | 两个隔离负向变异（量化 tie、阵列通道顺序），断言在预期位置报错后恢复正式 RTL，不用于综合 | 约 1 分钟 | WSL Icarus |
| `figures` | 由 `results/` 与 `reports/synth.csv` 生成四组图表 CSV/SVG/PNG | 10–20 秒 | Python/NumPy/matplotlib |

退出码：`0` 表示所请求步骤全部通过；非零表示构建、仿真、比对或 checker 失败（PowerShell 捕获外部命令非零后以 1 退出）。Vivado 脚本对真实时序失败行返回非零并保留 `TIMING_FAIL` 证据，对仅综合的 `SYNTH_ONLY` 单独标注。

## 分项直接调用（可选）

所有脚本按自身位置定位包根目录，修改当前目录不会改变根路径：

```powershell
python -X utf8 scripts/matrix4b.py full
python -X utf8 scripts/phase4b/enc_driver.py
python -X utf8 scripts/phase4b/dot_driver.py --phase all
python -X utf8 scripts/phase4b/tile_driver.py --n 4
python -X utf8 scripts/phase4b/tile_driver.py --n 8
python -X utf8 scripts/phase4b/ctrl_driver.py
python -X utf8 scripts/phase4b/combo_driver.py --sims icarus,xsim --modules dot1,tile4 --samples sample,fresh_near_00 --modes direct,mid --paces 0
python -X utf8 scripts/phase4b/vivado4b.py --only tile4 --workers 1 --force
python -X utf8 scripts/phase4b/vivado4b.py --only tile8 --workers 1 --force   # 仅综合
python -X utf8 scripts/phase4b/mutation_test.py
python -X utf8 scripts/phase4b/reverify_checks.py
python -X utf8 handoff/qa4b/check.py results
```

`reverify_checks.py` 会在当前树内重建并写 `runs/clean_reverify/`（含重建前后 SHA-256 与步骤日志）；建议在重新解压的独立目录运行，以明确区分“重建结果”与“本包原始保留产物”。若源文件变更，请对受影响项重跑并重新生成 `manifest.sha256`。

## 本包保留的关键证据

- `reports/review.md`：4A 勘误、两个精度反例、三个点积模式差异、4×4 是否真正 100 MHz、8×8 停止位置、仿真覆盖、旧接口不兼容与未解决事项。
- `reports/synth.csv` / `runs/vivado/`：每个目标的源清单/哈希、XDC、原始综合/布局布线日志、资源/时序/DRC/布线完成度与关键路径；`tile8` 仅综合与默认完整实现分开记录。
- `runs/icarus/`、`runs/xsim/`：原始日志、原始输出与关键 `.wdb` 波形；失败尝试目录原样保留（见 `reports/failures.md`）。
- `reports/rtl.csv`：由原始日志汇总的 233 条仿真/检查记录（含 2 条预期失败的负向变异）。
- `reports/bridge.csv`：旧 37-bit UQ21.16 Softmax 接口软件桥接统计与兼容性限制。
- `figures/`：四组图的数据 CSV、SVG/PNG 及重建脚本。

所有结果来自本机实际运行；真实失败与限制见 `reports/failures.md`、`reports/limitations.md`，未用模型输出反推 RTL 结果，也未重写原始输出或摘要来掩盖失败。
