> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../README.md)开始。

# 02　数值计算、Exp 与定点量化

[研究成果](研究成果.md)汇总硬件题 1 和硬件题 2 定点部分。按独立任务书在 sync350 上比较七个版本。建议保留冻结 BASE2 作兼容基准，优先复核 Curve10 及节省 4 个 DSP 的联合版。

## 最小检查

在芯片项目根执行一条命令即可。脚本会自动载入 fpga/env.sh，所有写入都在新临时目录。首行打印结果路径，末行应为 `PASS check` 和该路径。

```bash
bash FlashAttention_Independent/02_数值计算/replay.sh
```

也可在任意目录用绝对路径执行 `bash ./FlashAttention_Independent/02_数值计算/replay.sh`。默认只读核查已有结果，重新计算两类数学指标，逐拍重建预期总线并与原始记录及读回字比较，解析现有物理报告和检查点摘要。每个版本需有 1,200 公开帧和 32 个额外压力帧，合计 630,784 字零错。曲率版有两套重叠台架，只计一个版本。检查成功表示数据、报告及来源一致。物理结果以 `physical.csv` 的阶段、裕量和 `status` 为准，综合、时序不满足和时序通过分开。

## 从空目录重建

以下命令按需求选一条。第二个参数可省略，省略时自动 `mktemp -d`。手动指定时必须为空或尚不存在。请在本专题或新临时目录构建，勿指向冻结包、原工程或现有结果。重建过程会重新生成输入、表、九源候选树、模型期望、日志和统计，不读取本专题已存的 `results/` 或 `audit/` 作为计算输入。

```bash
cd ./
S=FlashAttention_Independent/02_数值计算/replay.sh
bash "$S" quick "$(mktemp -d)"
bash "$S" rtl   "$(mktemp -d)"
bash "$S" full  "$(mktemp -d)"
```

|模式|实际范围|新增工具|
|---|---|---|
|`check`，默认|校验教师原件与冻结包、数值结果、本次 7 套整机和协议日志、强反例读回、实现报告与 DCP 哈希|Bash、GNU coreutils、Python 3.12.3、NumPy 2.5.5|
|`quick`|137 组位宽扫描、全量数学模型、三种 Exp 完整单元和背压、定点三档单元、故障注入及 8 帧边界。三种 Exp 各做前 8 帧公开加 2 帧压力。Curve10、u10、联合另跑短协议，后两者各验全 32 帧压力。七版本均验不等尾反例|再需 Icarus Verilog / vvp 12.0|
|`rtl`|同一数值重建及全部单元，七套各 1,200+32 帧，五套新核另做 122 完成和 86 中断，36 次等尾原台及不等尾反例。另含定点中间值检查和单元映射|再需 Yosys 0.33|
|`full`|在新目录顺序做全量 RTL 与映射，另做 Curve10、u10、联合的 Vivado OOC 全流程及 LUT 仅综合。BASE2 的物理对照读取同约束历史档案|再需 Vivado 2025.2 build 6299465、xc7a35tcpg236-1 器件支持，运行前确认磁盘、内存和其他 Vivado 任务|


每次重建保留 `replay.log`、`numeric/`、`exp/`、`fixed/` 及验收表。输出根下的 `metrics.csv` 含七版本公开、去重、教师、压力四种口径，`rtl.csv` 的总线拍数含协议重跑，`unequal.csv` 为不等尾强反例。只有 `check/full` 产生 `physical.csv`。本目录归档以各分项下的 `results/` 为结果根。按分项重跑或只做样例可用下列入口。

```bash
cd ./
source fpga/env.sh
cd FlashAttention_Independent
python3 -B common/tools/verify.py
bash common/tools/replay.sh sample
python3 -B common/golden/reference.py
cd 02_数值计算
W=$(mktemp -d)
python3 -B numeric/run.py --out "$W/numeric"
bash exp/reproduce.sh "$W/exp" rtl
bash fixed/replay.sh "$W/fixed" "$W/numeric" "$W/exp/design/rtl/opt_exp_lane.v" rtl
python3 -B review.py rtl "$W/numeric" "$W/exp" "$W/fixed" "$W"
```

公共参考可加 `--csv 新文件.csv` 保存分组对照。若只验 Curve10 教师样例，按上段进入本专题并载入环境后执行 `bash ../common/tools/course.sh exp/results/design exp/results/sample_curve10 base2`。这里 `base2` 是公共脚本选择 **EXP_MODE=1** 的参数名。冻结、u5、u10、u14 的 1 为 BASE2，Curve10 及联合目录的 1 为新指数。默认 0 对应简单 LUT。原样例与新模型期望不可混用。

## 代码与证据

|入口|内容|
|---|---|
|[数值推导](numeric/analysis.md) · [模型](numeric/model.py) · [入口](numeric/run.py)|[逐级位宽](numeric/results/widths.csv)、指数与合并消融、位宽扫描、[分组和位置](numeric/results/metrics.csv)、[压力 ID](numeric/results/stress_inputs.csv)|
|[Exp 实验](exp/analysis.md) · [生成器](exp/prepare.py) · [系数](exp/results/coefficients.csv)|[Curve10 九源](exp/results/design/synth.f)、差异、[单元台](exp/unit.sv)、[整核](exp/results/internal/)、[反例](exp/results/unequal/)、实现|
|[定点实验](fixed/analysis.md) · [变体构建](fixed/build.py) · [定点模型](fixed/model.py)|[部分和 RTL](fixed/direct4.sv)、[单元台](fixed/unit.sv)、[变字与退化](fixed/results/model/paired.csv)、[u10](fixed/results/u10/)、[联合版](fixed/results/curve10_u10/)|
|[共用仿真](sim/check.py) · [总入口](replay.sh) · [独立复核](review.py)|[复核总线及读回](audit/rtl.csv)、[反例全版本](audit/unequal.csv)、[物理报告汇总](audit/physical.csv)、来源校验、[实跑日志](audit/)|

`numeric/results/*.u16be` 是无头大端 16 位原码，QKV 形状为 `(帧,3,16,32)`，输出为 `(帧,16,32)`。算术前提升至 int64。结果表和 `frames.csv` 均从零开始编号，数值压力 0…31 对应增强台 1200…1231。各台分片的 `bus.log.gz` 为无损压缩记录，`actual.u16be` 是实际读回，`sim.log` 保留完成和复位记录。日志中的临时运行路径只供追溯。重新构建请使用上述入口。
