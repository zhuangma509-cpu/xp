> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../README.md)开始。

# 五个独立顶层的物理证据

**用相同器件和边界预算测每个模块。** 各顶层的资源包含其内部实例。例如单路 QK 的 217 LUT 已经含两个转换器和一份点积器。相加会重复计数。资源为 Vivado 2025.2 build 6299465、xc7a35tcpg236-1、OOC 布线后物理优化重开的数值。

|独立顶层|LUT 总数|其中 LUTRAM / SRL|FF|DSP / BRAM|可布网完成|WNS / WHS / WPWS，ns|XDCH-2|
|---|---:|---:|---:|---:|---:|---:|---:|
|fp8_quant|39|0 / 0|29|0 / 0|58 / 58|+8.432 / +0.229 / +6.500|29|
|fp8_mul|115|0 / 0|55|0 / 0|96 / 96|+7.433 / +0.231 / +6.500|58|
|fp8_dot|161|0 / 0|128|0 / 0|212 / 212|+8.079 / +0.142 / +6.500|82|
|fp8_qk|217|0 / 0|208|0 / 0|352 / 352|+8.689 / +0.140 / +6.500|99|
|fp8_qk8|10,853|0 / 168|8,494|0 / 0|14,854 / 14,854|+5.186 / +0.027 / +6.020|585|

重开五项的 TNS、THS、TPWS 均为 0，每项 1 条 DRC 警告 CFGBVS-1，未设置板级配置电压与 CFGBVS。表中每个顶层各自使用单时钟 14.000 ns、所有非时钟输入和所有输出 min/max 分别 2.000 ns、BUFGCTRL_X0Y16、无例外、保留层次、默认指令、最多 4 线程。XDCH-2 是单独的实现方法学提醒，同口 min/max 相同来自比较约束。各阶段时序、端点数、资源分解、最紧路径和布线状态见[标量 CSV](evidence/phases.csv)、[阵列 CSV](evidence/array.csv)。

## 真实阵列中资源花在哪里

- 复核日志与归档里的 `reopen/primitives.tsv` 给出映射。按物理位置与 BEL 对应的 LUT 字母去重，12,457 个逻辑 LUT 原语共占 10,685 个物理 LUT，其中 1,772 对共址。306 个 SRL16E 原语共占 168 个物理 LUT，其中 138 对共址。两项合计 10,853，占器件 20,800 个 LUT 的 52.18%。8,494 个 FDRE 来自数据和流水控制，另有 768 个 CARRY4。检查了 8 个 Q 转换器、8 个 K 转换器和 64 个点积层次，未强加 DSP 映射指令。4×4 尾数乘法和宽整数累加映射到逻辑及进位链。LUT、FF 和阶段寄存器有实际代价。直接用 64×161 LUT 估算会忽略量化、错位、收集以及综合器对常量和标签的裁剪。
- 历史 sync350 同阶段层次表 中 `wave` 为 1,844 LUT、3,118 FF、64 DSP，整个主核 11,067 LUT、9,180 FF、73 DSP。此处独立 QK 子阵列已经接近历史整核的 LUT 规模。历史层次含 QK/PV 共享和队列，新顶层包含量化和行收集，只接入 QK。两者边界有别，不能把相减的数字当作完整替换的节省或拟合结果。是否压低成本要另测无符号窄通路、先量化再缓存、PV 复用与调度。
- 阵列综合、优化时 11,158 LUT、8,494 FF，布局降到 10,853 LUT。布局阶段 WHS −0.051 ns、THS −0.054 ns，有两个保持端点违例，最紧的是第 7 行第 5 列乘法器的 NaN 流水。布线修复后，布线、物理优化和重开均为 WHS +0.027 ns，最紧保持路径从第 5 路纵向第 8 级寄存器到 PE(3,5) 的移距寄存器。建立最紧从 rst_n 到第 1 条反对角线的控制寄存器复位端。14 ns 仅为本次约束，没有扫描 Fmax。
- [脚本](check.py)核对相同源码、有效约束、主时钟、接口位数、无时序例外、12 项 check_timing、最大最小路径与摘要一致、全部可布网、DRC、重开前后资源时序、打包和功能网表摘要。大接口中 Vivado 用 `_xlnx_shared_i0/i1` 保存端口集合，脚本先展开再按完整表达式匹配。没有把报告中的原语个数直接当作 LUT 占用。
- **覆盖限制。** 只测 OOC。Route 35-198 提示未为接口定义 HD.PARTPIN_LOCS，边界部分布线没有真实端点位置，端口到内部寄存器的精度受限。阵列日志对同类信息达到 100 次后限显。DRC 23-814 标明 OOC 可能略过部分连接检查。原始日志还保留 Constraints 18-8777（分割 tile 的文件不全）和量化器 Synth 8-3936（raw 高位被裁掉，最高位作为隐藏位、索引另有寄存器）。没有向前推断封装引脚、SRAM、实际电压、SDF 动态时序、功耗或板级时钟。无时延网表的定向测试详见[设计说明](../design/README.md)。

## 怎么复核

从项目根加载工具。前两组命令只读归档，第三组可对五个模块串行重建。大任务前看磁盘、内存与当前 Vivado 任务，尽量错峰。原始运行中阵列启动时已等到前一个 Vivado 退出，运行期间另有独立任务开始，二者工作目录隔离。临时绝对路径只用于定位当次记录。

```bash
source fpga/env.sh
cd FlashAttention_Independent/03_浮点硬件
set -o pipefail
python3 -B physical/check.py | cmp - physical/evidence/phases.csv
python3 -B physical/check.py --array | cmp - physical/evidence/array.csv
sha256sum -c physical/evidence/source.sha256
sha256sum -c physical/evidence/array_source.sha256

tar -xOzf physical/evidence/fp8_qk8.tar.gz reopen/route_status.rpt
tar -xOzf physical/evidence/fp8_qk8.tar.gz reopen/route_timing.rpt | sed -n '135,150p'

df -h /tmp
free -h
ps -eo comm,etime,rss --sort=-rss | sed -n '1,15p'
bash physical/run.sh
bash physical/run_array.sh
```

`run.sh` 也接受一个或多个标量模块名。重建打印的每个工作目录保留原始结果，分别以 `python3 -B physical/check.py "$WORK"` 或 `python3 -B physical/check.py "$ARRAY_WORK" --array` 复核。仅跑某个标量时追加 `--tops fp8_dot` 等。功能台可在 [设计脚本](../design/README.md) 中将 `physical/evidence` 换成对应新目录。

[OOC Tcl](ooc.tcl) 改编自 [fa350 的实现入口](../../common/baseline/fa350/vivado/ooc.tcl)，沿用六个阶段及检查点重开顺序。输入源改为本专题四文件清单，取消主核专有的 EXP_MODE 和 402 位接口检查，改验各顶层实际 I/O 位数。阵列脚本在新目录中只替换清单和 I/O 数，生成的 `array.tcl` 随压缩包保存。[设计约束](design.xdc) 沿用 fa350 原件 的全部五条有效命令，脚本逐行核对。五个顶层均无 DSP，不调用主核 64 个 DSPA/B 脚和级联专用检查。导出仅含功能网表。

每个归档保留六个阶段的原始报告、运行主机资源快照、Vivado 日志、重开后有效 XDC、原语表、功能网表及最终 DCP。为节省空间，归档对综合与中间布线 DCP 只保留摘要，完整 DCP 可在重建时获取。SHA 校验聚焦源文件、所存网表与检查点，不要求重新生成带时间戳的检查点和归档逐字节相同。
