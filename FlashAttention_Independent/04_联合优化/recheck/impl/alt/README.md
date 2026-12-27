> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../../../README.md)开始。

# 307 拍原八库壳的隔离恢复

**11.5 ns 下生成了可重开的 DCP，建立时序仍未通过。** 此诊断不计入 [原重开表](../impl.csv)。原故障仍为 NO_FINAL，默认物优在 HAPSPinSwap 调用路由时中止。新实现仅沿用原有五帧 RTL 的同源证据，未做新门仿或板测。

1. 从 原布线检查点 逐字节复制，哈希见 inputs.json。直接重开，不重复综合和布线。设备、32 入 19 出、时钟、BUFG 位置、2 ns 输入输出 min/max、四线程上限均沿用原实验。
2. 按 本机 Vivado 2025.2 帮助 第 123 至 146 行，显式指定优化项会停用其余隐含默认项。使用 `phys_opt_design -placement_opt -routing_opt`，未选引脚交换、重构和关键单元复制。另加重开前的最初报告，完整 Tcl 差分 可查。较早的 help/query.tcl 未打印帮助返回文本，manual/manual.tcl 已显式打印。
3. 日志显示执行成功，关键路径优化 1 次，实际优化单元或网数为 0。物优开始及结束校验和均 1a9d521b0。原布线、布线文件重开、替代物优后和新 result.dcp 重开四组时序、资源一致。新 DCP 与输入文件的 SHA256 各自记录。
4. [复核](summary.json)显示建立 WNS −0.094 ns、TNS −0.239 ns，五个失败端点含 4 条主机到读回路径和 1 条内部除法路径。保持 WHS +0.007 ns。物优避开崩溃后仍不能认定满足 11.5 ns。不同优化集合同时变化，无法归因到单一工具选项。

从 04 执行下列命令。前三行只读复核，最后一行使用全新英文目录名重放。
~~~bash
source ../../fpga/env.sh
export OPENBLAS_NUM_THREADS=1
python3 -B recheck/impl/alt/verify_recovery.py | diff -u recheck/impl/alt/summary.json -
bash recheck/impl/alt/run.sh reproduce307
~~~
