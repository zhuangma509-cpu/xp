> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../../README.md)开始。

# 联合候选的独立物理复测
[重开表](impl.csv)与未完成项路径相对 04_联合优化。nine 是按 synth.f 顺序拼接九个哈希原字节的 SHA256。result_dcp 对应 dcp_dir/result.dcp。archive 为历史只读对照，new 为新建，replay 为同输入复跑。functional 指向同源 RTL 证据。driver.log 里的 FINISHED 只代表流程完成，重开时序另看 STA。dcp_dir 下有 console.log 和 reopen/route_{timing,util_hier,paths_max}.rpt。
Vivado 2025.2 build 6299465，xc7a35tcpg236-1，EXP_MODE=1，BUFGCTRL_X0Y16，线程上限 4，层次保留，默认指令。非时钟输入和全部输出 min/max 均 2 ns，单时钟，未放宽路径。换周期只改 XDC 周期与 Tcl 时钟断言，综合至重开均核时钟。p14 是固定目录名。各结果仅适用表列新建或历史 DCP，未穷扫、无 Fmax。
LUT 含 LUTRAM 和 SRL。max50 是前 50 条建立路径，主机、分库优先，其余按终点分组。裸核另核 64 个阵列 DSP 的 2,048 个活动输入位。裸核扩展与壳级默认 DRC 计数不可横比。未定位分区端口，不能外推板级或 SDF。
- ecoPlain14 重建与旧证据前四阶段的资源、时序和最差路径摘要一致，路由末校验和均 1d37356ed，route.dcp 字节不同。重开仅归新 DCP。与 eco 仅 div.sv 不同，除法 2,690 对 1,732 LUT，整核 9,311 对 8,297 LUT。rapid 裸核 12 ns 建立失败 51 端点，guard6 历史裸核 12 ns 通过。
- [分段核](../split/findings.md)与旧 rapid、guard6、exact320 分列。guard307 除法单元 math[2] 的 step1→13 在 12 ns 最紧。guard309把除法从六级调为八级，同步活跃位和标签，第 183 拍提交、194 首写、309 完成。12 ns WNS 从 +0.330 提至 +0.765 ns，最紧路径转为 step15→packdata，次紧 busy→sram_wdata 为 +0.779 ns。据此追加 11.5 ns 定点对照，307/309 均重开通过，前者快 23 ns、少 343 FF，后者多 0.249 ns 建立余量。
- 首轮 g309 增强仿真后的比对误把不同周期派生的最后 12 个恢复帧当作同一输入，保留[原版](g309/retime_original.py)。按 ID 核对和原计划重放确认 1,233 冷启、1,341 完成帧共 686,592 个增强输出字、66 个定向帧和 678 个共有扫复位帧逐字一致。309 扫 308 个沿两相共中断 616 次，均立即恢复。修正后的 retime.py 全量重放按帧 ID 复核通过。错位与平局负例均被抓获。
- 同容量 4 KiB 八库，原壳新台在上升沿后 2 ns 送，下一沿前 2 ns 和沿上检查。[分段核五帧](splitStreams/summary.json)的 II 为 2,352/2,355/2,352 拍。[重叠壳](../overlap/findings.md)改变主机契约，按次序和期限读旧 O，STRICT=0/1 各五帧的 II 为 2,048/2,049 拍。单帧计算拍数另列。[fast 外层 127](outer127/README.md)保留异常记录与独立复跑，重放外层退出 0。11.5 ns 两台用整数 ps，半周期 5,750 ps，相位 ±2 ns。guard6 重叠壳重开 +0.140/+0.008 ns，II 换算 23,552/23,563.5 ns。307/309 原壳均过五帧，布线后 WNS −0.094/−0.160 ns，最差均为主机地址到读回。物优均在 HAPSPinSwap 段错误，无最终 DCP。
- [存储表](memory.csv)统一 14 ns 四线程布线后、物优前。ram_xor 四线程及单线程均在 HAPSPathLenReduct 中段错误，无最终 DCP。三项组合 9,907 LUT，按各自与 B8 的差值线性预测 10,100，少 193（逻辑 −161、LUTRAM −36、SRL +4）。不能归给特定交互。ram_flat 补测增强 1,349 帧、104 次中断，四版完成输出逐字相同。
- small4、curve各补 1,233 帧，教师台加旁观器显式指定 1，结果同历史增强台。初次 curve14、small4_14 因同名模块导入失败，改名 ram_effects.py 后在 _rebuild 目录重跑。small4 建立仅 1 ps 余量。
- exact320 和 tiny 中 default0/1 为无参数覆盖、无旁观器的原台。默认 0 样例均错 281/512 字，仅改顶层默认值一字节的 1 副本各 1,233 帧零错，同历史显式 1 冷启。查 result.json、source.json、id0/sim.log、log.gz。副本无新 OOC，不继承 DCP。
从 04 运行。前几行只读复核，后续按需重建，使用未占用的英文目录名隔离 HOME 与 TMP。命令原文见各 driver.log 第二行。新增重开会被 report.py 识别。故障表只审计本轮保留的四个现场。match309、negative、g309_ooc、half_ns、flat_ooc 均以保留的初次原始证据为输入。launch.sh 等待资源后执行 start.sh。
~~~bash
source ../../fpga/env.sh
export OPENBLAS_NUM_THREADS=1
python3 -B recheck/impl/report.py | diff -u recheck/impl/impl.csv -
python3 -B recheck/impl/ram_effects.py | diff -u recheck/impl/memory.csv -
python3 -B recheck/impl/faults.py | diff -u recheck/impl/faults.csv -
python3 -B recheck/impl/outer127/audit_replay.py | diff -u recheck/impl/outer127/comparison.json -
bash recheck/impl/launch.sh replayPlain verify.py ecoPlain 14
bash recheck/impl/launch.sh replayRapid verify.py rapid 12
bash recheck/impl/launch.sh replayShell shell.py guard6 12
bash recheck/impl/launch.sh replay307Shell fractional_shell.py guard 11.5
bash recheck/impl/launch.sh replayFastOverlap overlap.py fast 14
bash recheck/impl/launch.sh replayGuardOverlap overlap_guard.py guard 12
bash recheck/impl/start.sh replayStreams stream.py
bash recheck/impl/launch.sh replayFast split.py fast 304 14
bash recheck/impl/launch.sh replayExact split.py exact 304 14
bash recheck/impl/launch.sh replayGuard split.py guard 307 12
bash recheck/impl/start.sh replay309 retime.py
bash recheck/impl/start.sh replayCompare match309.py
bash recheck/impl/start.sh replayMutants negative.py
bash recheck/impl/launch.sh replay309Core g309_ooc.py guard309 12
bash recheck/impl/launch.sh replay309Target half_ns.py guard309 11.5
bash recheck/impl/launch.sh replay307Target half_ns.py guard 11.5
bash recheck/impl/launch.sh replay309Shell fractional_shell.py guard309 11.5
bash recheck/impl/launch.sh replay6Overlap fractional_shell.py guard6 11.5
bash recheck/impl/start.sh replaySmall verify.py small4 teacher 3
bash recheck/impl/start.sh replayCurve verify.py curve teacher 3
bash recheck/impl/start.sh replayTiny bind.py tiny 3
bash recheck/impl/start.sh replayExact320 bind.py exact320 3
~~~
