> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../README.md)开始。

# 存储与归一化映射消融

最值得保留的是 16×21 分母表和按行列异或分组的权重存储。异或分组明显减少了多读口引起的 RAM 复制，同时需要更多逻辑做数据选择。Q 与输出缓冲共享也有选择器代价。面积判断以对应版本的 Vivado 整核报告为准。

## Vivado 综合网表的存储账

只读解析已有的 `results/<版本>/ooc/synth.dcp` 内的 EDIF，用实例名归类，从顶层递归展开实例次数。B8 使用 `../../../work/nz/fa_verify/physical/sync350/synth.dcp`，核过基准九源、XDC、综合检查点和层级报告的哈希。各版本均核对日志中的实际综合命令，器件为 xc7a35tcpg236-1，OOC 模式，`-flatten_hierarchy none -generic EXP_MODE=1`。

对这些 XC7 网表，RAM32M、RAM64M、RAM32X1D、RAM32X1S 分别按 4、4、2、1 个分布式 RAM LUT 计。脚本将各网表的 LUTRAM、FF 和 DSP 实例汇总值分别与同阶段层级报告的整核行核对。下表是 **Vivado 2025.2 综合后** 的分布式 RAM LUT 数，不含 SRL，尚未布局布线。表中“其余”包含 score、alpha、d0 和 owner。

| 版本 | Q/K/V 与输出重排 | 权重 P | 分母 | PV 部分和 | 阵列 FIFO | 其余 | 总计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| B8、d、d12、d8、d8qp、nr8 | 688 | 704 | 336 | 392 | 204 | 239 | 2563 |
| ps | 688 | 704 | 336 | 196 | 204 | 239 | 2367 |
| ram_shared_xor_flat | 260 | 96 | 16 | 392 | 204 | 239 | 1207 |
| exact325、exact321、exact320 | 264 | 96 | 16 | 392 | 0 | 239 | 1007 |
| eco、eco4、guard4、guard6、rapid | 264 | 96 | 16 | 256 | 0 | 239 | 871 |
| tiny | 260 | 96 | 16 | 256 | 0 | 239 | 867 |

- **B8 → ram_shared_xor_flat** 保持 16 级除法，整核综合 LUT 从 11609 降到 10194，逻辑 LUT 少 59，LUTRAM 少 1356，SRL 不变。FF 从 9180 降到 9155，DSP 均为 73。Q/K/V 和输出合计从 172 个 RAM64M 变成 43 个 RAM64M、21 个 RAM32M 和 2 个 RAM32X1D，少 428。P 从 168 个 RAM32M 加 16 个 RAM32X1D 变成 8 组各 3 个 RAM32M，少 608。分母从 168 个 RAM32X1D 变成 4 个 RAM32M，少 320。
- **B8 → ps** 整核综合 LUT 少 275，FF 多 123。两块部分和存储的 98 个 RAM32M 合成 49 个，少 196 个 LUTRAM。整核逻辑 LUT 的净降幅为 79，其中 online 直属逻辑少 135，未改源码的 sm 多 56，不能把整核降幅全部归因于局部选择器简化。
- **d8 → nr8** 均为 8 级除法，ROM 文件仅换行不同，其余差异在除法器。每个 satdiv 从 699 个逻辑 LUT、370 个 FF 变为 428 个逻辑 LUT、379 个 FF，四份合计少 1084 个逻辑 LUT，多 36 个 FF。整核综合 LUT 少 1400，FF 多 33。扣除四个除法器，online 直属逻辑仍少 314 个逻辑 LUT、2 个 SRL，说明局部单元的变化不足以预测整核结果。
- exact325 对 eco、exact321 对 eco4 两组各自只改变 `direct4.sv` 和 `opt_exp_lane.v`。部分和压缩少了 136 个 LUTRAM，整核 DSP 都从 73 降为 69，但连同数值路径更改，整核综合 LUT 分别从 8686 增为 8693、从 8638 增为 8718。FIFO 一列的 0 只说明 FIFO 未使用 LUTRAM。
- eco4 对 guard4 两版显式设置 EXP_MODE=1。除顶层参数默认值外，差异仅在 `div.sv` 的等分舍入纠偏。四个除法器各增加 8 个逻辑 LUT，整核综合 LUT 从 8718 增到 8750，FF、LUTRAM、DSP 数不变。
- 在 eco、eco4、guard4、guard6、rapid 中，层级报告仅加总顶层直属逻辑、online 直属逻辑、array、sm 和四个 satdiv 会少计 132 个逻辑 LUT、196 个 FF 和 4 个 DSP。EDIF 里 4 个 pv_merge 各含 27 个 LUT、49 个 FF 和 1 个 DSP，另有 8 个 pv_quant 各含 3 个 LUT，恰好对上差额。tiny 的每个 pv_quant 只含 2 个 LUT，合计差额为 124 个 LUT、196 个 FF、4 个 DSP。整核资源应取顶层总量。

[EDIF 汇总与检查点哈希](edif.tsv) · [存储逐项](edif_memories.tsv) · [PV 子模块原语](edif_pv.tsv) · [Vivado 层级报告及差额](vivado_synth.tsv)

## Yosys 的同条件对照

`B8` 取自 `../../common/baseline/fa350`，其余取自 `../results/<版本>/design`。每次按 `synth.f` 的九源顺序读入，定义 SYNTHESIS，显式指定 EXP_MODE=1。用 Yosys 0.33（2584903a060）先展开层次，再将 wave 和 opt_sm 两个不参与组内改动的模块设为黑盒。合并顶层与 online，使顶层固定的控制信号能参与常量传播。保留 satdiv 的模块边界，四份除法器都计入统计。使用 `synth_xilinx -family xc7 -top flash_attention_top -noiopad -noclkbuf -flatten`，接着执行 `check -assert`。

下表只比较这一范围。逻辑 LUT 是 LUT1 至 LUT6 的原语总数，INV、MUXF、CARRY、SRL 单列在明细中。RAM 宏按 RAM32M 和 RAM64M 的实例计数。这里既没有整核的阵列与 Softmax 面积，也没有 Vivado 的 LUT 合并、物理优化、器件约束或时序信息。B8 全保层级的初试另存 raw/B8，由于保留了部分由顶层固定的选择逻辑，只作为前端和层次处理检查。

| 对照方向 | 逻辑 LUT 变化 | 扣除四个除法器后 LUT 变化 | FF 变化 | RAM 宏变化 |
|---|---:|---:|---:|---:|
| B8 → ram_kv（Q 减半并复用 K/V） | −167 | −167 | +4 | −64 |
| ram_kv → ram_kv_fold（输出缓冲折半） | +28 | +28 | −1 | −21 |
| ram_kv_fold → ram_shared（输出复用 Q） | +134 | +134 | −10 | −22 |
| B8 → ram_xor（权重异或分组） | +357 | +357 | 0 | −152 |
| B8 → ram_flat（分母 2×168 改 16×21） | −957 | −945 | −337 | +4 |
| B8 → ram_shared_xor_flat（三项联合实测） | −601 | −589 | −344 | −255 |
| B8 → ps（分拍读合并后的部分和） | −43 | −31 | +1 | −49 |
| d8 → nr8（8 级非恢复除法） | −1071 | +45 | +28 | 0 |
| ecoCtrl → eco（在双字读 V 结构上联合调整） | −612 | −612 | −343 | −355 |
| ecoSplit → eco（输出复用 Q） | +129 | +129 | −10 | −22 |

Yosys 把原分母表映射到 FF 和选择逻辑，改排后增加 4 个 RAM32M。Vivado 在旧组织下已使用 RAM32X1D，因此改排后 LUTRAM 总量反而减少。两套工具看到的资源转移方向不同。权重 P 在 Yosys 中由 176 个 RAM32M 降到 24 个，读写都需要异或选路，单项增加的 357 个逻辑 LUT 不能忽略。

同一份 16 级 `div.sv` 在不同上下文中经 ABC 映射为每个除法器 1022 或 1025 个 LUT。表中第三列直接读顶层直属计数以排除这个波动。三项联合实测比各自单独的 LUT 差值相加多 4 个，量级小于上述波动，不宜据此断言存在显著的逻辑开销交互。ps 同时改变了读出调度和使用的部分和位宽，原来两块各 49 个 RAM32M 压为一块 49 个，收益适用于这一密集调度。

ecoCtrl 的 V 使用 128 个 RAM64M，Q、K 与输出各使用 43 个 RAM64M。eco 把这些访问放到 3 组各 22 个 RAM32M，合计少 191 个宏。P 从 192 个 RAM32M 降到 24 个，分母增加 4 个 RAM32M。与 B8 组比较时，V 和 P 的端口需求已经变化，不能照搬前一组的绝对节省量。

为隔离归一化，另以 `satdiv` 为顶层单独映射，结果标为 `satdiv_only`。同为 8 级，ecoPlain 和 eco 分别使用 984 与 746 个 LUT、348 与 356 个 FF、135 与 109 个 CARRY4。4 级的 wide320 和 rapid 只改变除法器残数宽度，22 位缩为 21 位后单元从 751 降到 738 个 LUT、196 降到 192 个 FF，CARRY4 均为 109。这组映射只回答单元开销，数值适用范围和时钟裕量要分别验证。

[原语总数](resources.tsv) · [配对差值](changes.tsv) · [按存储名统计](memories.tsv) · [单个除法器](dividers.tsv)

## 复核入口

在本目录运行。需要 Python 3、GNU time、zstd，以及同版本的 yosys 和 yosys-abc。脚本优先使用本机项目中的 `../../../fpga/.local/tools/usr/bin/yosys`，也可用环境变量 `YOSYS` 指定二进制路径。每项只用一个逻辑 CPU，默认 CPU 28，可用环境变量 CPU 指定。启动综合前要求 MemAvailable 至少 5 GiB，进程 nice 至少 12。原始脚本、工具与源文件 SHA-256、运行信息、日志、统计 JSON 和分布式 RAM 实例清单均在相应的 `cases/<版本>/` 下。

```bash
# 核查已有数据并重建所有 TSV，不运行 Vivado
python3 -B report.py

# 在子目录独立重跑，原始数据保持不变
export MAP_RUN=replay
python3 -B run.py
python3 -B run.py ecoCtrl eco ecoSplit
python3 -B run.py unit/rapid unit/wide320 unit/guard6 unit/ecoPlain unit/eco unit/d8 unit/nr8 unit/B8
python3 -B report.py
```

首次运行的 `run.py` 默认覆盖 B8、六种 ram_*、ps、d8、nr8。`unit/` 前缀表示读入九源并展开后仅综合 satdiv。重跑时相同输入、脚本和二进制的已完成项会复用，另换空目录可强制复算。指定 `full_hierarchy` 可重跑初试。报告脚本只纳入已完成的对照和当前可见的配套综合检查点。原始证据完整性、版次和对照集合可分别查每个 `run.json`、`edif.tsv` 与 `resources.tsv`。
