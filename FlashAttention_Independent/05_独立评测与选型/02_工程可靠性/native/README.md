> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../../README.md)开始。

# 第三阶段原生整核网表与 SDF

本目录只使用开发样本。矩阵只认 ../physical/plan.json 指定的 r1 四线程重开 final.dcp。没有 r1 或重开失败的点记为无工件，不允许以别的线程、目标周期、网表或 DCP 填补。Vivado 2025.2 build 6299465 保留原生导出、原始 SDF 与日志。功能仿真使用 unisims_ver，时延仿真使用 simprims_ver。libraries.sha256 锁 glbl、xsim.ini、两组已编译库和几份原语源。源文件摘要不能证明编译库的具体构建方法。

## 运行和继续

已有任务运行时仅做只读核查。在本目录执行下列命令。

```bash
sha256sum --quiet -c freeze_bare.sha256
sha256sum --quiet -c freeze_shell.sha256
systemctl --user show fa05-native-main -p ActiveState -p MemoryCurrent -p MemoryPeak
tail -12 main.log
cat queue.json
find runs -name export.json -o -name annotations.json
find fixtures -name result.json | sort
```

- 若用户态服务已退出，先核对上面两份摘要、main.log 的最后一项、*.claim 的进程与任何未完目录。服务确认退出且无占用者后，可记录并移走失效的 claim。再执行 `./launch.sh main`，它会校验 libraries.sha256，仅读完成项并推进未开始项。系统服务每路 MemoryMax 9 GiB、MemorySwapMax 0。脚本准入时要求根卷余量至少 6.2 GiB、系统可用至少 13 GiB。新建 pause 空文件可在当前任务结束后暂停调度，移走它后继续。失败证据保留，已开始却未写出结论的目录会被标记 BLOCKED，须独立排查。禁止覆写事故记录。
- 默认只开 main。仅在总控与物理组确认内存和时延诊断窗口不冲突后，可创建 parallel 空文件并执行 `./launch.sh second`。第二路只取其它点，在 MemAvailable 至少 16 GiB 时启动任务。移走 parallel 则第二路处理完在途任务后退出。两路共用文件锁。每次任务开始均看 swap 与磁盘，换页异常时由总控降级并行。服务末尾若有任何样本失败、停测或缺失，队列非零退出属预期，应核对每项 result.json。
- 复现实验须在新空工作区，保持与 ../physical/ 的相对关系。拷贝本目录顶层的 py、tcl、sh、libraries.sha256 文件，执行 `source env.sh`，以 queue_native.py 的 P 顺序生成 15 点参数 TAG，执行 `python -B prepare.py $TAG` 及 `python -Bu simulate.py rtl $TAG`。核对无误后运行 `./launch.sh main`。运行期间勿启动指向相同服务名的新任务。导出的日期、绝对路径、时间戳不同，因此要保留新工件哈希并重做注释审核。
- 时延主角为 slow_max 和 fast_min。guard307_bare_11p5 无条件再跑 fast_max 与 slow_min，其余点仅在两主角都无样本失败时扩展。若某点没有原生终点，不自动切换到其它实现。queue.json 表示下一项或停测原因，ALL_RAN 只表示已跑完所需角。每一步进程命令与退出值在 commands.txt，各步 stderr 合入相应日志，usage 给出峰值 RSS。结束后仅清理可重建的 xsim.dir 缓存，内部文本日志先另存 cache_logs。

## 验收和证据界限

runs/点/models 含 post_func.v、post_time.v、post_time.sdf、post_time_fast.sdf、ff.tsv 及输入 DCP 哈希。write_verilog 的 timesim 关闭网表自注，xelab 仅一次按 /check_course/dut 回注，三开关为 `-transport_int_delays -pulse_int_r 0 -pulse_r 0`。audit/annotations.json 对照内部连线与叶单元、FF 触发沿及建立保持条目、阵列低 16 位 A/B、同物理位置 WIDTH/PERIOD 和直接控制输出。audit.done 为核对程序退出值。退出 0 仅代表形成统计，仍须读检查项及未闭合字段。若 SDF 文本不闭合、必要检查或运行时逐弧覆盖未证、主角失败、缺角，任一均阻止签核。SAMPLES_PASS_ONLY 永远只表示该样本通过。

fixtures/点/rtl 与 func、各角保留各自的测试台输入副本、命令、日志、样本、回读和独立结果。裸核沿用二期开发短组。四个 Wide 等峰完成帧依次为 0、147、2、1232，另在 1232 前中断 ID 569 第 127 拍。BASE2 去掉 147，按其独立整数算法双核对。对应总线 1150 或 894 拍，回读 2048 或 1536 字。九源均显式 EXP_MODE=1。壳测试仅通过主机端口访问，先中断 569，再完成上述四帧，必须接收 7680 写、2048 读。原壳 II 为 2048+C，重叠壳按峰值 II 2048，含完成沿首读与下次完成前一拍尾读。仅证明这些主机流量，不涵盖核内逐网、其它节拍契约或所有停顿。

时钟自 168000 ps 开始，22 个上升沿后 2 ns 解除复位。启动与主机输入均在沿后 2 ns。裸核的教师 SRAM 为组合读、正沿写，读数据随地址变化。输入与输出的独立 2 ns 预算没有证明完整板级往返裕量。B 为沿前 2 ns，E 为沿上。裸核每行依次为相位、时间 ps、rst_n、start、busy、done、wr、en、addr、wd、rd；壳每行为相位、时间 ps、rst_n、start、host_en、host_we、host_addr、host_wdata、busy、done、host_ready、host_rdata。空闲地址 X 留痕，不按有效访问报错。在 B 与 E 独立核对控制、有效地址和相应方向的数据。precheck/ 保留首版 RTL 自检的拒绝样本，其最后一个空闲 B 与结束同刻，无配对 E，故严格检查器拒绝。最终台仅把结束延至该 E 后 1 ps，且将 E 日志在 Fatal 前记录。旧激励与期望未更改。

check.py 同时要求无负面日志、预期完成标志唯一、计数、逐拍控制、总线、字数、B/E 相位与 RTL 一致。模拟器返回 0 但 Fatal、违例、未知有效值、漏帧、错字均是失败。展开时只接受已知的 XSIM 43-3431 环境警告，仍保留原文。所有变更局限本目录，不使用保留样本，不覆盖原始档案。

## 直接输出弧的抽查

运行 `source env.sh` 后执行 `python -B direct.py`，只读每个已完成角。审计程序从网表重建 busy、done 的驱动和触发器时钟，只有在 C 直接取顶层 clk 且 SDF 有 C→Q 时，才用三元组所选的上升延时对照 BUSY_RISE、DONE_RISE 的实测相位。无事件或无法核对均给 null。该项最多覆盖这两个控制输出已触发的上升弧，既不能证明互连延时正确，也无法证明全部建立保持和周期脉宽检查已动态启用。

## 双路与 307 首轮交叉核验

2026-12-27 09:58:50 起开放第二路，服务名 fa05-native-second，冻结队列和判据不变。双路时 queue.json 可能把另一服务已领取、尚未写出结果的点瞬时标为 BLOCKED_SIM 或 BLOCKED_EXPORT。使用 `source env.sh` 后执行 `python -B status.py`，先看实际 claim、持锁进程和主次日志的领取次数，再判断异常。运行中只读检查。结果以各点工件和 result.json 为准。

`python -B confirm307.py` 只读检查首轮 guard307 裸核 11.5 ns 同一工件的四角结果，结果见 confirm307.json，运行时控制输出见 direct307.json。裸核功能通过，四个时延角均在第 2 拍出错。主角与二期记录的逻辑层级内线/单元签名及首段 13 个边界、首笔总线完全一致，原始 DCP 文件摘要不同。新采样器在 Fatal 前还保留第 14 个沿上样本，故可直接比对 B 与 E。busy 的 FDRE C→Q 上升延时跟随四个所选字段，done 未触发。该结果不证明其它原语、INTERCONNECT、检查项或板级行为。无时延签核。
