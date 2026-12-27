> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../README.md)开始。

# sync350 候选整核验证

[check.py](check.py) 供本专题新数值算法使用。要求顶层仍为 `flash_attention_top`、显式 `EXP_MODE=1`，内部提交节拍、FIFO 行为和层次名与 sync350 相同。它先校验冻结发布包，复用其中的原样 [bench](../../common/baseline/fa350/tb/bench.sv)、[probe](../../common/baseline/fa350/tb/probe.sv)、[总线重建](../../common/baseline/fa350/check_bus.py)、教师台与 SRAM。候选按自己的 `synth.f` 编译，独立记录源码和期望 SHA。该入口拒绝直接以冻结目录作为候选。冻结基准仍使用原 `run.py`。

~~~bash
cd ./
source fpga/env.sh
cd FlashAttention_Independent/02_数值计算
out=$(mktemp -d)
python3 -B sim/check.py fixed/results/u10/design numeric/results/u10.public.u16be "$out" \
    --jobs 6 --protocol full --stress numeric/results/stress.qkv.u16be numeric/results/u10.stress.u16be
~~~

- 位置参数为设计目录、完整公开集期望、空结果目录。设计目录含每行一条相对源路径的 `synth.f`。期望无头、大端、无符号 16 位，形状为 `(1200,16,32)`。公开输入由 `reference.public()` 读入并逐帧校验摘要。可指定 `--start 938 --count 1`，仍须提供完整公开期望。
- 每次先用 course.sh 检查教师样例 0。末参数 `base2` 用来覆盖顶层参数为 1，具体 E=1 算法取决于候选源码。公开集增强台可分片运行。每片独立起始复位，片内连续多帧。默认 `--jobs 4`，每个并行进程独享工作目录。
- `--protocol full` 默认执行单个连续的 208 条协议计划，包含 43 个中断点、两种复位相位、24 种整区地址排列、启动后改变基址、忙时重发及相邻启动。122 帧完成、86 次中断。相邻启动通过在下降沿直接置换 SRAM 内容测试内核，七个 350 拍启动间隔不能当成实物持续吞吐。短测 `--protocol short` 为 5 完成、2 中断，`none` 跳过这一附加计划。
- 可选 `--stress QKV EXPECTED` 分别接受 `(N,3,16,32)`、`(N,16,32)` 大端数据，结果 ID 为 1200 加输入局部编号。独立于协议计划。文件中 Q、K、V 及结果均为行优先。
- 结束条件包含进程状态、失败关键字、教师台完成信息、分片完成数、读回值、512 字写序、所有有效拍地址及载荷、复位静默、响应和启动节拍、提交缓存行为。首写 210，末写与 done 为 350。实际读写 192/64 拍。每次运行保留 `inputs.json`、`frames.csv`、`summary.json`、教师输出、分片计划、原日志、逐拍有效总线 `bus.log.gz`、完成帧 `actual.u16be`。错误返回非零，另写 `failure.log`，保留当时输入及未压缩现场。
- 已执行的故障注入 在公开帧 1 的 O[511] 改坏 1 bit，检查器于第 350 拍拒绝。其余正常回归使用独立数值模型期望。仅本项目固定节拍适用，若修改调度或内部层次应重新设计断言。
