> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../README.md)开始。

# 01 体系结构、执行效率与性能极限

先看[三题结论与交接](研究成果.md)。建议保留冻结的 sync350 BASE2。固定两路 Exp 同为 350 拍，物理优化重开少 1,363 LUT，但只余 1 ps 建立裕量，且不能直接接入可暂停的读前端。其他规模和新后端只作研究对照。任务书规定的边界、旧证据和未通过项全部保留。

## 一条命令复验

在芯片项目根执行。默认 `quick`，脚本自行加载 fpga/env.sh。首行打印新输出目录，成功时最后一行是 `PASS quick` 或 `PASS full` 及路径。每次运行另建临时目录，也可给第二参数指定**尚不存在**的目录，其父目录须存在。重复路径会直接报错退出，不覆盖已留证据。

```bash
cd ./
bash FlashAttention_Independent/01_体系结构/run.sh quick
```

完整逻辑复现用以下命令。输出根目录保留 `run.log`，各子目录包含原始日志、数表和图。全量与快速二选一即可。底层调用见 [run.sh](run.sh)，单题复跑命令见各分项正文。

```bash
cd ./
R=$(mktemp -d)
bash FlashAttention_Independent/01_体系结构/run.sh full "$R/full"
python3 -B FlashAttention_Independent/01_体系结构/checks/review.py "$R/full"
python3 -B FlashAttention_Independent/01_体系结构/checks/matches.py "$R/full" > "$R/matches.csv"
```

最后两条命令可选。第一条作独立逻辑复核，第二条由[文件比对脚本](checks/matches.py)校验全量输出与本目录内证据。[本次比对](checks/matches.csv)中，题 1 的 28 份、题 2 的 40 份和题 3 的 50 份 CSV 或 gzip 解压内容全部一致。早期解析失败的 trace/grant_partial 原始记录单独保留，不参与这 118 项比较。

|模式|包含的检查|本机时间与新目录|
|---|---|---|
|quick|教师身份、公共历史只读核验、冻结样例、公开数值全量、八路和两路逐拍与压力、交互与下界、阵列模型、局部 Yosys、缩小的增强台和故障注入|一次实测约 106 秒、6.5 MiB|
|full|含上述检查，固定两路另跑 1,200 个教师原台冷进程加旁观器，两路增强台共 1,472 条、阵列回放 51 次、三种设计各 283 个授权场景|独立复跑约 446 秒（7 分 26 秒）、21 MiB，建议为临时文件预留至少 300 MiB|
|physical|仅固定两路整机 Vivado 2025.2 OOC，综合至物理优化重开、常规与扩展检查|本次启动后约 350 秒，保留报告和 DCP 12 MiB，另有临时工作区 155 MiB。建议预留 1 GiB 以上，等待时间另计|

**依赖**包括项目 Python 3.12、NumPy、Matplotlib、Noto Sans CJK、Bash、Icarus Verilog 与 vvp 12、Yosys 0.33。保持 `python3 -B`，不要开 `-O`。需要本机教师原件、[冻结九源](../common/baseline/fa350/synth.f)、公共数据和项目内历史归档，详见来源清单。固定 `flash_attention_top`、`EXP_MODE=1`，勿并入教师空顶层。脚本先得到 `trace/evidence/beats.csv`，再把**本次**采样交给独立规模模型校准。负例的异常退出由各台核对，整体 PASS 包含预期失败被复现。1,200 帧冷启动原台只重跑两路固定版，旧 15 配置使用历史证据。

### 全量、抽测与模型的界线

- 原台全量按帧留 SHA-256、交易与错误数，另存压缩原始日志和读回。两路[增强台](softmax/evidence/checks.csv)包含公开全集与额外压力、重复或中断帧。八路在该台仅抽 15 帧，另有冻结样例和旧档。两路加门控补丁仅做授权场景。
- 逐拍详细轨迹为教师帧 0，探针共测每设计 12 完成、1 中断。借阵列的51 次回放为 17 组输入各三种调度，未替换整机控制。旧版 FIFO 23/24/25 各 3 帧，修正归一化路数各 5 帧，详见[抽测来源](scaling/evidence/history.csv)。
- 4×4 和 16×16 只做排程、端口与算术模型，各算术形状用完整公开集，逐拍取数及载荷复核限教师样例。严格 336、344 的新求逆组合亦为模型，旧版 336 为实测分块写，两者须分开。

## 物理结果另跑

先查磁盘、内存和其他任务。默认等同机重型任务结束再用独立工作区启动，见[实现脚本](physical/implement.sh)。脚本记录 `temporary.path`，大文件留在所指临时目录。全部输入与冻结约束核对后实施，仅替换 opt_sm.v。末行的 OOC 检查不能替代时延仿真或板测。第二个命令对比同阶段原始报告，省略 `--candidate` 可单独复核本目录已经归档的物理结果，无需再跑 Vivado。

```bash
cd ./
source fpga/env.sh
A=FlashAttention_Independent/01_体系结构
R=$(mktemp -d)
bash "$A/run.sh" physical "$R/new"
python3 -B "$A/physical/compare.py" --candidate "$R/new/rtl2_ooc" --out "$R/comparison"
```

**归档范围。** [本轮两路物理目录](physical/rtl2/)保留最终 result.dcp、六阶段报告、DSP 表、输入清单、审计结果和日志。早先的 rtl2_ooc 只记录排队中止。综合和布线中间检查点 synth.dcp、route.dcp，post_func.v、post_time.v 及四份 SDF 只在临时工作区生成，专题内留存导出摘要。临时路径可失效，读回审计不依赖它们。重建这些文件请用 physical 模式。工具与临时路径、时间戳可能影响文件哈希，需按阶段报告和实际错误复核。

## 目录与原始证据

|问题|可读正文及实现|核对入口|
|---|---|---|
|题 1，Softmax 分时与借阵列|[分析](softmax/results.md) · [模型](softmax/schedule.py) · 固定两路九源 · [独立门控补丁](softmax/gated/change.patch)|[周期](softmax/evidence/schedules.csv) · [增强台](softmax/evidence/checks.csv) · [授权反例](softmax/evidence/grants/summary.csv) · 图|
|题 2，阵列尺寸与带宽|[分析](scaling/results.md) · [排程模型](scaling/model.py) · [算术](scaling/numeric.py)|[逐配置](scaling/evidence/summary.csv) · [失败](scaling/evidence/failures.csv) · [资源](scaling/evidence/resources.csv) · 图|
|题 3，循环、流水与下界|[分析](trace/results.md) · [探针](trace/observe.sv) · [后端模型](trace/bounds.py)|八路采样 · 两路采样 · 原台全量 · 图|
|两路物理与跨题检查|[物理结果](physical/results.md) · 重开摘要 · [六阶段比较脚本](physical/compare.py) · 独立复跑输入|利用率 · 扩展时序 · 全量日志|

### 单独复核冻结工程与来源

```bash
cd ./
source fpga/env.sh
A=FlashAttention_Independent/01_体系结构
sha256sum --check --quiet "$A/trace/analysis/sources.sha256" "$A/trace/teacher_full/sources.sha256" "$A/trace/artifacts.sha256"
sha256sum --check --quiet "$A/scaling/evidence/inputs.sha256" "$A/physical/audit/sources.sha256"
(cd "$A" && sha256sum --check --quiet checks/review_inputs.sha256)
(cd "$A/softmax" && sha256sum --check --quiet artifacts.sha256)
(cd "$A/scaling/evidence" && sha256sum --check --quiet outputs.sha256)
python3 -B "$A/checks/review.py"
python3 -B "$A/softmax/crosscheck.py"
cd FlashAttention_Independent
python3 -B common/tools/verify.py --history
bash common/tools/replay.sh sample
```

[独立复核](checks/review.py)重算两路原台读回、行和、PV 排列分布和授权反例。也可把 full 输出根目录作为其唯一参数。[另一条复核](softmax/crosscheck.py)检查四组关键排程和同阶段物理报告。最后两条命令分别只读核验历史逐帧与部分消融数据、运行冻结主核。不同排程的原台加测使用 course.sh，接口和副本示例见工程标准。已有 timeline.csv 可作周期模型校准，按 `cycles` 与 `mode` 过滤，不能把 6 个不同排程合成一条时间轴。公共源、教师原件和历史归档只读。仅使用公开数据及新生成的刺激。
