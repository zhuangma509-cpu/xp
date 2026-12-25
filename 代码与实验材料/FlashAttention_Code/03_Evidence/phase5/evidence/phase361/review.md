# FlashAttention 阶段 3.6.1 复核报告

## 1. 结论

- **V4-RH LUT 10 ns：通过（PASS）**。分支 A 在真实负裕量输入上执行 `phys_opt_design -directive Default`，实际修改了网表，独立进程重开结果 DCP 后 WNS **+0.063 ns**、TNS 0、setup 失败 **0/67957**；WHS +0.018 ns、hold 失败 0、pulse 失败 0；均为 post-route 实测。
- **V3 LUT 同策略对照 E：失败（FAIL）**。命令已实际执行并发生改动，但 WNS **−0.584 ns**、TNS −12.595 ns、setup 失败 **66/67513**，仍不满足 10 ns。
- **V4-RH BASE2 同策略对照 F：通过（PASS）**。WNS **+0.008 ns**、TNS 0、setup 失败 **0/68333**。
- 预置的旧分支（Phase 3.6 `V4-RH_lut_10ns_physopt_post_place`）确认为 **SKIPPED / NO_CHANGE / FAIL**，未被用作本轮输入。
- A 的复演（全新进程、同一原始输入 DCP、同一命令）报告与时序/资源/路径结果一致，均为 PASS；两次结果 DCP 文件字节 SHA 不同，因此不以字节变化单独作为改动证据。
- **建议保留 V4-RH 的 10 ns 通过档**（主线优先 LUT 10 ns 方案 A；BASE2 10 ns 方案 F 同样通过，可并列保留）。若项目方要求保守回退，Phase 3.6 的 11 ns 原始通过档保持不动。
- 本结论只针对冻结的 OOC 物理边界与配置，不代表上板、实测 Fmax 或功耗收益；不进入阶段 4。

## 2. 原分支跳过证据与重开起点

Phase 3.6 原工程中的旧分支 `V4-RH_lut_10ns_physopt_post_place`（原目录不在本包内，避免重复归档 DCP）的非 DCP 证据已只读复制到本包 `runs/old_branch_physopt_post_place/`。其原始 `vivado.log` 与节选 `physopt_skip_excerpt.txt`：

- 第 3728 行：`Command: phys_opt_design -directive Default`
- 第 3732 行：`INFO: [Vivado_Tcl 4-383] Design worst setup slack (WNS) is greater than or equal to 0.250 ns. Skipping all physical synthesis optimizations.`
- 第 3733 行：`INFO: [Vivado_Tcl 4-232] No setup violation found. The netlist was not modified.`
- 第 3736 行：`phys_opt_design completed successfully`

该分支布局后 WNS 为 +0.509 ns，满足自动跳过条件；最终 route WNS −0.055 ns、1 个 setup 失败端点，仍为 FAIL。因此该旧分支只保留为跳过证据，**不作为本轮输入**；其 `post_place_physopt.dcp`（SHA `1d297cff…`）也明确排除在输入之外。

本轮 A 的输入是冻结的默认 `V4-RH_lut_10ns/route.dcp`，SHA-256 `16f8ec025f48d1d164f4b59a91ef8fbe6af7a7a1e991d3e0a97b929bbd882738`。进入实验前的只读核验见 `runs/preflight/baseline_verify361.json`：冻结源文件 55 项校验通过、Phase 3.6 的 16 条原始 DCP 哈希一致、所需本地只读副本 12 项一致；A/REPLAY/E/F 输入 DCP 运行前后 SHA 均未变化。默认恢复不需要执行（0/3 组）。

## 3. 分支与三项状态

`command_status` / `change_status` / `timing_status` 严格区分，完整表见 `reports/trials361.csv`。

| 分支/记录 | 输入/命令 | command_status | change_status | timing_status | 说明 |
|---|---|---|---|---|---|
| 旧分支 | 旧 place 后 `phys_opt_design -directive Default` | SKIPPED | NO_CHANGE | FAIL | 4-383 自动跳过；route WNS −0.055 ns，非本轮输入 |
| A | V4-RH LUT route.dcp；`phys_opt_design -directive Default` | EXECUTED | CHANGED | PASS | WNS +0.063，0 失败端点 |
| B | V4-RH LUT 原 route.dcp；`phys_opt_design -directive Explore` | NOT_RUN | NA | INCOMPLETE | A 严格通过后按停止规则不启动 |
| C | V4-RH LUT place.dcp；`route_design -directive Explore` | NOT_RUN | NA | INCOMPLETE | 同上 |
| D | V4-RH LUT opt.dcp；`place_design -directive Explore` 后 `route_design -directive Default` | NOT_RUN | NA | INCOMPLETE | 同上 |
| REPLAY_A | 原始输入 route.dcp；同 A 命令 | EXECUTED | CHANGED | PASS | 重演报告一致，DCP 字节 SHA 与 A 不同 |
| E | V3 LUT route.dcp；同 A 命令 | EXECUTED | CHANGED | FAIL | WNS −0.584，66 个失败端点 |
| F | V4-RH BASE2 route.dcp；同 A 命令 | EXECUTED | CHANGED | PASS | WNS +0.008，0 失败端点 |
| G | RTL `pending_row` `(* max_fanout = 64 *)` 实验（计划项） | NOT_RUN | NA | INCOMPLETE | **G_NOT_TRIGGERED**：A 已通过且 A–D 并非全部失败；未建 V4-RH-G、未跑仿真 |
| 默认 DCP 恢复 | 仅当 DCP 缺失时启用 | NOT_RUN | NA | INCOMPLETE | 不需要；默认恢复 0 组 |

新增策略/复演运行数为 **4**（A、REPLAY_A、E、F），未超过 7 次上限；E/F 各 1 次，并行复演 1 次；无重复抽样或第二轮结构重构。

## 4. 主线 A：实际改动、最差路径与复演

### 4.1 实际改动证据

A 在 `runs/A_V4-RH_lut10_route_physopt_default/vivado.log` 的 `P361_BEGIN_PHYS` 段有明确搜索与修改记录（节选见 `physopt_actions.txt`）：

- 进入时 WNS −0.055 / TNS −0.055；结束后 WNS +0.063 / TNS 0.000。
- 日志 32-710 指出对 `u_core/u_backend/u_vpu/g_mul[7].u_mul_i_32_comp` 进行逻辑变换；32-735 对 `u_mul_i_69_n_0` 优化有效。
- 工具摘要：`WNS Gain 0.118 ns`、`TNS Gain 0.055 ns`、`Added Cells 0`、`Removed Cells 0`、`Optimized Cells/Nets 1`、`Dont Touch 0`、`Iterations 1`。没有 4-383/4-232 跳过消息。

只读输入/输出探针 `runs/supplement_A_input/supplement_info.tsv` 与 `runs/supplement_A_result/supplement_info.tsv` 给出具体网表差异：

- 旧 `g_mul[7].u_mul_i_32`（LUT5，SLICE_X53Y83）变为 `u_mul_i_32_comp`（LUT6，同一 SLICE_X53Y83）；
- 旧 `g_mul[7].u_mul_i_69`（LUT6，SLICE_X52Y83）变为 `u_mul_i_69_comp`（LUT5，同一 SLICE_X52Y83）；
- 受影响网络 `u_mul_i_69_n_0` 的驱动由 `u_mul_i_69/O` 改为 `u_mul_i_69_comp/O`，负载由 `u_mul_i_32/I0` 改为 `u_mul_i_32_comp/I4`；`g_mul[7].x_lane[3]` 驱动改为 `u_mul_i_32_comp/O`，负载仍为 `g_mul[7].u_mul/x[3]`；这两个网的 `ROUTE` 属性保持原值。
- 因此 A 的 `CHANGED` 由工具统计、日志和输入/输出 cell/net 探针共同支持；`Added Cells 0` 是工具摘要口径，实际是 LUT5/LUT6 功能的改名/互换及引脚重排，资源总数未增加。

### 4.2 最差路径与近临界端点

所有数字来自新进程重开结果 DCP 的报告；逐端点详见 `reports/endpoints361.csv`，跟踪路径详见 `reports/tracked_paths361.csv`。

- 当前全局最差：`u_core/u_backend/pending_row_reg[0]/C` → `u_core/u_backend/u_vpu/g_mul[5].u_mul/lo_reg/B[4]`，slack **+0.063 ns**，7 级逻辑，数据延迟 7.962 ns（logic 1.386 ns / route 6.576 ns，route 82.592%）；源网络 `pending_row[0]` 扇出 114。
- 第二条近临界：同源到 `g_mul[6].u_mul/mi_reg/B[3]`，slack **+0.068 ns**，7 级，7.956 ns。A 只报告了这 2 个 `<0.10 ns` 的 setup 端点，均为正裕量。
- 原最差路径 `pending_row_reg[0]/C` → `g_mul[7].u_mul/lo_reg/B[3]` 从 **−0.055 ns** 改善到 **+0.654 ns**，逻辑级数 7 → 6，数据延迟 8.074 → 7.365 ns（原报告布线 6.688 ns）。节点改名/端点映射已由上述探针说明。
- 唯一端点分档（setup）：slack <0 为 **0**，0≤slack<0.05 为 **0**，0.05≤slack<0.10 为 **2**；hold 无失败端点（WHS +0.018 ns，THS 0，失败 0/67957）。

### 4.3 复演一致性

`REPLAY_A` 使用同一原始输入 DCP、同一命令在新的 Vivado 进程中运行：

- 日志同样显示 32-710/32-735 及 `WNS Gain 0.118 / TNS Gain 0.055 / Optimized Cells/Nets 1`；
- 重开报告 `runs/reopen_REPLAY_A_result/` 与 A 的 WNS/TNS/WHS/THS/WPWS/资源/路径值一致（WNS +0.063，最差端点相同，近临界端点仍 2 个）；
- 两者输出 DCP 字节 SHA 不同：A 为 `94b279c6…`（大小 15,974,775），复演为 `2b3d9152…`（大小 15,978,761）。结论为**报告与验收指标一致，二进制文件不完全相同**；未把文件字节差异当作设计改变或时序成功依据。

## 5. 同策略对照 E 与 F

### 5.1 对照 E（V3 LUT 10 ns）失败原因

- 输入 V3 默认 route.dcp SHA `da537fdc…`；执行同一 `phys_opt_design -directive Default`。
- 命令实际执行且有修改日志：32-745 警告 WNS 低于 −0.5 ns；32-735 对 `out_f[0]` 与 `sram_addr[86]` 相关网络产生优化；摘要 `WNS Gain 0.037 ns`、`TNS Gain 0.633 ns`、`Optimized Cells/Nets 2`、`Added 0`、`Removed 0`、`Iterations 1`。输出 DCP SHA `b656437c…` 与输入不同；因此为 EXECUTED + CHANGED，但 4-745 也说明负裕量过大、后布线优化空间有限。
- 结果：WNS **−0.584 ns**、TNS **−12.595 ns**、setup 失败 **66/67513**；WHS +0.021 ns、hold 失败 0、WPWS +3.750 ns、pulse 失败 0；布线 36264/36264、0 错误、无阻断 DRC。
- 失败端点分解（66 个唯一端点，见 `reports/endpoints361.csv`）：
  - 33 个 `fifo_f_reg[3][0]/C` → `sram_addr[*]`（worst −0.584 ns）；
  - 8 个 `u_loader/cur_kind_reg[1]/C` → `sram_en[*]`（worst −0.470 ns）；
  - 18 个 `pending_row_reg[1]/C` → `u_vpu/g_mul[*].u_mul/lo_reg/B[*]`（worst −0.164 ns）；
  - 7 个 `FSM_sequential_state_reg[2]/C` → `u_array/.../c_out_reg`（worst −0.129 ns）。
  失败从原本的 SRAM/VPU 混合网络迁移并扩大，没有形成可用结果；主要矛盾在 `out_f`/`sram_addr`/`sram_en` 读使能与地址选择网络，不能只归因于单个 `pending_row` 引脚。
- 原 V3 最差路径 `fifo_f_reg[7][0]/C` → `sram_addr[21]` 改善为 −0.369 ns，但新最差变成同类的 `fifo_f_reg[3][0]/C` → `sram_addr[21]`（−0.584），TNS 仍显著为负。
- 逐端点 slack 之和为 **−12.596 ns**，与报告 TNS −12.595 ns 存在 **0.001 ns** 舍入差；physopt 日志最后打印 TNS −12.613 ns，与新进程重开报告的 −12.595 ns 相差 **0.018 ns**，两者均已保留并在此说明，不据此宣称通过。
- 受控定向路径：SRAM 输出 −0.584 ns、sram_addr −0.584 ns、sram_en −0.470 ns、sram_wdata +0.214 ns；`h_fifo` +1.969、`loader_addr` +8.191、`top_inputs` +2.409；`h_head_out`、`loader_out` 无匹配路径。V3 默认 SRAM 输出原为 −0.621 ns，E 后为 −0.584 ns（未继续恶化，但仍未修复）。

### 5.2 对照 F（V4-RH BASE2 10 ns）通过及硬件代价

- 输入 V4-RH BASE2 默认 route.dcp SHA `ff336066…`；执行同一策略 A。
- 日志：32-710 对 `g_mul[0].u_mul_i_84_comp` 逻辑变换；32-735 对 `u_mul_i_104_n_0` 优化；摘要 `WNS Gain 0.030 ns`、`TNS Gain 0.022 ns`、`Added 0`、`Removed 0`、`Optimized Cells/Nets 1`、`Iterations 1`。输出 DCP SHA `88f44eb2…`。
- 结果：WNS **+0.008 ns**、TNS 0、setup 失败 **0/68333**；WHS +0.008 ns、hold 失败 0、WPWS +3.750 ns、pulse 失败 0；布线 38109/38109、0 错误、无阻断 DRC。
- 当前最差：`a_arr_reg[1][7]/C` → `g_mul[4].u_mul/lo_reg/A[5]`，+0.008 ns，6 级，7.829 ns（logic 1.200 / route 6.629，route 84.672%）；`g_mul[0].u_mul_i_84_n_0` 网络扇出 128；唯一 `<0.10 ns` 端点即此 1 个。
- 原最差 `d_rescale_issued_reg/C` → `g_mul[4].u_mul/lo_reg/A[5]` 从 −0.022 ns 改善到 +0.168 ns（6 级，7.860 → 7.671 ns）；SRAM 输出维持 +0.367 ns，未重新恶化。
- 输入/输出探针 `runs/F_V4-RH_base2_10ns_route_physopt_default/netlist_diff_probe/F_in.txt`、`F_out.txt` 证实实际网表变化：旧 `u_mul_i_84`（LUT6，SLICE_X35Y109）改名为 `u_mul_i_84_comp`（LUT6，同 SLICE）；新增两个 LUT3 复制单元 `u_mul_i_104_comp`、`u_mul_i_104_comp_1`（均 LOC=SLICE_X35Y110），其输出 `_104_n_0_repN`/`repN_1` 仅驱动 `_84_comp` 的 I4/I5；旧 `u_mul_i_104`（LUT5，SLICE_X34Y109）保留，原网负载由 3 降为 2。资源统计 LUT 总数 **15791 → 15793（+2 个 LUT3 logic）**，FF 24373、BRAM36 等效 4、DSP 80 不变；工具摘要 `Added Cells 0` 与探针对比需按上述实际差异解释。**F 相对输入的额外硬件代价为 +2 LUT3。**

### 5.3 对照总表（post-route，10 ns）

| 配置/分支 | WNS/TNS (ns) | setup 失败 | WHS (ns) | LUT | FF | BRAM36 等效 | DSP | SRAM 输出最差 (ns) | 结论 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| V3 LUT 默认（Phase 3.6） | −0.621 / −13.229 | 66 | +0.021 | 14647 | 24015 | 4 | 80 | −0.621 | FAIL |
| V3 LUT E（同策略） | −0.584 / −12.595 | 66 | +0.021 | 14647 | 24015 | 4 | 80 | −0.584 | FAIL |
| V4-RH LUT 默认（Phase 3.6） | −0.055 / −0.055 | 1 | +0.018 | 14853 | 24237 | 4 | 80 | +0.615 | FAIL |
| V4-RH LUT A（同策略） | **+0.063 / 0.000** | **0** | +0.018 | 14853 | 24237 | 4 | 80 | +0.615 | **PASS** |
| V4-RH BASE2 默认（Phase 3.6） | −0.022 / −0.022 | 1 | +0.008 | 15791 | 24373 | 4 | 80 | +0.367 | FAIL |
| V4-RH BASE2 F（同策略） | **+0.008 / 0.000** | **0** | +0.008 | 15793 | 24373 | 4 | 80 | +0.367 | **PASS** |

A/REPLAY/F 的 `LUTRAM=264`、`SRL=132`、`LUT as Memory=396`、`RAM32M=66`、`RAMB36E1=4` 均与对应输入相同。资源上限约束满足：LUT 14853/15793 ≤20800，FF 24237/24373 ≤41600，BRAM36 等效 4 ≤50，DSP 80 ≤90。

## 6. 约束、路由与证据层级

- 所有 trial 使用 Vivado 2018.1、`xc7a35tcpg236-1`、`flash_attention_top`、`out_of_context`、`flatten_hierarchy none`、`general.maxThreads=4`；加载 DCP 后不额外 `read_xdc`/`create_clock`。约束核对日志 `P361_CONSTRAINTS`/`P361_REOPEN_CONSTRAINTS`：`part=xc7a35tcpg236-1`、`period=10.000`、`clocks=1`、`hd_clk_src=BUFGCTRL_X0Y16`、`ports=402`、`outputs=227`、`inputs=175`；`route_clocks.rpt` 仅 `clk` 10.000 ns；`route_exceptions.rpt` 例外数为 0。
- A/REPLAY/E/F 的重开报告均有：`route_status` routable=routed 且非零、routing errors=0；`route_check.rpt` 全部 16 项检查计数为 0（含 no_clock、unconstrained_internal_endpoints、loops 等）；`route_drc.rpt` 仅 7 类 Warning 共 391 条（CFGBVS-1:1、CHECK-3:1、DPIP-1:224、DPOP-1:80、DPOP-2:64、REQP-1839:20、RTSTAT-10:1），Error/Critical/阻断为 0。
- 详细导出：每个重开结果含前 50 条 setup（`route_paths_max.rpt`）、前 20 条 hold（`route_paths_min.rpt`）、全量负裕量与 `<0.10 ns` 近临界 CSV、逐路径明细、异步检查及定向 SRAM/输出/顶层路径报告；逐端点明细见 `reports/endpoints361.csv`、跟踪路径见 `reports/tracked_paths361.csv`、状态指标见 `reports/metrics361.csv`。setup 与 hold 分开；所有通过结果 hold 失败为 0。
- 边界数量核对：A/REPLAY setup 67957 / hold 67957 / pulse 24905，E 67513 / 67513 / 24683，F 68333 / 68333 / 25041，均与各自输入一致；没有删除检查或放宽约束。F 的布线网数 38107→38109（+2），与探针发现的 +2 LUT3 复制单元对应；A/REPLAY/E 的布线网数与各自输入一致。
- 功能证据层：对冻结 Phase 3.6 zip（SHA-256 `3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae`，4623 条，无重复/不安全路径）重新解压；`verify_manifest36.py` rc=0；`qa36/check36.py .` 输出 `OK: 106 evidence rows`（V4-RH 82、V3 8、V4-R 8、V4-H 8）；12/12 原 `compare36.py` 对重跑通过且 `cycles.csv`/`rtl_output.mem` 字节一致（明确标为旧证据复核，不是新整机仿真）。
- 推荐原版 RTL 的新鲜冒烟（独立解压根，Icarus + XSim）：V4-RH LUT 官方样例 1059 拍、512 字零差异、官方 golden PASS；V4-RH BASE2 压力 1233 拍、monitor PASS、512 字摘要与 `qa36/vectors.csv` 的 `base2_sha` 一致（压力用例不跑官方 golden TB 是该脚本既定行为，已用 monitor + 独立 512 字摘要核对；4 项均 PASS）。证据在 `runs/functional_recheck/`。**RTL 冒烟只证明原版 RTL 行为与周期，不证明实现网表全部行为；物理结论仍以 post-route DCP 报告为准。**
- 固定拍数口径：样例 1059 拍，BASE2 压力 1233 拍；11 ns 下样例 11.649 µs，10 ns 下 10.590 µs。只有实际 10 ns PASS 后才引用时钟档位之比 1.10 倍及计算时间减少约 9.09%；同档同频两版执行时间没有差异。

## 7. 推荐与未决事项

- **推荐**：保留 V4-RH LUT 10 ns（方案 A，WNS +0.063 ns）作为主线推荐版本；V4-RH BASE2 10 ns（方案 F，WNS +0.008 ns）也通过，可作为第二模式候选。两者保持原冻结 RTL、1059 拍计算周期、端口/器件/约束不变。
- **余量偏小**：A 仅 +0.063 ns（最差端点仍是 `pending_row[0]` 高扇出控制源，扇出 114；近临界仅 2 条）；F 仅 +0.008 ns（最差端点已迁移到 `a_arr_reg[1][7]` → `g_mul[4]`；`_84` 相关网扇出 128）。这均是单次 OOC 流程结果，不能外推到板级、其他布局种子或所有输入模式。
- **未触发项**：B/C/D 因 A 首次严格通过后按停止条件未运行；G 因主线已通过且 A–D 并未全部失败，记录 `G_NOT_TRIGGERED`，没有新建 V4-RH-G、没有属性补丁/仿真，不能推断该属性一定有效或无效；默认 DCP 恢复 0 组；未扫描其他频率，未继续做第二轮结构或 RTL 重构。
- **证据口径**：E 的 TNS 逐端点求和 −12.596 vs 报告 −12.595（0.001 ns 舍入差），physopt 日志 −12.613 vs 重开报告 −12.595（0.018 ns 差异）；A 与 REPLAY 的 DCP 字节 SHA 不同但重开报告一致；F 工具摘要 Added Cells 0 与实际 +2 LUT3 复制单元的差异已由网表探针记录。相关辅助探针首次 Tcl 引号错误和功能复核检查器初版误判压力用例已修正/重跑，最终证据均为成功版本；这些是证据工具问题，不是新增策略试验。
- **不宣称**：不上板、不报告实测 Fmax、不报告功耗收益、不将 Phase 3.6 的 11 ns 自动当作本轮重新验证的 11 ns、不将本包作为阶段 4 开工包。

## 8. 关键文件索引

- 结论与命令：`README.md`
- 尝试与状态：`reports/trials361.csv`、`reports/metrics361.csv`
- 逐端点与路径：`reports/endpoints361.csv`、`reports/tracked_paths361.csv`
- DCP 身份与保留：`reports/dcp361.csv`
- 各实验原始 before/after、命令、重开、补充与日志：`runs/`
- 冻结源/输入核验：`runs/preflight/`；旧分支跳过：`runs/old_branch_physopt_post_place/`
- 功能复核与冒烟：`runs/functional_recheck/`
- 脚本与约束：`scripts/`、`constraints/`、`manifests/`
