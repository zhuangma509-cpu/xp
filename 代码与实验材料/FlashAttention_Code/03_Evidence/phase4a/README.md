# FlashAttention 阶段 4A｜定点量化敏感性与硬件验证

本包只完成阶段 4A：在冻结基线 V4-RH 上对 46 种量化配置 ×2 种 Exp 实现 ×152 个输入例做精确整数软件实验，并对量化器、32 项串行窄点积、量化器接原 V4-RH 核心的联合路径、以及 8 个微模块 OOC 综合/布线做真实 RTL 与 Vivado 验证。**未进入 4B（FP8）或 4C（K 自适应压缩），未改正式 100 MHz 基线，也未做新的整机物理实现。**

## 一眼结果

- 46×2×152 = **13984** 行全矩阵由精确整数模型生成，`qa4a/check4a.py .` 独立验收通过；另有 **1196 组**逐元素标量对照（46×2×13 例）全部通过，首次偏差无。
- 输入量化最敏感的是 **K**，但只在全量聚合上成立：dev/medium/block/near/sample 为 K 最差，legacy/small/rare 反而是 V 最差，wide 上 Q/K 几乎无量化误差而 V 主导；逐 case 配对胜者也随位宽和分布变化。总览和反例见 `reports/review.md`。
- 同样 8 bit 载荷下，Q/K/V 三处各分配的 `MIX444` 在冻结 6 个新 dev 分布上最优（dev 等权 MAE 0.0239368 E0 / 0.0238979 E1），保留集 48 例仍是 `MIX444` 最优（0.0230397 E0 / 0.0230174 E1），没有按 holdout 重选。
- 两种 Exp：LUT 在 d>8 后严格为 0，BASE2 有尾码，152 例中 BASE2 赢 105 例、平 47 例、LUT 赢 0 例；但 RTL 面积代价明显（Phase 3.6.1 整机报告 LUT 14853→15793，本包仅导入引用，不重跑）。
- 饱和主要出现在 RANGE 类输入格式（>32000 次源码饱和）与 `GUARD_U11/U10/D4/D3`；LUT 的 P 遇到大差值时指数下溢到 0，导致 `GUARD_D4` 全等 0 例外，模型显式报错而不是把 0 替换成 1。
- 窄点积 W16/W12/W10 用 1 个 DSP，W8 因目标 DSP 切片宽度映射为 0 DSP、111 LUT；微模块时序全部 PASS，但这是独立微模块证据，不等价于整机 WNS，也没有 ×64 面积或功耗结论。

## 目录与源码依赖

- `qa4a/`：交接的 11 个冻结文件，内容未改。任何新检查另存于 `runs/phase4a/` 与 `reports/`，不要在交付包中运行 `qa4a/freeze.py`（会重新生成并覆盖冻结材料）。
- `model/phase4a/model4a.py`：精确整数模型（Python int / NumPy int64，模型内部不用 float）。同时保留 `model/phase2` 与 `model/phase3` 的冻结 Golden/参考模型。
- `rtl/phase4a/quantizer4a.py` 对应的 Verilog 文件为 `rtl/phase4a/quantizer4a.v`、`rtl/phase4a/dot32_4a.v`、`rtl/phase4a/synth4a_tops.v`；原 V4-RH 正式 RTL 在 `rtl/phase2|phase3|phase35|phase36`，未修改。
- `verification/phase4a/`：量化器、点积、阶段 1 量化器、工具冒烟 TB；`verification/phase35|36` 为原冻结 TB。
- `official/`、`manifests/`：官方原件、ROM、Golden、V4-H/V4-R/V4-RH 清单；`constraints/phase4a_ooc.template.xdc` 为实际综合约束模板，每次运行的 `run.tcl`/`design.xdc` 在 `runs/phase4a/synth/<配置>/`。
- `scripts/phase4a/fa4a.py`：统一复现入口；其余 `scripts/phase4a/*.py` 为模型/实验/RTL/综合/绘图/汇总/打包实现；`scripts/` 根目录保留前阶段冻结脚本与入口，便于追溯。
- `reports/`：主结果表、`review.md`、`failures.md`、冻结记录、标量检查等。
- `figures/`：五组图的 SVG+PNG、输入 CSV 与 `plot4a.py` 重建脚本。
- `runs/phase4a/`：各步真实日志、原始输入/输出、OOC 报告、错误/负向变异现场、`runs/phase4a/recheck/` 新路径复验日志；`runs/shared/` 为冻结共用输入导出。

## 环境与工具

实际验证环境（命令日志中逐次记录）：

- Python 3.13.16、NumPy 2.5.4、matplotlib 3.11.2。
- WSL：Icarus Verilog 12.0（`iverilog -V`）、Yosys 0.33。
- XSim：Vivado Simulator 2018.1（`xvlog/xelab/xsim`）。
- Vivado 2018.1 默认路径 `D:/Xilinx/Vivado/2018.1/bin`（可用环境或脚本参数覆盖），器件 `xc7a35tcpg236-1`。
- Git Bash / Windows 或等价 shell；综合脚本使用 `C:/fa4a_syn4a` 短工作目录，RTL 联合编译使用 `C:/fa4a_work`；包本身不依赖固定工作区路径。

seed 固定为 **20261222**；冻结 V4-RH build_id 为 **p36-joint-590ef4d17082**；Dev 冻结文件 SHA-256 为 `af707889b785b16b7363b7fa8290b527b1722f13c5ed7c54f32834b48f524409`。

## 从零与单项命令

统一入口为 `scripts/phase4a/fa4a.py`，所有子命令写日志到 `runs/phase4a/cli_logs/`（或 `--log-dir`），记录 seed、build_id、工具版本、参数、退出码、耗时、子步骤与日志路径。常用：

```bash
python scripts/phase4a/fa4a.py env
python scripts/phase4a/fa4a.py quick
python scripts/phase4a/fa4a.py baseline
python scripts/phase4a/fa4a.py full
python scripts/phase4a/fa4a.py check
python scripts/phase4a/fa4a.py scalar
python scripts/phase4a/fa4a.py exp
python scripts/phase4a/fa4a.py summary --which all
python scripts/phase4a/fa4a.py rtl quantizer
python scripts/phase4a/fa4a.py rtl dot
python scripts/phase4a/fa4a.py rtl joint --workers 6
python scripts/phase4a/fa4a.py rtl all
python scripts/phase4a/fa4a.py synth
python scripts/phase4a/fa4a.py figs
python scripts/phase4a/fa4a.py single --exp 0 --config Q6 --case new_medium_04 --row 11 --col 18 --detail
python scripts/phase4a/fa4a.py --log-dir runs/phase4a/recheck --named reverify
python scripts/phase4a/fa4a.py pack --out <包根外路径>/xxx.zip
python scripts/phase4a/fa4a.py review --zip <zip路径>
```

说明：

- `quick` 只核对冻结哈希、运行官方验收器并检查报告行数，不重算矩阵。
- `full` 用冻结模型与冻结 qa4a 重建 13984 行矩阵并运行验收器，输出与 `reports/outputs.npy`、`matrix4a.csv` 一致。会覆盖这两个输出和 `runs/phase4a/full/full_meta.json` 的时间戳，但内容值确定性一致；正常使用不要改动模型/导出一致性。
- `dev` 是显式子命令，会重写 `reports/dev_freeze.json`；默认任何命令都不会调用它或 `qa4a/freeze.py`。
- `single` 输出指定元素在指定配置与 REF 下的中间量、O64 值、饱和分解、首个分歧阶段与复现命令。`worst_cases.csv` 中的每条都带可直接运行的复现命令。
- `rtl quantizer|dot|joint` 可加 `--only` 单项重跑；`joint --profile` 过滤；`synth` 支持 `--only/--force/--report-only`，其中 `--report-only` 仅从已有 OOC 报告重置汇总，不重跑 Vivado。
- `pack` 先写 `manifest.sha256`（除清单自身外的全部交付文件），再按相对路径打包 zip；`review` 校验清单哈希、全部相对路径、禁止项、zip 无重复条目与归档内哈希。
- `reverify` 是候选包在新短路径解压后的官方复验序列：全量软件矩阵 + 官方验收器 + 一次量化器单元 `input_qkv8_4_rne` + 一次窄点积 `QKV0` + 一次 `MIX660 sample exp0` XSim 联合 + 一次 `K6 edge_k_lsb exp1` Icarus 联合。真实日志在 `runs/phase4a/recheck/`。

## 格式约定

- 输入 Q/K/V：16×32 个 UQ8.8 码（0..65535），ROM 为 `rtl/phase2/rom_lut.hex` 与 `rom_base2.hex`。
- 所有量化遵循任务书唯一语义：非负、`f0→fb` 右移 DROP 位，RNE 或 floor，先保留进位判饱和再窄化，回填为零扩展后左移；饱和到目标全 1 码。
- 输出张量 `outputs.npy` 为 uint16、C 序、形状 `[2,46,152,16,32]`，轴顺序 `exp∈{0=LUT,1=BASE2}, config, case, row, col`。
- `matrix4a.csv` 每行对应一个 `(exp, config, case)`，主键列 `(exp, config, case)`；`rtl4a.csv` 每行有 `section`（quantizer_unit/dot_unit/joint_normal/joint_stress）及 `sim,case,config,exp,profile`；联合仿真唯一键与 `qa4a/integration.csv` 的 102 条一一对应。
- `synth4a.csv` 中微模块资源/时序字段来自 Vivado 2018.1 OOC 报告；量化器行标为 synthesis-only，无布线；点积行包含 place/route。
- 负向软件例外（UQ8.4 输入 `x=65535`、`GUARD_D4` 全等分数矩阵）单独保存在 `runs/phase4a/negatives/`，不混入 13984 行矩阵。
- 所有文本报告、CSV、脚本、图数据使用相对路径；只有原始工具日志可能保留本机工作区/工具路径。

## 复验与包完整性

本包通过 `manifest.sha256` 固定全部交付文件（清单自身除外）。复验流程与结果见 `reports/review.md` 与 `docs/reproducibility.md`：

1. 候选包解压到全新短 ASCII 路径，先校验 `manifest.sha256`。
2. 清空包内临时编译目录（`runs/phase4a/joint/_compile`、`xsim.dir`、`.pb/.jou/.vvp` 等本就不在包内），运行 `fa4a.py --log-dir runs/phase4a/recheck --named reverify`。
3. 将真实复验日志带回后重建 `manifest.sha256` 并重新打最终包；复验后未再改任何受测源码/数据。

## 局限与未决

详见 `docs/limitations.md`。要点：本阶段只做到 4A；联合 RTL 只把输入 Q/K/V 的真实量化器接到未修改的 V4-RH 核心，**没有**把 P/A/U/D 窄化集成进完整芯片，也没有改 SRAM 带宽、位宽或缓存；量化器综合为 synthesis-only；独立点积是微模块，不是 ×64 整机资源/WNS；Exp 的 `d>8 强制零` 对照仅软件、不属硬件；`edge_k_lsb` 的 K 列最小值平移对照仅实验控制；Phase 3.6.1 A/F 报告仅导入引用（`source_phase=phase3.6.1`），未做新的整机物理实现；未上板、未做 bitstream、功耗或 Fmax 实测。未决项：FP8 需要按站点/分块的指数缩放与范围格式设计，不能直接用统一 E4M3/E5M2 覆盖 S/U 动态范围，留待 4B 研究；下一步不在此包展开。
