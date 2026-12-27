> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../../README.md)开始。

# 11.5 ns 短组门仿复核

**307 拍与 309 拍功能网表均通过，307 拍原生三开关慢、快两角均失败，不能按时序门仿签核。** 两核回读 2048 个字完全相同，提交和完成节拍分别按各自排程检查。309 拍只做功能复核，未运行时序角。原 12 ns 归档只读，两个新 DCP 指纹见 检查记录。

|核|11.5 ns DCP 的 SHA256|首次提交、首写、末写|RTL 与功能共同检查的 B/E 样本|
|---|---|---|---:|
|307|`141c471d677083210246c78880d330d3eb97aacf10350bc139116fd75bb30513`|181、194、307|2762|
|309|`f3e9a63036b25062a253eae72726a21a3827fadad2dc86e257e79b1425b69a61`|183、194、309|2778|

两核都使用 `EXP_MODE=1`，检查 4 帧完成、1 帧在第 127 拍中止、1150 次总线传输和 2048 个回读字。ID 147 的各项分数相同，可检查恰好落在半整数边界时的舍入。中止后还用分数不等的尾帧检查重新启动。两份功能输出按十六进制解码出的字节 SHA256 均为 `bcbf110a7d3d635f789c49182c176e5f2f5cff262f5978aada3eca1a1cf36d9c`。RTL 比 XSim 在结束处各多一次被动 B 采样，完整上升沿数相同。功能共同采样的控制和有效载荷逐项一致。

## 307 拍原生时序角

时标和分辨率均为 1 ps，周期 11500 ps，半周期 5750 ps。沿用外部 IO 2000 ps 预算和 168000 ps 时钟启动延时。首个 B/E 样本在 424750/426750 ps。第 1 拍于 484250 ps 采到 start，首读 B/E 为 493750/495750 ps。B 在计划访问上升沿前 2000 ps，故先记录异常样本、到上升沿再由测试台报错时，二者时刻不同。

[AMD UG900 2025.2](https://docs.amd.com/r/2025.2-English/ug900-vivado-logic-simulation/Running-Timing-Simulation) 给出的三个开关是 `-transport_int_delays -pulse_r 0 -pulse_int_r 0`，setup 用 slow MAX，hold 用 fast MIN。这里保持了全部三个开关和原生 SDF，未加 `-pulse_e 0`，未屏蔽警告或时序检查。新 307 拍时序网表含 20273 个叶元件。两角均有 74625 条内部互连、81359 条 IOPATH，静态互连检查无差异。两份文件末尾仍缺 3 个闭括号，记录为 `OPEN_EOF / UNPROVEN`，不能据日志中的单次标注成功认定全部路径在运行时生效。详见 静态核对。

|时序角|第 2 拍首读 B，493750 ps 时的地址|E，495750 ps 的测试台判定|
|---|---|---|
|slow MAX|`Xc030XX0080Xc010010000`|bad address or enable|
|fast MIN|`1c03XX5X080Xc010010000`|bad address or enable|
|RTL|`1c0300500800c010010000`|读取正常|

两角均在第 0 帧首次访问时中断。此前 12 个边界的控制和有效采样与 RTL 一致。此次读使能为 `ff`，地址在使能前已含 X，到首次有效访问时仍未消失，读数也出现 X。原始总线记录见 慢角 和 快角。未运行交叉角或追溯新的内部因果锥。观测仅针对本次原生网表和仿真配置，不能推断器件上一定出现同样错误。

## 复跑与证据

从本目录执行以下独立步骤。各次重新仿真请换全新的输出目录。输出日志以北京时间记录。总脚本在门仿验收失败时返回 1，若仅时序样本通过而 SDF 仍未闭合则返回 2。只读核对工具退出 0 表示记录与原始证据相符。

```bash
source setup.sh
sha256sum --check --quiet all.sha256
python3 -B check.py gate
bash run.sh repeat
python3 -B check.py repeat
```

- `export.py` 分别从 `../impl/guard_115/guard/fresh11.5` 和 `../impl/guard309_115/guard309/fresh11.5` 只读打开 DCP。独立 Tcl 副本仅把周期检查改为 11.5 ns。可用 `python3 -B export.py 307 rerun307` 或 `python3 -B export.py 309 rerun309` 单独复查导出。门仿固定引用本次归档的 `export307/models`、`export309/models`。
- `suite.py` 查验新旧时钟、工程原配置、九个 RTL 源、XDC 和实现脚本哈希，并从独立节拍模型重算写拍。沿用原 `physical/gate_guard.py` 和分组读次序，按真实周期产生测试台及 `samples115.py`。没有向旧目录写入。各运行有独立 HOME 和临时目录。
- `gate.log` 为并行总日志，同时启动的行可交织。每个模式目录中的 `commands.txt`、`*.usage`、`*.log`、`inputs.sha256`、`samples.txt`、`bus.txt`、`result.json` 分别保留独立命令、耗时、原始结果和输入绑定。所用版本为 Vivado/XSim 2025.2。展开的 XSIM 43-3431 警告涉及环境变量 LIBRARY_PATH。
- [门仿汇总](gate/summary.json)、首次差异与哈希复查、[资源取样](resources.csv) 和 `all.sha256` 供交叉核验。两份 DCP 与前一批参考时钟分开列出。原 12 ns 归档清单指纹为 `32f4f104416288c80fc5abd9397fead0cf25aa0fe78452fe7fc2998ad49eef94`。
