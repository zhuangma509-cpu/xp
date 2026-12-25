# FlashAttention 阶段 3.6 工程验收报告（Review）

## 1. 结论摘要

**LUT 10 ns 未通过：四版均在完整布通后出现 setup 负裕量，未达到 100 MHz 目标；按任务书 F5，本阶段推荐保留 V3 为正式候选。** V4-RH 联合版在 10 ns 的失败端点从 V3 的 66 个降至 1 个（WNS -0.055 ns / TNS -0.055 ns），并消除 SRAM 地址/使能接口失败路径，但剩余 VPU 内部寄存器路径仍不满足 setup，且默认与 post-place `phys_opt_design` 分支均未通过；其 11 ns LUT/BASE2 虽通过，但同档 V3 11 ns 对照亦通过，因此没有可验证的通过档位提升，且 V4-RH 资源与复杂度高于 V3。主对照 10 项配置（4 项 V3 `REUSED` + 6 项新跑）及 5 项额外回退/对照/分支配置（共 15 个配置）均保留原始证据；四版功能/协议验证 106/106 PASS、逐拍差分 12/12 PASS、额外测试 35/35 PASS、生命周期 12/12 PASS。

本阶段未改变接口、时钟源、边界延迟、无时序例外、器件与 OOC 口径，未修改官方原件、阶段 3.5 原始报告和随机/失败证据。以下所有“通过/失败”均为 Vivado 2018.1 默认实现策略下 `xc7a35tcpg236-1`、`flash_attention_top`、OOC `P=C=1` 的单次完整 post-route 结果；不从上板、bitstream、功耗或单次 WNS 推导结论。

## 2. 四版本同条件 10 ns 物理对照（E1）

固定口径：Vivado 2018.1（64-bit，Build 2188600），`xc7a35tcpg236-1`，`flash_attention_top`，OOC，`P=C=1`，`HD.CLK_SRC=BUFGCTRL_X0Y16`，默认 synth/opt/place/route，单时钟 `clk`，非时钟输入（含 `rst_n`）和全部输出 2.000 ns max/min，无 false path、multicycle、异步组或其他例外，无 `DONT_TOUCH`，`MAX_THREADS=4`。

主对照共 10 项配置：4 项 V3 配置按相同 manifest/约束/工具版本复用阶段 3.5 冻结结果并标 `REUSED`（V3 LUT/BASE2 10 ns、V3 LUT 15 ns、V3 BASE2 20 ns），6 项新跑（V4-R/V4-H/V4-RH LUT 10 ns、V4-RH BASE2 10 ns、V4-RH LUT 15 ns、V4-RH BASE2 20 ns）；其余回退档、同档 V3 对照与 `phys_opt_post_place` 分支均为独立配置，单独标记、不合并进主对照。

| 配置 | 模式 | 策略 | 完整布通/路由错误/阻断DRC | WNS (ns) | TNS (ns) | 失败端点数 | 负裕量端点类别（数量，最差 slack） | 路由资源 LUT/FF/BRAM36eq/DSP | 已通过档位（已测） |
|---|---|---|---:|---:|---:|---:|---|---|---|
| V3（冻结基线） | LUT | default | 是/0/0 | -0.621 | -13.229 | 66 | sram_addr 33（-0.621）；sram_en 8（-0.470）；internal_registers 25（-0.164） | 14647/24015/4/80 | LUT 11 ns（+0.186，WHS +0.012）；LUT 15 ns（+1.588，WHS +0.015）；BASE2 11 ns（+0.092，WHS +0.003）；BASE2 20 ns（+3.149，WHS +0.005） |
| V4-R | LUT | default | 是/0/0 | -0.994 | -16.163 | 62 | sram_addr 36（-0.994）；internal_registers 26（-0.422） | 14710/24103/4/80 | 仅测 10 ns，未通过；其他档位未测 |
| V4-H | LUT | default | 是/0/0 | -0.425 | -3.397 | 8 | sram_en 8（-0.425） | 14775/24149/4/80 | 仅测 10 ns，未通过；其他档位未测 |
| V4-RH（联合版） | LUT | default | 是/0/0 | -0.055 | -0.055 | 1 | internal_registers 1（-0.055） | 14853/24237/4/80 | LUT 11 ns（+0.393，WHS +0.023）；LUT 15 ns（+1.974，WHS +0.017）；BASE2 11 ns（+0.359，WHS +0.016）；BASE2 20 ns（+4.850，WHS +0.013）；注：BASE2 10 ns 失败（-0.022，1 端点） |

补充口径：
- 四版及所有通过项均满足：完整路由（fully routed）、路由错误=0、无阻断 DRC、`check_timing` 12 项无问题、约束覆盖完整、setup/hold/脉宽/异步恢复移除检查无失败，setup WNS>=0 且 TNS=0（失败项仅 setup WNS/TNS 为负；10 ns 失败项 hold WHS 为 V3/V4-R/V4-H +0.021、V4-RH LUT/分支 +0.018、V4-RH BASE2 +0.008，THS=0，脉宽/异步通过；11 ns 通过项 WHS 见上表与各 run 报告）。
- 资源报告来自 post-route `route_util.rpt`，预算为 20800 LUT / 41600 FF / 50 BRAM36 等效 / 90 DSP。四版均为 4 个 RAMB36E1、80 个 DSP48E1（64 阵列 + 16 VPU）、0 锁存；无新增 DSP 或阵列复制，无实际 OOC IOB，402 位业务接口（227 输出位 + 174 非时钟输入位 + clk）保留。
- 分类来自实际起止引脚/层次名（非仅端口名）：V3/V4-R 中 `sram_addr` 负裕量来自 FIFO 阵列/指针（`fifo_f_reg/fifo_rd_reg`）；V3 `sram_en` 来自 `u_loader/cur_kind_reg`；V4-RH 仅剩内部寄存器路径 `pending_row_reg[0]/C → u_backend/u_vpu/g_mul[7].u_mul/lo_reg/B[3]`，7 级，数据延迟 8.074 ns（logic 1.386 / route 6.688），与 SRAM loader/FIFO 接口路径无关。
- R 只替换 loader、H 只替换 backend，消融关系由冻结 manifest 与定向路径共同确认：R 消除了 V3/V4-H 的 8 个 `cur_kind→sram_en` 失败但保留了 FIFO→地址路径；H 消除了 FIFO→地址失败但保留了 `cur_kind→sram_en` 路径；联合版移除两类接口路径后暴露剩余的 VPU 内部路径。R/H 在不同布局波动下的 WNS 不可直接相加。

### 2.1 负裕量端点全量核对

对每个完成 route 的配置执行 `get_timing_paths -delay_type max -slack_lesser_than 0.0 -nworst 1 -max_paths 100000`（失败配置保存全部表，通过配置输出带表头的空表）并按唯一终点汇总；核对结果全部一致：

| 配置 | 导出端点行/唯一终点 | summary 失败端点 | 计数核对 | summary WNS / 最小端点 slack | WNS 核对 | summary TNS / 对唯一终点求和 | TNS 核对 |
|---|---:|---:|---|---|---|---|---|
| V3 LUT 10 ns | 66/66 | 66 | MATCH | -0.621 / -0.621 | MATCH | -13.229 / -13.230 | MATCH |
| V3 BASE2 10 ns | 51/51 | 51 | MATCH | -1.177 / -1.177 | MATCH | -20.107 / -20.104 | MATCH |
| V4-R LUT 10 ns | 62/62 | 62 | MATCH | -0.994 / -0.994 | MATCH | -16.163 / -16.165 | MATCH |
| V4-H LUT 10 ns | 8/8 | 8 | MATCH | -0.425 / -0.425 | MATCH | -3.397 / -3.400 | MATCH |
| V4-RH LUT 10 ns | 1/1 | 1 | MATCH | -0.055 / -0.055 | MATCH | -0.055 / -0.055 | MATCH |
| V4-RH phys_opt branch 10 ns | 1/1 | 1 | MATCH | -0.055 / -0.055 | MATCH | -0.055 / -0.055 | MATCH |
| V4-RH BASE2 10 ns | 1/1 | 1 | MATCH | -0.022 / -0.022 | MATCH | -0.022 / -0.022 | MATCH |
| 其余通过档位（0 失败） | 0/0 | 0 | MATCH | 正 WNS / 无数据 | NO_DATA | 0 / 0 | NO_DATA |

说明：WNS 是单条最差路径；TNS 按每个失败端点的最差值求和，不重复累加同一终点的多条路径。表中最后小数为 `report_timing_summary` 3 位显示舍入差异（端点表保留 6 位原始 slack），计数、WNS 完全一致，TNS 在舍入范围内且已在脚本中标记 MATCH；通过配置无失败端点故 WNS/TNS 端点核对为 NO_DATA，其全局 WNS/WHS 取自 post-route summary。所有失败配置均导出原始 `route_fail_endpoints.csv`、分类 `route_fail_endpoints_classified.csv`、核对 `route_endpoint_analysis.txt`；通过配置也导出 `route_paths_max.rpt` 和 6 组定向最差路径（见 `reports/directed_paths36.csv`）。`reports/endpoint_details36.csv` 逐端点保留起止引脚、slack、path group、逻辑级数、data/logic/route delay、`output_delay_ns`（顶层输出 2.000 ns，内部端点 N/A 并注明）和 `clock_skew_ns`（Vivado 2018.1 compact 属性集不支持导出，记 N/A 与原因；时钟偏斜见详细路径报告）；端点分类与来源分类分别见 `endpoint_classes36.csv`、`endpoint_groups36.csv`。

### 2.2 定向路径与关键路径细节

- `cur_kind→越界→sram_en`：V3 LUT 10 ns `sram_en[0]` 最差 -0.470 ns（起点 `u_loader/cur_kind_reg[1]/C`，8 级）；V4-H 10 ns `sram_en[0]` -0.425 ns（起点 `u_loader/cur_kind_reg[0]/C`，9 级，data 6.768 / logic 1.829 / route 4.939）；V4-R 10 ns `route_directed_loader_out.rpt` 已转正（最差 +1.359 ns），V4-RH 10 ns 定向 loader_out 最差 +2.456 ns。H 单独未打断该链；R 单独打断该链，联合版保留。
- FIFO/head→sram_addr：V3 LUT 10 ns `sram_addr[21]` -0.621 ns（起点 `fifo_f_reg[7][0]/C`，9 级，data 6.964 / logic 2.742 / route 4.222）；V4-R 10 ns `sram_addr[43]` -0.994 ns（起点 `fifo_f_reg[6][0]/C`，8 级，data 7.226 / logic 2.443 / route 4.783），说明 R 单独不能修复该路径；V4-H 10 ns `route_directed_h_head_out.rpt`（head_reg→sram_addr）已转正（最差 +0.507 ns），其 `route_directed_sram_outputs.rpt` 仍由 loader→sram_en 的 -0.425 ns 主导；V4-RH 10 ns 定向 sram_outputs 最差 +0.615 ns、head_out +0.615 ns。H 的 134 位队首镜像打断 FIFO 直出到地址选择网络，联合版保留。
- 首地址装入/地址递推：V4-R 10 ns loader_addr 最差 +0.369 ns（`ld_pending_reg[0]→g_lane[5].addr_r_reg[9]`），V4-RH 10 ns +0.868 ns；V3 10 ns 对应 +8.191 ns（不同结构，仅说明已转正，不作跨版直接相减结论）。
- 高扇出/选择网络：V4-RH 10 ns top_inputs 最差 +0.382 ns，WHS +0.018 ns，脉宽最差 +3.750 ns，异步检查通过；无 hold 或 DRC 阻断。
- 物理通过档位的最差 setup 路径：V4-RH LUT 11 ns +0.393 ns（`pending_kind_reg[0]/C → u_vpu/g_mul[1].u_mul/mi_reg/B[3]`，7 级，data 8.985 / logic 1.788 / route 7.197）；V4-RH LUT 15 ns +1.974 ns（`fifo_count_reg[4]/C → sram_wdata[125]`，见原始报告）；V4-RH BASE2 11 ns +0.359 ns（`u_core/FSM_sequential_state_reg[0]/C → u_core/u_array/g_row[0].g_col[0].u_pe/c_out_reg[17]/D`，6 级，data 10.577 / logic 4.943 / route 5.634）；V3 LUT 11 ns +0.186 ns（`u_core/u_loader/cur_kind_reg[1]/C → sram_en[0]`，8 级，data 7.157 / logic 1.846 / route 5.311）；V3 BASE2 11 ns +0.092 ns（`u_core/u_loader/cur_kind_reg[1]/C → sram_en[0]`，8 级，data 7.264 / logic 1.846 / route 5.418）；V3 LUT 15 ns +1.588 ns；V3 BASE2 20 ns +3.149 ns；V4-RH BASE2 20 ns +4.850 ns。完整逐路径数据见 `reports/worst_paths36.csv` 与各 run 的 `route_paths_max.rpt`。

## 3. 两模式补测与回退实验（E2–E4 与 F）

### 3.1 10 ns 基线与回退结果

| 配置 | 版本/模式 | 档位 | 策略 | 完整布通 | WNS/TNS (ns) | 失败端点 | LUT/FF/BRAM/DSP | 结论与停止条件 |
|---|---|---|---|---:|---:|---:|---|---|
| V3_lut_10ns | V3 LUT | 10 ns | default | 是 | -0.621/-13.229 | 66 | 14647/24015/4/80 | 阶段 3.5 冻结基线，REUSED；原 DCP 补导出端点 |
| V3_lut_11ns | V3 LUT | 11 ns | default | 是 | +0.186/0 | 0 | 14637/24015/4/80 | 同档对照通过；V4-RH LUT 11 ns 不构成相对 V3 的档位提升；最差路径 cur_kind→sram_en |
| V3_lut_15ns | V3 LUT | 15 ns | default | 是 | +1.588/0 | 0 | 14635/24015/4/80 | REUSED；E3 安全档保持 |
| V4-RH_lut_10ns | V4-RH LUT | 10 ns | default | 是 | -0.055/-0.055 | 1 | 14853/24237/4/80 | 首个联合版 LUT 默认结果；保存为默认主线 |
| V4-RH_lut_11ns | V4-RH LUT | 11 ns | default | 是 | +0.393/0 | 0 | 14838/24237/4/80 | 首个合格档，停止 LUT 中间档扫描（未运行 12.5 ns） |
| V4-RH_lut_15ns | V4-RH LUT | 15 ns | default | 是 | +1.974/0 | 0 | 14839/24237/4/80 | E3 确认；安全档保持 |
| V4-RH_lut_10ns_physopt_post_place | V4-RH LUT | 10 ns | phys_opt_post_place | 是 | -0.055/-0.055 | 1 | 14853/24237/4/80 | 另做一次 post-place phys_opt_design 再 route；见 3.2，无改善，停止此分支 |
| V3_base2_10ns | V3 BASE2 | 10 ns | default | 是 | -1.177/-20.107 | 51 | 15569/24151/4/80 | 阶段 3.5 冻结基线，REUSED |
| V3_base2_11ns | V3 BASE2 | 11 ns | default | 是 | +0.092/0 | 0 | 15575/24151/4/80 | 同档对照通过；V4-RH BASE2 11 ns 不构成相对 V3 的档位提升；最差路径 cur_kind→sram_en |
| V3_base2_20ns | V3 BASE2 | 20 ns | default | 是 | +3.149/0 | 0 | 15566/24151/4/80 | REUSED；E4 安全档保持 |
| V4-RH_base2_10ns | V4-RH BASE2 | 10 ns | default | 是 | -0.022/-0.022 | 1 | 15791/24373/4/80 | 首错：VPU 内部寄存器路径，非 SRAM 接口；进入 BASE2 11 ns 补测 |
| V4-RH_base2_11ns | V4-RH BASE2 | 11 ns | default | 是 | +0.359/0 | 0 | 15778/24373/4/80 | 首个合格档，停止 BASE2 中间档扫描（未运行 12.5/15 ns）；最差路径 FSM→PE c_out |
| V4-RH_base2_20ns | V4-RH BASE2 | 20 ns | default | 是 | +4.850/0 | 0 | 15777/24373/4/80 | E4 安全档保持 |

说明：
- 全部失败配置（V3 LUT/BASE2 10 ns、V4-R/V4-H/V4-RH LUT 10 ns、V4-RH BASE2 10 ns、V4-RH LUT 10 ns `phys_opt_post_place` 分支）均完整布通且 `route_complete=true`、routing_errors=0、阻断 DRC=0、check_timing 通过、hold/脉宽/异步通过；未通过原因均为 setup WNS/TNS 为负，不是资源、拥塞或约束错误。10 ns 失败并非未布通，故按其真实首个失败原因记录，不记作“10 ns 未布通”。
- BASE2 10 ns 首个失败为 `u_core/u_backend/d_rescale_issued_reg/C → u_core/u_backend/u_vpu/g_mul[4].u_mul/lo_reg/A[5]`，-0.022 ns，6 级，data 7.860 / logic 1.433 / route 6.427；与 V4-RH LUT 10 ns 的 `pending_row_reg[0]→g_mul[7].u_mul/lo_reg/B[3]` 是不同 VPU 内部路径，不能把 LUT 结果外推到 BASE2。
- BASE2 档位严格按任务书 F2 顺序执行：V4-RH BASE2 10 ns 完整布通但 setup 失败（-0.022）后先测 11 ns，结果 +0.359 PASS，首个合格档即停止，未运行 12.5 ns 或 15 ns；V4-RH LUT 11 ns 已通过，故未补 LUT 20 ns。V3 BASE2 11 ns 同档对照亦 +0.092 PASS。
- 同档 V3 对照结果：V3 LUT 11 ns +0.186 PASS、V3 BASE2 11 ns +0.092 PASS。因此 V4-RH 在 LUT 与 BASE2 的 11 ns 均与 V3 同档通过，不能声明相对 V3 的中间档频率/吞吐提升；V3 未测的 12.5 ns、BASE2 15 ns 等档位不宣称失败。

### 3.2 post-place phys_opt_design 分支（F3）

- 分支配置：`V4-RH_lut_10ns_physopt_post_place`，独立目录/独立策略标记，不覆盖默认 `V4-RH_lut_10ns`。流程：默认 synth/opt/place → 保存起始 `place.dcp` → `phys_opt_design -directive Default` → 保存 `post_place_physopt.dcp` 和 `physopt_timing.rpt`/`physopt_util.rpt` → 默认 route。
- 起始 DCP 身份与差异（`runs/physical/V4-RH_lut_10ns_physopt_post_place/branch_dcp_identity.txt`）：
  - 起始 DCP = 分支自己的 `place.dcp`，SHA-256 `6ca9e52ca9f0535fadc0d30e1e8524cad2170f7b9a51387475246e45dc7f57df`（13,032,581 B）；默认基线 `V4-RH_lut_10ns/place.dcp` SHA-256 `7e576920109a7817bbc1b047fddd9702c4a46c959c2244a1532a4476d5ff3534`（13,018,771 B），二者 12 个 DCP 内部条目哈希不同，不是字节相同（报告 Date 元数据/重放文件等差异；可见 place 时序数值与利用率一致：WNS +0.509、TNS 0、setup fail 0、WHS -0.077/THS -0.698/失败 21、WPWS +3.750、util 14853/24237/80）。
  - 分支 `place.dcp` vs `post_place_physopt.dcp`（SHA-256 `1d297cffbe0f82a6466aeaead5b75f2e940266a8ae7909aea66ea0828734a545`，13,033,036 B）有 7 个 DCP 条目哈希不同，确认 `phys_opt_design` 实际写入了新 checkpoint。
  - 默认 `route.dcp` SHA-256 `16f8ec025f48d1d164f4b59a91ef8fbe6af7a7a1e991d3e0a97b929bbd882738`，分支 `route.dcp` SHA-256 `2382386340ac3086d1a9bf2bb2ddde0c5689d2422c05663a92a7dd9200d1e058`，两者不同；synth/opt/place/route 各阶段默认/分支 DCP 哈希均有差异（工具重跑产物），不能把分支 route 当作默认结果复用。
- 分支结果：`phys_opt_design` 指令成功执行；post-physopt 报告为 max-only WNS/TNS = +0.509/0.000（setup fail 0，WPWS +3.750/TPWS 0，pw fail 0），但最终 route 后 WNS/TNS 仍为 -0.055/-0.055、失败端点仍为 1，与默认 `V4-RH_lut_10ns` 相同；资源仍为 14853/24237/4/80，路由错误 0、DRC/check_timing 干净。分支没有改善 10 ns 时序，未通过，按 F3 停止该分支；下一步建议附上实际最差路径：`u_core/u_backend/pending_row_reg[0]/C → u_core/u_backend/u_vpu/g_mul[7].u_mul/lo_reg/B[3]`，7 级，data 8.074 ns（logic 1.386 / route 6.688，route 占 82.8%），要求项目方决定是否在下一阶段针对 VPU 乘法输入寄存器/该保留寄存器做结构级优化，而非继续在本阶段增加策略或改动 FIFO/仲裁/流水拍。

### 3.3 通过档位性能估计（F4，N×T）

仅列已通过完整 post-route 的档位；`N=1059` 为正式仿真 sample normal 拍数，`stress` 为 1233 拍但仅用于验证封装，不作为正式性能档位。表中时间为按拍数的估计值，不是板级测量。

| 配置/模式 | 通过周期 T | 1059×T（sample normal） | 1233×T（stress 参考） | 说明 |
|---|---:|---:|---:|---|
| V3 LUT | 11 ns | 11.649 µs | 13.563 µs | 同档 V3 对照通过 |
| V3 LUT | 15 ns | 15.885 µs | 18.495 µs | 阶段 3.5 已过档位 |
| V3 BASE2 | 11 ns | 11.649 µs | 13.563 µs | 同档 V3 对照通过 |
| V3 BASE2 | 20 ns | 21.180 µs | 24.660 µs | 阶段 3.5 已过档位 |
| V4-RH LUT | 11 ns | 11.649 µs | 13.563 µs | 已实测通过的首个联合版 LUT 档 |
| V4-RH LUT | 15 ns | 15.885 µs | 18.495 µs | 已实测通过 |
| V4-RH BASE2 | 11 ns | 11.649 µs | 13.563 µs | 已实测通过的首个联合版 BASE2 档 |
| V4-RH BASE2 | 20 ns | 21.180 µs | 24.660 µs | 已实测通过 |

- 所有版本在已通过档位下正式 sample normal 均为 1059 拍（`reports/phase36_matrix.csv`）。由于 V3 LUT 11 ns（+0.186）和 V3 BASE2 11 ns（+0.092）同档对照均通过，V4-RH 11 ns 相对 V3 不声明 15/11≈1.36× 或 20/11≈1.82× 的档位/吞吐提升；同频同拍时间相同（11.649 µs）。10 ns 由于默认/分支均未通过，不计算“10 ns 已过相对 15 ns 1.50×”的收益。V3 未测中间档不声明其失败；不使用单次 WNS 反推 Fmax，不将 LUT 成功外推到 BASE2。

## 4. 功能、协议、消融与阶段 3.5 遗留

- 冻结矩阵 106/106 PASS（V3 8、V4-R 8、V4-H 8、V4-RH 82；Icarus 78 + XSim 28；E0 53 + E1 53；normal 78 + stress 28），所有行整数 Golden 对照通过、输出误差 0、官方 TB 与监视器周期一致；正式 sample normal（P=C=1）四版均 1059 拍，stress 1233 拍（`reports/phase36_matrix.csv`）。
- 逐拍差分 12/12 PASS（Icarus 四版 P=C=1 × E0/E1 × normal/stress，`+BUS=1 +TRACE=1 +CYCLES=1`），总线/事件/周期逐拍与 V3 一致；24 个关键窗口 VCD 见 `reports/diff36_vcds.csv` 与 `runs/diff36/vcd/`；原始比较输出在 `runs/diff36/`，原始 `compare36.py` 未修改。
- 额外测试 35/35 PASS（V3 11、V4-R 5、V4-H 6、V4-RH 12、模型 1；生命周期 12/12、loader 12、后端 6、负例 4、模型证明 1），明细与独立断言覆盖计数见 `reports/extra36.csv`、`reports/extra36_counts.md`；负例 TB 8 类定向故障均能被监视器检出。
- 基础 8 项门禁：V4-R/V4-H/V4-RH 各 8/8 PASS（`runs/physical/_gates/`），四版完整 manifest 哈希校验通过（V3 与阶段 3.5 冻结 manifest 一致，R 仅 loader、H 仅 backend 共享哈希相等）。
- 阶段 3.5 遗留已关闭：`docs/errata35.md` 更正资源/统计表述但保留原报告；`runs/smoke35/` 重新实测 4/4 PASS（旧记录另存不覆盖）；V3 LUT/BASE2 10 ns 原始 post-route DCP 补导出全量负裕量端点并与 summary 核对（`runs/physical/V3_*_10ns/export_vivado.log`、`export_command.txt`）。
- 约束/端口检查：所有 run 的 `*_design_checks.txt` 记录单时钟、`HD.CLK_SRC=BUFGCTRL_X0Y16`、OOC IOB=0、402 位业务接口、DSP 80=64 阵列+16 VPU、ROM 路径保留；`reports/warnings36.csv` 将 246 条告警分类为工具警告（`vivado.log` 141 条，Synth/Route/DRC 提示，含 Route 35-198/35-328、Synth 8-3331/8-3332/8-4767/8-5788/8-6014 等）与非阻断 route DRC 告警（`route_drc.rpt` 105 条，CFGBVS-1/CHECK-3/DPIP-1/DPOP-1/DPOP-2/REQP-1839/RTSTAT-10 等 Input/Output pipelining/IO 提示），无阻断 DRC。
- 源清单防混用：每个新 run 的 `run_info.json` 与 `<short>/src/` 的 16 个综合源均按 manifest 哈希复核，`scripts/check_staged36.py` 输出 15/15 run PASS（每个 16 文件 MATCH、mismatches=0、extra=0；`reports/staged_hashes36.csv`、每 run `staged_hashes.txt`）；复用 V3 保持 REUSED 标记与冻结 manifest。两次回退运行曾因外层 10 分钟任务超时在 place/synth 中途被终止，已保留追加日志并从完整重跑的 summary 取证，未使用不完整产物。
- smoke35：解压冻结阶段 3.5 交付包重跑 4 项（V3/V4 样例、BASE2、XSim 宏显式）均 rc=0（`runs/smoke35/smoke35_record.json`、原始日志）；原 Phase-3.5 记录保留。smoke36：候选包 A（SHA-256 `2e1f86536315e1990cc2fefe833cdb5ac3a300410d0ee353fbb976bcb1f00507`）在独立短路径干净解压后从解压源重编复验 5/5 PASS（V3 LUT sample 1059 拍、V4-RH LUT sample 1059 拍、V4-RH BASE2 stress 1233 拍、V4-RH LUT XSim 1059 拍、V4-H 队首定向 checks=90/errors=0），原始证据回拷正式树，详见 `docs/smoke36.md` 与 `runs/smoke36/`。

## 5. Yosys 结构交叉检查（独立工具，不与 Vivado 混用）

Yosys 0.33（WSL）对新增 loader R、backend H 与四版整机（E0/E1）执行 10 个独立作业，全部 rc=0、pre/post-map `check` 无问题、无锁存、无意外除法/取模、无非存储警告（`reports/yosys36.csv`、`runs/physical/yosys_crosscheck36/*/summary.json` 与原始 `yosys_synth_xilinx.log`）：
- 整机 E0（LUT）四版 DSP48E1=80，FDRE/FDCE 约 5.2k/19.3k，RAM32M=113；整机 E1（BASE2）四版 DSP48E1=88（按 RTL 推断，非 Vivado 资源表口径），无锁存。
- 新增模块：`backend_h` DSP48E1=16、RAM32M=47、FDRE=3782、FDCE=12688；`loader_r` RAM32M=66、FDRE=96、FDCE=150；均无锁存/组合环/问题报告。
- Yosys 计数为综合结构估算，与 Vivado 2018.1 post-route 资源表分开列报，不互相替代；Vivado 主线仍为 80 DSP/4 BRAM36。

## 6. 交付、复验与未决事项

- 最终回传包 `FlashAttention_Phase36_Review.zip` 按任务书 G 执行两次打包：候选包 A 在独立短路径解压，校验 manifest/路径/脚本入口/检查器，清理旧构建/快照后从解压源重编并运行 V3 LUT official sample（Icarus）、V4-RH LUT official sample（Icarus）、V4-RH BASE2 stress（Icarus）、V4-RH LUT official sample（XSim，显式宏）及 V4-H 队首参考队列定向测试，原始命令/环境/编译/仿真/输出/退出码保存在 A 的 `runs/smoke36/`，5/5 PASS；将 A 的 `runs/smoke36/` 原始证据回拷正式树并标注来源 A（137 个文件逐项哈希一致），更新 manifest 后生成最终包 B。A/B 受保护目录（RTL、模型、验证代码、清单、约束、执行脚本、输入向量）哈希比较与对独立解压 B 的最终复验（SHA、重复条目、相对路径、check36、12 对 compare36、物理 CSV 与原始报告/staged 哈希抽验、DCP 索引保留）在交付时执行并在回传信息中报告；相关结果不写回已封存的 B 自身以避免自引用。smoke36 证据见 `docs/smoke36.md` 与 `runs/smoke36/`。
- DCP 为本地中间产物，不入包（避免超大二进制与工具缓存）；`reports/dcp_index.csv` 记录全部本地 DCP 的配置/阶段/大小/SHA/`delivery=local_only_excluded_from_zip`。
- 未决/限制：10 ns 目标未达到，四版 10 ns 均完整布通但 setup 失败（首因分别见第 2 节与第 3 节）；V4-RH LUT 10 ns 最差路径为 `pending_row_reg[0]/C → u_vpu/g_mul[7].u_mul/lo_reg/B[3]`（7 级，data 8.074 ns：logic 1.386/route 6.688，route 占 82.8%），BASE2 10 ns 最差为 `d_rescale_issued_reg/C → u_vpu/g_mul[4].u_mul/lo_reg/A[5]`（-0.022 ns，6 级，data 7.860：logic 1.433/route 6.427）；`phys_opt_post_place` 分支未改善，下一步是否针对 VPU 乘法输入寄存器/该内部路径做结构级优化由项目方决定，本阶段不增加流水拍、不改仲裁/FIFO/封装。受限于证据边界：无上板、bitstream、功耗或实测 Fmax 结论；未运行的档位不判定失败；`clock_skew_ns` 与 compact 端点表缺失属性按 N/A 记录原因；H 定向 TB 的 Icarus 数组 force 限制见 `runs/extra36/H_fixture_limitation.md`；DCP 仅本机保留、不入包（索引见 `reports/dcp_index.csv`）。
- 关键证据路径：`reports/physical36.csv`（synth/opt/place/route 分行）、`reports/run_index.csv`（配置/策略/来源/build_id/DCP SHA/时长/退出码）、`reports/resources36.csv`、`reports/warnings36.csv`、`reports/endpoint_summary36.csv`、`reports/endpoint_classes36.csv`、`reports/endpoint_groups36.csv`、`reports/endpoint_details36.csv`、`reports/worst_paths36.csv`、`reports/directed_paths36.csv`、`reports/physical_acceptance.csv`、`reports/acceptance36.md`、`reports/staged_hashes36.csv`、`reports/summary36.json`、`runs/physical/<config>/`（原始报告/日志/失败表/命令/约束/Tcl/源清单）。
