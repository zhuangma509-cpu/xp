> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../README.md)开始。

# 03　FP8 量化、点积和 8×8 QK 子阵列

**能直接复跑的硬件是 E4M3 量化器、乘法器、点积器、单路 QK 和 8×8 QK 子阵列。** 两条 QK 路径的 307,200 个分数逐位相同。完整注意力的低精度结果来自软件模型，课程整机仍用原 UQ8.8 主核。阅读[研究成果](研究成果.md)了解取舍，[题 5 系统对照](system/题5系统对照.md)给出 FP16、FP8 和 MXFP8 对带宽、阵列及后端的影响。

## 先跑一次

在项目根执行这一条命令。看到末行 `PASS FA03 quick` 表示快测通过。

```bash
bash FlashAttention_Independent/03_浮点硬件/run.sh quick
```

[入口](run.sh)自行加载 fpga/env.sh，使用 Bash、Python 3.12.3、NumPy 2.5.5、Icarus/vvp 12、Verilator 5.020、GNU coreutils 和 tar。开启 Python 断言，统一 `python3 -B`，禁用 `-O`。快测和全量功能复现都可以离线运行，无需 Vivado。只运行独立 RTL 回归、不跑 Verilator 时，可在加载环境并切入本专题后执行 `bash verify/run.sh quick`。

|在项目根给 `run.sh` 的参数|做了什么|复核记录|
|---|---|---|
|`quick`|校验冻结身份。再生软件码表，实跑全部 UQ 原码、全部有序 E4 乘法对、点积与协议压力、9 个故意错例、公开 ID 0 与 1 的两条 RTL 路径和设计者定向台。|本次快测 · 逐项计数|
|`audit`|读取已有证据，重算期望、核对原始输出及来源。复算 38 组全量误差、9 种布局、5 个顶层共 30 个实现阶段，交叉检验网表日志和 2 种错误截位。无新仿真。|本次归档复核 · 全量复读|
|`full`|实跑两条完整 1,200 帧 RTL 路径与单元测试，比对新旧指纹。重跑课程基准短回归和 38 组模型，核对完整输出数组，最后执行上述归档复核。|统一全量记录 · RTL 分片 · 模型记录|
|`gate`|从归档提取重开后的 5 份功能网表，核对摘要，用 XSim 和 Icarus 重跑同一批定向向量，逐项比数据与拍号。无 SDF。|本次重跑 · 四单元 · 阵列|

每个模式独立运行。`full` 和 `audit` 依赖本机保留的教师原件、[公共冻结包](../common/baseline/fa350/)、本专题各目录及 work/nz 的同源历史报告。`gate` 及下方物理重建需 Vivado 2025.2 build 6299465、Artix-7 与 XSim 库。请保留相对目录和原始文件字节，指纹按本机版本核验。`EXPECTED_FAILURE` 后的 FATAL 只属于预期检出并核过拍号的故障注入，正常向量和命令有单独的通过标记。

## 完整复现

下列命令从项目根启动。第一组重做 RTL 与软件实验，复查布线报告，再用已有网表重跑功能仿真。只查归档时改用 `bash "$T/run.sh" audit` 即可。

```bash
cd ./
T=FlashAttention_Independent/03_浮点硬件
bash "$T/run.sh" full && bash "$T/run.sh" gate
```

第二组另行从源码串行重建五份 OOC 实现，再用**本次新网表**比对。先查临时盘、内存与已有作业，尽量避开其他 Vivado 实现。脚本对阵列阶段要求所在盘至少 1,024,000 KiB 空闲、可用内存至少 6,291,456 KiB，运行期间还要为其他任务留空间。

```bash
cd ./
source fpga/env.sh
cd FlashAttention_Independent/03_浮点硬件
(
  set -eo pipefail
  export TMPDIR=/tmp
  df -h /tmp
  free -h
  ps -eo comm,etime,rss --sort=-rss | sed -n '1,15p'
  d=$(mktemp -d /tmp/fa03-physical.XXXXXXXX)
  echo "$d"
  bash physical/run.sh | tee "$d/scalar.log"
  s=$(awk '$1=="FP8_WORK"{print $2}' "$d/scalar.log")
  test -d "$s"
  python3 -B physical/check.py "$s" > "$d/phases.csv"
  bash design/check_edges.sh "$s"
  bash physical/run_array.sh | tee "$d/array.log"
  a=$(awk '$1=="FP8_ARRAY_WORK"{print $2}' "$d/array.log")
  test -d "$a"
  python3 -B physical/check.py "$a" --array > "$d/array.csv"
  bash design/check_array.sh "$a"
)
```

物理重建按器件、约束、阶段、报告与导出物核验，不要求带时间戳的新 DCP 与留存 DCP 逐字节相同。统一验收使用留存实现，第二组对应[原始实现流程](physical/README.md)。若只想复跑模型与基准短测，可在项目根单独执行 `bash FlashAttention_Independent/03_浮点硬件/model/run.sh`。其中教师原台走九源 `flash_attention_top`，显式 `EXP_MODE=1`。仅基准跑原台，独立单元另用自己的测试台。

运行脚本打印新建的 `/tmp` 目录。总入口日志与各子脚本的原始结果可能分处不同临时目录，子日志首行或对应的完成行会给出路径。失败时查看相应日志，脚本保留现场。运行不会替换专题内归档，不从旧工程启动会写回的脚本。历史记录里的临时路径仅用于追溯，复核读的是本专题留存文件。可在专题根执行 `sha256sum --quiet -c acceptance/SHA256SUMS` 核对本专题的源码与证据指纹。

## 证据入口

|想核对的问题|对应源码、输入和输出|
|---|---|
|编码、舍入及标准版本|[格式对照](spec/README.md) · [原文指纹与 URL](spec/sources.tsv) · [独立有理数裁判](spec/oracle.py) · [逐码真值](spec/evidence/codes.csv)|
|实际硬件和时序约定|[设计说明](design/README.md) · [四个标量顶层清单](rtl/synth.f) · [阵列顶层清单](rtl/array.f) · [独立验证与压缩格式](verify/README.md)|
|原始输入和实际输出|公开数据来源 · [单元](verify/units/) · [单路前缀](verify/public/) · [阵列行输出](verify/array/) · 全量分数统计|
|注意力误差及复算|[38 个方案](model/数值实验.md) · [逐组指标](model/evidence/metrics.csv) · 各方案原始输出 · [两条路径交叉检查](crosscheck.py) · 错误截位的逐字差异|
|面积、时序及系统条件|[五份实现与警告](physical/README.md) · [原始实现归档](physical/evidence/) · 基准与新设计交叉核验 · [布局计算](system/layout.csv)|

主动复取外部规范是可选联网步骤。在专题根运行 `bash spec/refetch.sh`，下载到新临时目录，对照原站文件摘要。遇到页面修订须人工核对版本。专题任务书和工程测量标准规定了范围与交接方式。
