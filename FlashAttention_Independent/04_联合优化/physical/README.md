> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../README.md)开始。

# 第二阶段物理实现与 SDF 核查

**同一套原生时延文件下，历史故障能追到 XSim 对短间隔输入的处理。** 纯 Verilog 两个组合门就能重现同样的 X，且不依赖 FPGA 原语或 SDF 解析。这个结论只解释命中的两条路径。新设计需要独立重测，静态时序、逐样本有效传输和时延标注覆盖分别判定。

## 五核证据与 RTL

路径统计重读历史五核物理优化后重开的最紧 50 条建立、20 条保持报告。每个端点最多一条，未列出不表示其他端点安全。250 条建立路径中，203 条经过 `incoming` 网，47 条落到分母。前者由六位写组号折成字地址，再减去输出基址、选择是否直通。八路和两路 BASE2 的最差路径都经过扇出 224 的 `incoming[5]`。分母路径受高扇出的行号、旧项乘法器和进位链影响。各核全局最大扇出均为 `core/ce`。保持最紧端点随布线改变，不能从建立改善推出保持更安全。

|整核|建立 / 保持 ns|最紧建立路径布线占比|50 条经过 incoming / 落分母|ce 扇出|
|---|---:|---:|---:|---:|
|B8 八路 BASE2|0.155 / 0.050|64.773%|50 / 0|3304|
|B2 两路 BASE2|0.001 / 0.018|68.209%|50 / 0|3308|
|C8 八路 Curve10|0.038 / 0.009|52.989%|17 / 33|3305|
|U8 八路 BASE2 + u10|0.010 / 0.027|55.131%|39 / 11|3147|
|CU8 八路 Curve10 + u10|0.045 / 0.019|64.845%|47 / 3|3147|
|v2 单改 V|0.557 / 0.023|66.009%|36 / 14|3301|
|d 单改 D|0.006 / 0.023|65.480%|50 / 0|3300|

再看新核重开路径，`wide` 的 50 条建立都落在分母，最紧一条经过扇出 1645 的行号，余量 −1.041 ns。`d8` 有 34 条落在分母，余量 −0.002 ns。两者尚未收敛，缩短除法本身不足以保证建立时序。联合核 `eco` 的分母路径退出前 50，34 条转往写数据、14 条往地址、2 条往除法。最紧是 `reads_reg[6]` 到 `sram_addr[87]`，8 级逻辑，5.244 ns 用于布线，余量 +2.396 ns。联合核 `exact321` 的 50 条全落到归一化运算，最紧一条为 29 级逻辑，余量 +0.306 ns。两者最高扇出均转为阵列行索引，分别为 942、1229，保持余量只有 +0.020、+0.031 ns。上述为各自 14 ns 单次布局的实测，不能把余量变化归给单一改动或视为已测最高频率。

[build.py](build.py)逐处检查源文本，以原九源顺序和 XDC 构建新目录。仅适用课程稠密全读、内部恒授权条件。各项在 designs 可独立检查。

- `--v-fixed` 用读请求计数 n 生成 V0、V1 地址。128…159 取 n−128，160…191 取 32+4(n mod 8)+⌊(n−160)/8⌋。读完成按请求数，最后的响应另用 rsp_valid 排空。V0 全到看返回数 160，V1 看每片 168+8j。更换 V 按需策略后须重做。
- `--d-pipe` 登记 35 位精确乘积、第二块和、组行号及有效位，下一拍按原表达式取整写 D。P 和 α 仍在原拍写。同步复位丢弃在途分母。原八路 BASE2 生成到首用之间的空拍由 62 变 61，已在原排程的代表试验中检查所有半包。其他分母定义须保留相应位宽。
- `--direct-idx` 将内部目标映射直接交给顶层 `incoming`，避免从地址加减恢复写组。改变布局时必须同步修改 `commit_idx`。外部接口不变。
- `--fixed-ce` 删除 134 位 pending_write、queued 及其反馈选择。恒授权模式中最晚一次读在 193 拍，194 拍接回。只要首包晚于 194 拍，所有有效写都能立即被重排层接收，原队列复位为空并一直为空，原 ce 恒真。仿真断言逐次检查实际授权、已读数、在途响应和写条件。禁止外推到可暂停前端。原快角触发 X 的 queued OR pipe_valid 支路消失，无从据此断言新核消除所有 X。

定向消融路径里，`vd2` 与 `vdi2` 只差索引直传。两者建立 / 保持分别为 +0.491 / +0.018、+1.658 / +0.033 ns。最紧 50 条经过 `incoming` 的条数从 50 变 0。直传后有 16 条到地址、13 条到除法、K 和 V 各 8 条、乘积 3 条、写数据 2 条。最紧路径迁至行号到 `dprod_reg/A[8]`，布线占 86.353%。保留直传的收益比单独调整地址表达式更明确，但行号的高扇出需要继续关注。新核 `guard6` 则有 34 条到除法、10 条到地址、6 条到写数据，建立 / 保持为 +1.591 / +0.026 ns。

首版 V 表达式中的 `8'd160?` 被综合器当成含不定值的常数，Icarus 可编译。保留 失败日志，修订后明确写成 `8'd160 ? `。v/d/vd/vdi 与总控 v2/d/vd2/vdi2 的九源、XDC、synth.f 逐字相同。六种新增 RTL 的教师原台与旁观器均为首写 210、350 完成、192 读、64 严格写。单改 D 仍由地址限制。V 改后分母已占最紧 50 路的 14 路。其余实现、层次资源和约束检查以总控 [阶段表](../results/phases.csv) 和 定向探针 为准。

[regress.py](regress.py)用原增强台、原缓存断言、新增内部探针与独立整数模型核对每条总线、V 响应标签、16 行 D 提交和 128 次 d2 使用。每核包含 1200 个公开 ID、32 个压力输入、不等尾、原 208 次协议计划和 16 次围绕 D 在途写入的复位/重启。七版全量实测覆盖 baseline、v、d、vd、vdi、ce、vdic。每版均完成 1363 次、中断 94 次，核对 697856 个输出字、21808 行 D、174464 次 d2 使用、365962 笔有效传输，逐拍总线日志 SHA 全同。重启和重复输入不扩充独立样本量。压缩逐拍日志在 full/各版本。下列命令均从本目录启动，所有输出参数必须为新目录。

```bash
source ../../../fpga/env.sh
export OPENBLAS_NUM_THREADS=1
python3 -B build.py --out repeat_vdic --v-fixed --d-pipe --direct-idx --fixed-ce
python3 -B regress.py repeat_full --jobs 2 --variants baseline vdic vd ce v d vdi
python3 -B paths.py repeat.csv d v2 d8 d8qp l2u l2c l2cu wide pair325 eco exact321
python3 -B paths.py repeat_focus.csv vd2 vdi2 guard6 eco4 recip321
```

## 历史 X 的区分实验

整核事件与新局部重放对应来自历史整核真实引脚日志及本轮 XSim 2025.2 实跑。慢角最近相关观察点为读计数器 31 进 32，LUT6 的 I5、I3 在 1001779、1001795 ps 改变，输出、D、Q 先后在 1001903、1002010、1015340 ps 转 X。1027000 ps 八路地址各自仅 bit9 未知，1029000 ps 第 35 拍终止。快角的 queued、pipe_valid 在上电后各自归零，OR 门两输入在 299、326 ps 为零，实测输出在 545000 ps 仍为 X。553112 ps busy 上升后，外部写模式 554322 ps、八根使能 554628 ps 转 X，567000 ps 第 2 拍终止。这里的首错限于可见故障链，未断言全芯此前不存在其他未知值。

[原件缩减重放](pulse/summary.csv)沿用历史快角两触发器加 OR、慢角 17 个计数器原语。两角基线均使用 `-transport_int_delays -pulse_int_r 0`，追加 `-pulse_r 0` 单独保留为失败。只在局部副本末尾补三个右括号后故障时点不变，去掉 SDF 后两件均无该异常。单独再加 `-pulse_e 0` 后慢角门输出在 1001903、1001919 ps 先降后升，短脉冲长 16 ps。该对照仅解释机理，不能覆盖追加选项失败。

纯 Verilog不使用网表、厂商库、SDF、时钟或测试台 SRAM。按首错处两条输入弧分别定义 48 / 46、124 / 124 ps，并独立开关 PATHPULSE 为 50 ps。OR 从 11 拉到 00，理想逻辑单调，XOR 从 01 到 10，理想逻辑有低脉冲。[141 档输入间隔](bare/summary.csv)均在第二次改变后等 1000 ps 采样。只有带 PATHPULSE 且开启 `-pulse_r 0` 等条件时，XSim 的 OR 在 3…47 ps、XOR 在 1…49 ps 区间仍为 X，覆盖真实 27、16 ps。即使去掉所有互连选项，单独 `-pulse_r 0` 也重现。两件去掉 PATHPULSE 后本组无 X。Icarus 的 `-gspecify` 对照未见 X，不据此断言其脉冲处理与 XSim 等价。

本机帮助给出 pulse_e 默认 100%。[显式对照](thresholds/threshold.csv)中，100% 和 1% 的结果均同默认，0% 两件及纯逻辑两门都恢复。不能根据百分比直接外推最小有效脉宽。该现象无需真实硬件时序违例即可产生，也不能推出芯片上安全或工具对全部结构有同类问题。时延模型、STA、物理器件分别判断。

```bash
python3 -B pulse.py repeat_pulse
python3 -B standalone.py repeat_bare
python3 -B threshold.py repeat_threshold
python3 -B selftest.py repeat_checks
```

## 新整核网表验收

[reopen.tcl](reopen.tcl)只读打开最终检查点，检查时钟、器件、边界和 BUFGCTRL。probe 分别看地址、控制、写数据、D 库、乘积和读计数器，export 导出功能网表、时延网表及原生慢快两角，both 同时执行。总控 `control/probe.py both 候选名` 写入 `results/候选名/probe`。以下为已有导出后的短测。

```bash
source ../../../fpga/env.sh
export OPENBLAS_NUM_THREADS=1
python3 -B gate.py --src ../results/eco/design --models ../results/eco/probe \
  --out repeat_eco --short --runs slow-extra fast-extra --threads 4
```

[gate.py](gate.py)用总控 config.json 验证九源、DCP 来源、写出时刻与数学定义。先重放同一台架 Icarus RTL，再串行执行所选模式。可选 `func slow fast slow-extra fast-extra slow-paired fast-paired`，后两项为机理对照。14 ns 周期，输入在沿后 2 ns 驱动，输出在沿前 2 ns 和沿上均检查。短测为教师、满幅、中断 569 第 127 拍、不等尾恢复。六次完成两次中断的历史计划可去掉 `--short`，最后中断点随总周期改到倒数一拍。每次独立计算期望总线、有效数据和读回结果，拒绝 Fatal、缺标记、时序违例、沿前与沿上不一致、X/Z、数量或内容差异。脚本自检接受历史两角真实通过，拒绝 4 次真实失败和 8 项注入。

[annotations.py](annotations.py)复用已有的网表和 SDF 解析器，按位独立比对驱动、负载、寄存器及阵列 A/B。历史实测两角各 25932 叶单元、107681 互连，网表错配为零，末尾仍缺 DELAYFILE、CELL、DELAY 三层闭合。文本覆盖不能证明运行时每条路径真实生效。单独的 `SAMPLES_PASS_ONLY` 只表示测试事务满足要求。进程返回 1 表示出现具体失败，2 表示样本通过但原生 SDF 末尾缺闭合。读取每个模式的 result.json、模拟日志、命令和各步 .usage，禁止单凭系统返回码或 XSim 注释完成消息决定验收。无真实板卡、外部时钟或存储器实测。

### eco 的文件尾与真实检查范围

原生两角表与逐引脚表分开统计文本结构和检查项。DCP 哈希为 `8986458a59eb99e1876bf66637f69531b1664575fdf6f232e6c4a15446db5a71`。每角 390189 行，18532 个叶单元、66423 条内部线、69207 个 IOPATH、73110 条 SETUPHOLD。按照单元、输入、输出、数据沿和时钟沿展开，两角键集合相同，未发现末个原语或末条内部互连丢失。最后的 `valid_reg[9]` 有 C→Q 以及 CE、D、R 的双沿检查，最后一条互连为 `valid_reg[9]/Q → valid[9]_i_1/I5`。最后一行关闭 ABSOLUTE。仍开放的是第 1、323761、323764 行的 DELAYFILE、顶层 CELL、DELAY。只在内存追加三次闭合后重新解析，关键词和记录数不变。整核实验始终使用原始字节。

- 每条内部连接都核对两端和驱动。所有非恒定叶输入脚至少有一条路径弧或检查记录。10317 个 FDRE 数据或控制脚、7836 个 RAMD32、2280 个 RAMS32、358 个 SRL16E 和 2376 个 DSP48E1 非恒定受检脚均有双沿 SETUPHOLD。未逐组合证明每一对输入与输出弧完备。
- 只有 1689/7536 个 FDRE 带 PERIOD 和双边 WIDTH，共 1689、3378 条。这两类检查在其他叶类型中均未见。同步复位没有异步恢复撤除检查。文件尾三处补齐不能补足这部分覆盖。原生内部互连集合不含顶层 9663 个时钟负载、202 个其他输入负载以及 227 个顶层输出位的外部路径。有关边界还需看 STA 及真实连接环境。
- 运行准备在检测到导出 DONE、可用内存 14163692 KiB、5 个活跃 Vivado 后开始。XSim 版本为 2025.2，两个时延角均采用 `-transport_int_delays -pulse_int_r 0 -pulse_r 0`，每次只展开一个整核。原脚本 [gate.py](gate.py) 的字节未改。原始整数模型按新增补偿前的版本归档，哈希匹配 `gate_eco/inputs.sha256`，后续源码在数值目录新增了 `wide_eq` 分支。eco 调用的 `wide` 分支未变。

### eco 的实际失败与缩件定位

整核结果中，RTL 通过 3 次完整回读和 1 次中断。原生时延慢、快两角均在教师帧首轮读取时触发 `bad address or enable`，没有运行到满幅、中断或不等尾。两次 XSim 进程退出值均为 0，脚本按 Fatal 和未完成判为失败，整体返回 1。没有打印时序违规，不能由此推断硬件通过。两角唯一展开警告是环境中有 LIBRARY_PATH。

|角|最早有效异常观察|故障沿|已匹配传输|网表编译 / 台架编译峰值 KiB|展开峰值 KiB / 用时 s|模拟峰值 KiB|
|---|---|---|---:|---:|---:|---:|
|慢|579 ns|581 ns 第 3 拍|1|168616 / 127456|6169548 / 414.75|782084|
|快|565 ns|567 ns 第 2 拍|0|168852 / 127704|6096300 / 513.97|781816|

从控制、地址输出逆向遍历全部组合和时序反馈，保留 1166 个原语与 4547 条内部互连，输入只含时钟、复位、start、基址和常量。无 SRAM 返回数据扇入。原 CELL 字节、原互连、层次名和上电时刻均保留。再加 6230 个只读观察点。慢角与快角首错前至首错边界分别与完整网表逐项对上 15/15、13/13 次，含闲置地址。以下引脚归因来自缩件，整核直接记录的是外部边界。

- 慢角 `core/reads[6]_i_1` 是 XOR。I0、I1 在 1080、1096 ps 归 0，此后直到 545000 ps 输出和读计数位 6 的 D 仍为 X。R 在 556598 ps 降低，CE 在 557343 ps 拉高，第二拍后 567340 ps 的 Q 变 X。首根地址线 570607 ps 变 X，第三拍前八路地址各自 bit8、9 均为 X。
- 快角 `core/addr[85]_INST_0_i_3` 是 NOR。I0、I1 在 1255、1281 ps 归 0，545000 ps 观察到输出仍为 X。沿同名 i_1 的 I5、`core/addr[85]` 到 `sram_addr[85]`，第 7 路 bit8 在第一次激活前就未知。两角出错时都为八路使能、读模式。
- 上电阶段已知输入的 LUT 仍有 [9 个慢角、17 个快角](startup_extra/lut.csv) 未收敛到真值表结果。两角还存在另一条链，`core/array_i_460` 的三输入已为零，未知值经 `array_i_466` 送到 `array_i_263`，其输出在启动后 555865、554205 ps 先后变 X，均早于外部故障。不能只改一个读计数器就宣称修复了未知值。

仅撤下 `-pulse_r 0` 后，两角在 545 ns 各有 755 个 LUT 全部输入已知且输出等于 INIT 真值表。按整核 RTL 的首个事务核对，两个基础选项缩件都匹配 664/664 个控制与活跃地址观察点，包括 192 笔读和 64 笔写。缩件没有写数据验收，不能把它记成整核时延通过。

两角 SDF 均给全部 8092 个 LUT 和 693 个 CARRY4 指定 50 ps PATHPULSE。纯 Verilog 复现只用 XOR、NOR 与 specify，将输入从 X 驱到零，沿用前述时刻和原弧延时 124/124、43/45 ps。545 ns 时两输出的期望为 0、1。[实测](startup_replay/summary.csv)为追加选项且带 PATHPULSE 时得到 X、X，去 PATHPULSE、两输入间隔改到 200 ps 或回到原基础选项，三组对照均为 0、1。实验把此处异常定位到 XSim 对短间隔事件的处理。它没有验证真实器件上的脉冲传播。

### 动态标注的盲区

在整核首错对应的最后一次观察前，统计缩件中从已知状态到另一已知状态的切换。互连选取附近 5 ns 或最长弧加 2 ns 的较大隔离窗口，要求前后无第二次发射事件，记录引脚观察值与 SDF 指定值相差至少 1 ps 的项目。观测的是仿真可见端口。引脚同刻变化不等于模型内部一定没有施加时延。

|角|C→Q 不同 / 已测|文件值 → 观测值 ps|互连不同 / 已测|其中观测为 0 ps|
|---|---:|---|---:|---:|
|慢|1 / 10|362 → 340|19 / 434|7|
|快|2 / 8|99 → 100，118 → 112|17 / 370|5|

示例是慢角 `base_reg[10]/Q` 到 `sram_addr[87]_INST_0_i_1/S[0]`，文件 975.4 ps，两个观察点同在 553340 ps 改变。总计 4547 条内部线中两端均被监听的有 4368 条，上表只统计窗口内满足条件的事件。最初的 5 ns 固定窗口误把 5044.3 ps 的一条互连判为无匹配，检查原事件后改用 [按弧长调整的核查脚本](inspect_delays.py)，该条实测 5044 ps。上表采用修订结果。

DSP 复核重新提取 eco 的 `core/array/lane[0].pe[3].acc_reg[0][3]` 和两个原始 CELL。网表实例与历史独立测试台逐字一致。64 个阵列 DSP 都是 AREG、BREG 为 0，MREG、PREG 为 1，CECTRL 为 0。独立施加慢角与快角各 32 次受控切换。A[12]、B[12]、OPMODE[4] 的检查使能在 48 次相关刺激中均为 0，即使慢角有 10 次落入带符号的建立保持窗口也无报警。CEP 在 16 次刺激中均开启，慢角 4 次、快角 2 次告警。快角文件的建立与保持为 +4/−4 ps，模拟器对领先 2 ps 的两次事件按建立检查报警。这里故意靠近时钟边界，告警来自库测试台，不能登记为整核实测违例。由此也不能用整核无告警代替 STA。

以下命令在前述 repeat_eco 已记录失败后单独执行。

```bash
python3 -B diagnose.py repeat_eco repeat_fault slow-extra fast-extra
python3 -B cone.py repeat_cone --models ../results/eco/probe
python3 -B trace_all.py repeat_trace --src repeat_cone
for side in slow fast ; do
  python3 -B trace_all.py repeat_trace --run "$side-extra" --full "repeat_eco/$side-extra"
  python3 -B trace_all.py repeat_trace --run "$side" --full "repeat_eco/$side-extra"
  python3 -B inspect_delays.py repeat_trace "$side-extra" "repeat_eco/$side-extra" "repeat_delays/$side-extra"
done
python3 -B startup.py repeat_trace repeat_startup slow-extra fast-extra slow fast
python3 -B trace_compare.py repeat_trace repeat_eco repeat_comparison
python3 -B startup_logic.py repeat_pure
python3 -B dsp_live.py repeat_dsp --models ../results/eco/probe --runs slow fast
```

### 等峰修正的独立门仿预检

使用 [gate_guard.py](gate_guard.py) 读取配置 `wide_eq`，保留完整检查，短测在教师之后加入公开 ID 147。guard6 实测 RTL为 4 完成、1 中断、1150 笔传输、2048 字回读、2891 次沿前或沿上观察。相同台架再测 eco6的控制、地址和读数据逐笔相同，仅第 147 号输入的 64 笔写不同。QK 分数完全相等，每列 V 和为 8，严格的最近偶数取整给出 0。未补偿的 512 个字均为 1，补偿版均为 0。两核分别对上各自的整数模型。这里只描述台架检出能力和真实 RTL 结果，后续门仿须另判。

guard6 的文件核查显示两个角各 18223 叶、65854 条内部互连，键集合一致。最后一个寄存器和最后一条互连完整，末尾同样少三次闭合。7190 个 FDRE 中有 1502 个带脉宽和周期检查。guard6 整核门仿由总控另行汇总，不能把 eco 的缩件证据直接移用到它。

```bash
python3 -B coverage.py ../results/eco/probe repeat_coverage
python3 -B coverage.py ../results/guard6/probe repeat_guard_coverage
python3 -B gate_guard.py --src ../results/guard6/design --out repeat_guard6 --short
python3 -B guard_contrast.py repeat_guard6 ../results/eco6/design repeat_eco6
```

### guard6 的首错归因

用相同方法另取 1165 个原语、4547 条内部互连，与 eco 的布线分别分析。6233 个观察点显示，上电 545 ns 时慢角 736 个、快角 671 个 LUT 已知全部输入，其中仍有 [6 个、8 个输出未知](startup_guard6/lut.csv)。其余输入尚不完整的 LUT 不参与这项统计。功能网表独立通过，只核实了这组事务的功能。

|角|缩件观察和门仿比对|具体路径|
|---|---|---|
|慢角追加项|缩件预测和整核首错完全一致。13 次观察相同，第 2 拍 567 ns 失败。地址第 0 路 bit4 未知。|`sram_addr[4]_INST_0` 是真值表 B8 的 LUT3，等价于 I1 选择 I0 或 I2。I1 于 1697 ps 为 0，选通 I2。I0、I2 在 4137、4166 ps 为 0，29 ps 的间隔产生持续 X。|
|快角追加项|缩件预测为第 4 拍 595 ns，八路各自 bit0 未知。整核核对由下述脚本记录。|V 支路的 CARRY4 先在 581617 ps 转 X。首个 Q 读组序列使用的 `core/addr[79]_INST_0_i_2` 中 CI、CYINIT、DI 均为 0。S[1]、S[0] 在 581554、581569 ps 一升一降。输出应为 0010，581709 ps 却为 001X，582272 ps 传到地址位 0。|

[最小原语对照](replay_guard6_live/summary.csv)仅含一个 LUT3 和一个 CARRY4，提取两角对应完整 SDF CELL，接入 glbl，并按观察到的引脚时刻直接驱动。没有时钟、寄存器、内部互连或 SRAM。两角各自复现对应异常，间隔扫 0…200 ps 时异常恰出现在 1…49 ps。只保留基础两开关时均恢复，201 档全对。最初的展开失败来自 CARRY4 模型引用 glbl.GSR，补入原版 glbl.v 后完成试验。慢角缩件动态核查中 C→Q 的 8 项有 1 项、互连 372 项有 17 项与文件相差至少 1 ps。

[自动比对](watch_guard6.sh)只读取总控各自的完整仿真目录，限时 75 分钟，互斥锁防止重复运行。结果在 `verify_guard6/相应角/verdict.json`。只有 `prediction_reproduced` 为真且首错边界、沿、地址、控制和首错前缀全同，才能认定缩件重现相应整核故障。`full_gate_status` 仍为 FAIL。若无该文件或比对不符，快角缩件只作独立观察。首次慢角自动汇总时子目录未创建，已修复脚本并保留原始报错、先验预测脚本版本和后续验算。

```bash
python3 -B cone.py new_cone --models ../results/guard6/probe
python3 -B trace_all.py new_trace --src new_cone
for side in slow-extra fast-extra ; do
  python3 -B trace_all.py new_trace --run "$side"
  python3 -B guard_fault.py new_trace "$side" new_prediction --rtl repeat_guard6
done
python3 -B startup.py new_trace new_startup slow-extra fast-extra
python3 -B guard_replay.py new_trace new_replay
bash watch_guard6.sh slow-extra
bash watch_guard6.sh fast-extra
```

上述最后两行核验已留档的原始缩件和总控整核记录。若要对应新生成的缩件和新门仿，改用 `python3 -B guard_fault.py new_trace slow-extra new_comparison --full 新门仿目录`，快角同理。

### 迁移前追加证据，2026-12-26

- guard6 快角追加项已完成整核与缩件比对，17/17 个观察匹配，第 4 拍 595 ns 报错。与上表快角预测一致，门仿仍判 FAIL。
- 慢角 paired 全量复核在原 3 项选项之外另有 `-pulse_e 0`。1150 笔的控制、地址和读数全对，2890 个采样未发现活跃 X/Z 或沿前后变化。写入和 2048 字回读同错 3 个教师帧字，行列按 0 起算。第 264 拍 (5,17) 从 0277 变为 025f，第 265 拍 (5,31) 从 0354 变为 0360，第 267 拍 (6,10) 从 02b1 变为 02e9。故障在写入前 2 ns 已可见。此对照无法用于时延验收。
- 同激励首帧 RTL 记录保留除法输入、输出和重排控制。[独立网表缩件](payload_slice.py)保留原生慢角 CELL 与两端均保留的互连，采用相同 paired 选项。将正确的除法输出提前送到 packdata 的 D，保留 1821 个原语含共享 qa、原控制和输出。64 次生产和 256 笔传输均正确。该试验改变了输入波形，不能据此排除整核内的存储时序影响。
- 单除法器各 906 个原语，理想 c 与 D 提前注入源寄存器，并令 D2 使能恒真。三路各 128 次活跃输入全部正确，均无时序告警。第 1 路第 228、271 拍各错一次。第 2 路第 220、299 拍各错一次。第 3 路此次无误。第 1 路第 226 拍可见 step[10] 余数由 RTL 3f74e5 变为 1f74e5，见 缩件逐拍和总控 RTL 观察。这些缩件的错误时刻和数据没有复现整核的那三个错误字。能证实在无共享存储的除法缩件上也会出现输入正确、商错误的现象，尚不能归因于具体路径、脉冲、使能或硬件违规。
- [compare_payload.py](compare_payload.py)、[payload_trace.py](payload_trace.py)、[payload_slice.py](payload_slice.py)已执行，输入、编译、仿真和比较日志在 payload。时刻与内部引脚对照草稿 `payload_scope.py` 尚未执行。按迁移要求已停止新增试验。其他整核时延角和新增内部观察由总控独立维护。
