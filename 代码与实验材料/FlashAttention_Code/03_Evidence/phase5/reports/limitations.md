# Phase 5 限制、未验证项与边界说明

## 数据与证据边界

- 冻结基线未改动：`FlashAttention_Phase4C_Review.zip`、4B/3.6/3.6.1/4A 等历史归档保持原样；主系统 V4-RH 的正式 RTL、官方 TB/SRAM/Golden 和验收阈值未改。本包证据是紧凑副本/摘录，不是重新运行全部 106 个回归。
- 现有 phase36 trace 只有 E0/E1、P=C=1、normal/stress 四组；其余 12 个 P/C×Exp×profile 组合是 Phase 5 用同一 V4-RH 项目/TB/输入参数补采的 Icarus 内部探针。12 个补采均检查同模式 Golden 512 输出、phase36_matrix 周期（全 PASS，首错无），日志在 `runs/supp_traces/` 与 `evidence/traces/supp/`。补采不改变正式 RTL，也不声称复跑了 106 个回归。
- 所有 trace 周期是现有 monitor 的 start-to-done 采样；`time_us_at_10ns` 等时间只在对应已通过 OOC 10ns 的点给出参考换算，不代表板级实测，也不代表所有模型时钟可达到。没有板级、功耗、Fmax 实机结论。
- 真实外部总线节拍由 addr/en/wr_mode 判定（有效 en=0xFF），不是用 loader_loading 直接当总线；loader_loading 等内部状态另列。物理节拍 384 beats（320 读 + 64 写，6144 B）与逻辑唯一字 2048（4096 B）不同，K/V 跨 Q 组重复读取由地址/loader kind 标记验证；未用 4096 B 替代 6144 B。

## 模型与理论限制

- 离散事件模型只有一个：`scripts/phase5/model_scheduler.py`。服务时长来自实测基线 E0 P=C=1 normal（1059 cycles），各 P/C 开关触发延迟（`P30–P36` 及 `P34b`）同时依据冻结 RTL 控制逻辑（`rtl/phase35/flash_attention_core_pipe.v` L558–605、L1207–1208）并在对应实测 trace（`e0p1c1` / `e0p0c0` / `e0p1c0` normal）中核对，逐项参数及行号见 `model/events_params.csv`，不随 s 缩放，没有用“拟合总周期”的自由常数。
- s=8 constrained 模型对 normal 各 P/C 开关组合（00/10/01/11，E0/E1）均与实测一致；此项属于**基于已观测 normal 服务时长和 RTL/trace 控制延迟的开关配置一致性复核**，**不是**七组独立留出验证，且 E1 与 E0 周期相同不构成独立架构变化。对 stress 仅为 `ABSTRACT_BOUNDARY`，不注入真实 stress 事件，因此欠预测 75/136/113/174 cycles（按 P/C 组合），已在 `results/model_validation.csv` 和 `results/schedule_ablation.csv` 明确报告，没有回填修正。
- 该抽象调度模型通过聚合服务时间、写出就绪偏移（+15）、写出间隔（+16）及组屏障（`max(PV1_end+72, last_write_end+2)`）近似表示后端与 FIFO，**并未模拟**每个缓存 bank、逐拍 FIFO 占用或在途额度（`corr_inflight`/`fifo_reserved`）；实际 RTL FIFO 占用证据（normal peak 7 / stress peak 16）保留在实测 trace 账本中。模型校验仅核验任务依赖顺序、外部总线读写互斥与共享阵列互斥，不声称已通过模型验证完整 FIFO/缓存容量约束；同时在 PV0/PV1 中区分 `PV prepare/wait` 起点与有效计算起点 `max(pv_start, V_done)`。
- strict serial 模型是明确的新理论控制，不是实测；s=8 strict M8=1322 cycles，必须与真实 P=C=00 的 1250 cycles 分开看。s=4 的服务时长/代理为显式公式模型，没有实测 RTL；s=16 同固定块映射因条件 DSP 256+16=272 > 器件 90 明确标为不可实现，18 行中 6 行只保留无时间依赖骨架，不编造时间。
- 数组纯峰值下界（s=4/8/16 为 1024/256/64 cycles）、外部总线下界（随 M=4/8/16 为 768/384/192 beats，等值周期下界）和并行理想下界（max）都是理想下界，不是可实现周期；s=8 实测 1059 cycles 与 256（峰值）/384（总线）的差距不能全部归为“等待”。
- M=4/16 是假设接口敏感性分析（64/256-bit），不是实际硬件接口；M=8 才是 128-bit 真实接口。s=16 活跃区域、波前代理 `k+r+c-2` 和全物理 `k+2(s-1)` 都是抽象代理/敏感性，不是 RTL 时序。
- Phase4B FP8 tile4/tile8 是独立浮点实验（DSP=0），不能与定点 s=4/s=8 的 DSP 阵列条件混为同条件资源测量；本包没有 FP16/MXFP8 测量。
- Softmax 复用 A1/A2 是解析/文本模型，没有新 HDL、没有 RTL/物理实现；A1 只给理论串行总周期区间 1119/1147，不代表实际提升，且需要接口扩展（新增 P*1 opcode/P 数据通路/存储/读带宽），不能把复用当免费；A2 不假定除法/倒数/Exp/最大比较可直接复用阵列。
- 4C 的局部 K 预处理（direct4 128 cycles，mid_pre 260 cycles）是局部帧成本，不能加到 1059 cycles 或声称整芯片 slowdown ratio；4C 是独立扩展，不并入主系统。
- K 优先遍历分析是条件性解析对照（384→320 beats、6144→5120 B，不宣称整机提速）：原 loader 三个缓存（`q_cache`/`a_cache(K)`/`b_cache(V)`，`phase2_loader_ram.v` L129–131）各为 32×128 bit = 512 B（单块、1-bit tag、单读口），在 Q 优先下 `kb1` 在 `qb0` 内覆盖 `kb0` 导致跨 Q 组重读 K/V；若改 K 优先以每块 K/V 只读一次、Q 按 K 块重读，需跨 K 块保留额外 1 组 Q 的部分在线状态，其**核心数值字段**为 `u_mem`（8960 bit = 1120 B）+ `d1_arr`（152 bit = 19 B）+ `m0`（296 bit = 37 B）= **9408 bit = 1176 B**，另需有效位、标签、控制逻辑、多路选择与可能的新增端口/缓冲（故 1176 B 不等于完整硬件成本）。此前 1400 B（`u_mem+hist_mem`，因 `hist_mem` 为 `M_U` 重缩放/合并临存，不一定需跨 K 块按 Q 组复制）及 1796 B（全后端切片复制）仅为特定存储复制估算，**不是严格下界**；没有改 RTL 或宣称 K 优先更优。
- 历史 Phase 3.5 V0/V1/V2 只使用冻结归档中已有的历史汇总/锚点；本包未重建旧工程或补造旧日志，相关缺失原始日志标识为历史汇总证据。

## 4C 已知反例与定位限制

- `fresh_wide_04` case172 row7：参考 top1 Key8/Key10 gap 2.0976、概率约 89.067%/10.933%；直接 E4 分数 gap 2878、中心化 gap 554，排序均保留但概率几乎全压到 Key8，属于“排序保留但 Softmax 权重失真”，不是赢家翻转。该行全量化 MAE 8.956466，Vref 行 MAE 8.336705，最大误差 col31 -26.220665；col28 总差 25.775955 分解为 QK-only Vref 18.940018 + V 量化增量 6.835938。`fresh_wide_02` case170 row9 才是真正换赢家（参考 Key15，中心化/首两遍翻到 Key7）。原归档中 row7 的旧归因已由修正副本和独立诊断覆盖，原归档未修改。
- 4C 200 例 oldfresh 均值 direct=0.957179、mid=0.703906；stress96 均值 direct=3.179113、mid=2.893133；Switch stress mid=2.179581 略差于 direct=2.165353；最大绝对误差 mid 252.344 大于 direct 249.836。因此不能把 4C 中间化/开关宣传为全面优于 direct 或主芯片收益。
- 原 4C 归档缺少任务书要求的 `runs/reverify/reverify_result.json`；本包从未修改的原归档重跑 `scripts/phase4c/reverify_checks.py` 得到 clean PASS（317/317 manifest，software rehash 10/10 byte match，joint_1 512 K encodings/256 scores mismatch 0），证据在 `4c_closeout/`。这证明的是原始 4C 实现/证据可复验，不等于 4C 已经被整芯片集成。
