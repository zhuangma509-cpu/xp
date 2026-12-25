# 阶段 4C RTL 与硬件报告

本报告说明唯一新增硬件目标 `k_mid_pre`（4 通道 K 列中点预处理器）及同接口流式对照 `k_direct4`。复用正式 `rtl/fp8.v` 与 `rtl/tile.v`（哈希与 4B 一致，见 `reports/freeze_rtl.json`），未改 4B 原始包、V4-RH 或约束策略。所有仿真与 Vivado 结果来自本包目录中的实际运行文件。

## 1. 接口与功能

`k_mid_pre` 端口：`clk`、同步低有效 `rst_n`、`in_valid/in_ready/in_word[63:0]`、`out_valid/out_word[31:0]`（输出接收端始终可接收，无 output ready）。帧为 16×32 个 16-bit 原始 UQ8.8 K 码：

- **首遍 S_LOAD**：接受 128 个有效输入拍，每拍 4 个连续列，低 16 bit 为低列；`wr_idx[2:0]*4` 得到列号。同步写入单缓冲 `frame_buf[0:127]`（64 bit×128 = 8192 bit，单写口），同时更新 32 列 `min_mem/max_mem`（各 16 bit，首行 `wr_idx[6:3]==0` 时直接把第 0 行写入 min/max，后续拍逐列比较更新）。`in_ready = rst_n && state==S_LOAD`，接受气泡；帧尾 `wr_idx==127` 后进入 S_DRAIN。
- **读回 S_DRAIN/S_ISSUE/S_FLUSH**：S_DRAIN 1 拍置 `rd_idx=0`；S_ISSUE 连续 128 拍读完缓存；S_FLUSH 等流水排空后回 S_LOAD。帧间有停顿，单缓冲即可。
- **残差**：Stage A 把 64 bit 缓存字与 4 组 min/max 打入寄存器；B1 用显式 18 位有符号数计算 `R = 2K - max - min`（`$signed({2'b00,K})` 扩展，范围 [-65535, 65535]），以 `R/512`（2^-9）解释，取 16 bit 绝对值与符号。没有先除 2，未丢半个 LSB，没有按 8 行独立取中心，也没有复用无符号 `enc8`。
- **编码**：B2 的 `enc_base_up` 对 `|R|` 直接做 E4M3FN 规格化与 RNE 判决（余数大于半或等于半且 LSB 为奇数则进位）；B3 加进位、附符号，`zero` 始终保持 `8'h00` 正零，按 `{ch3,ch2,ch1,ch0}` 打包，低字节为低列，顺序与输入一致，128 个连续有效拍。
- **流水线**：a_valid→b1_valid→b2_valid→out_valid，数据寄存器仅在前级 valid 时更新；同步复位清状态、所有 valid 与 `out_word=0`，reset 期间 `in_ready=0`。

### 存储映射与端口（以最终 Vivado 报告为准）

- `frame_buf`：8192 bit 单帧缓存，1 个 `RAMB36E1`（`RAMB36_X0Y7`）。RTL 为单写口 + 单读口；Vivado `route_ram.rpt` 显示写 Port B 128×64、读 Port A 128×64、Clock `clk`、地址寄存器 YES；无分布式 RAM。修复前该缓存曾被映射为分布式 LUTRAM，修复后改为 BRAM，见失败记录。
- `min_mem/max_mem`：共 32×16×2 = 1024 bit，最终无 LUTRAM/BRAM 单元，随其余寄存器分布在 1332 个 FF 中（其中 FF 含流水线与控制）。
- 全部顶层可观察端口保留，无悬空或综合替代。

## 2. 功能仿真结果（修复后最终 RTL，SHA-256 `a387991275083c92741413e3e7d9646c2303f3cce05fda23a3dd0788017db7f3`）

独立模型与 4B `results/mid.npy` 的 102400 个 K 编码完全一致（`results/summary4c.json`，见软件报告）。Icarus Verilog 12.0 实跑：

| 测试 | 结果（原始日志） | 说明 |
|---|---|---|
| `all200_stream` | `PASS k_mid_stream frames=200 words=25600 edges=52005 errors=0` | 200 帧连续流；实际输出 `runs/icarus/all200_stream/actual_mid_codes.npy`、trace/trace，与独立模型及 4B `mid.npy` 102400 字节 mismatch=0，首错为空 |
| `joint_all200` | `PASS k_mid_to_tile4 frames=200 mid_words=25600 mid_bytes=102400 tile_rows=12800 scores=51200 edges=156401 errors=0` | 实际输出经 TB 重排缓冲，配合 4B `codes.npy` 的 Q 送正式 `tile4`；读回 51200 个有符号 Score 与 4B `model.npy[1]` mismatch=0，首错为空（`runs/icarus/joint_all200/`） |
| `ctrl` | `PASS k_mid_ctrl frames_checked=10 words_checked=1280 edges=2822 errors=0` | 常数列、奇数极值和、最后一行刷新、跨块极值、正负残差、输入气泡（输出仍 128 连续）、输入中途复位恢复、读回中途复位恢复、连续帧重启 |
| `direct_all200` | `PASS k_direct_stream beats=25600 edges=25604 errors=0` | 对照 `k_direct4` 200 帧连续流；102400 编码与独立模型/4B `codes[:,1]` mismatch=0 |

**延迟与间隔（实测，非估算）**：`first_in0=1`、`last_in0=128`、`first_out0=133`、`last_out0=260`；首输入到首输出 132 拍、输入末拍到首输出 5 拍（1 拍 DRAIN + 4 级流水）、首输入到末输出 260 拍；输出启动后 128 拍连续无气泡（200 帧均验证）。帧起输入间隔 260/260、帧首输出间隔 260/260，末输入到首输出恒 5 拍；`edges=52005` 对应 200×260 的连续测试加尾部检查。复位打断后恢复输出从下一次 S_LOAD 重新开始，无旧帧残留输出。

`k_direct4`：4 个并行正式 `enc8`，无缓存，`in_ready=rst_n`，每拍直通，模块级 1 拍延迟；200 帧输入 25600 拍无任何气泡或帧边界停顿，`first_in=1 last_in=25600 first_out=2 last_out=25601`，`in_ready` 全高。

**分段联测说明（必须明示）**：`tb_k_mid_to_tile4.v` 中 512 字节的 `kbuf` 重排缓冲是测试台行为（收集实际 32-bit/拍输出后按 `tile` 所需的列向量顺序拼成 16 个 block×32 拍），未进入综合，也不是 `k_mid_pre` 硬件的一部分。`k_mid_pre` 实际输出顺序保持输入行优先顺序，不能当作已为 `tile4` 排好列向量。联测分为 K 预处理与正式 tile4 两段时钟，非整机集成。

**XSim 交叉验证**（Vivado Simulator 2018.1，`runs/xsim/summary_xsim.json`）：`sample`、`edge_k_lsb`、`fresh_near_00`、`fresh_wide_02` 四例均 `PASS k_mid_stream frames=1 words=128 edges=265 errors=0 first_in0=1 last_in0=128 first_out0=133 last_out0=260`；控制边界 `ctrl` 为 `PASS k_mid_ctrl frames_checked=10 words_checked=1280 edges=2822 errors=0`；`consecutive` 为 `PASS frames=2 words=256 edges=525`；全部 trace 与独立模型 mismatch=0。保留关键波形 `runs/xsim/sample/sim4c.wdb`（其余日志/摘要同目录）。

## 3. 物理实现（Vivado v2018.1，xc7a35tcpg236-1，OOC 10 ns）

约束：`constraints/phase4c_ooc.xdc` 仅单时钟 10.000 ns，所有非时钟输入与输出 max/min 2.000 ns，无 false_path/multicycle/clock_group 例外；`HD.CLK_SRC BUFGCTRL_X0Y16`，原 OOC 综合/opt/place/route 脚本，顶层保留真实端口。两份报告：`reports/physical4c.json`、`reports/physical4c.csv`；分项目录 `runs/vivado/k_mid_pre/`、`runs/vivado/k_direct4/`（含 Tcl/XDC、日志、util/route/timing/drc/check_timing/关键路径）。失败第 0 轮归档在 `runs/vivado/repair_round0/`。

| 指标 | `k_mid_pre`（平移） | `k_direct4`（直接流式对照） |
|---|---|---|
| 状态 / 耗时 | **PASS** / 258.81 s | **PASS** / 166.51 s |
| 综合后→布线后 LUT | 2269→**2264**（逻辑 2264，LUTRAM 0） | 207 |
| FF / Latch | 1332 / 0 | 114 / 0 |
| BRAM36 / DSP | 1 / 0 | 0 / 0 |
| WNS / TNS | **+0.399 ns** / 0（0/2850 失败） | +4.317 ns / 0（0/253 失败） |
| WHS / Hold 失败 | +0.056 ns / 0（0/2850） | +0.144 ns / 0 |
| 脉宽 WPWS | +4.500 ns，0 失败 | +4.500 ns，0 失败 |
| 布线 | 2133/2133，100%，errors 0 | 266/266，100%，errors 0 |
| DRC | 1 warning（CFGBVS-1），blocking 0 | 1 warning（CFGBVS-1），blocking 0 |
| `check_timing` | 非零项 0，未约束路径 0 | 非零项 0，未约束路径 0 |
| 最差路径 | `u_dut/b1_abs0_reg[6]/C → u_dut/b2_eu0_reg[8]/D`，9.622 ns（逻辑 3.329 + 走线 6.293，65.4% 走线），11 级，slack +0.399 | `u_dut/u_e2/dr_reg[0]/C → u_dut/u_e2/code_reg[4]/D`，5.372 ns（逻辑 1.042 + 走线 4.330），4 级，slack +4.317 |

`k_mid_pre` 最终工具报告 `timing constraints are met`；综合后曾有一条 -0.086 ns 路径，布局后转正，最终布线满足。按任务书仅做了一轮针对性流水线修复，未再改 RTL/约束（详见 `reports/failures.md` 第 3 节）。两目标均出现与 4B OOC 流程相同的非阻断 `[Route 35-198]` 端口位置告警，`route_complete=true` 且 `check_timing` 无非零项。

## 4. 成本、协议与载荷对照

| 项目 | 直接编码 `k_direct4` | 中点预处理 `k_mid_pre` |
|---|---|---|
| 输入协议 | 4×16 bit×25600 拍连续，随时 ready | 每帧 128 拍，ready 仅 S_LOAD；帧间 `in_ready` 低 132 拍 |
| 首帧延迟 | 1 拍（持续直通） | 132 拍（首输入到首输出；末输入到首输出 5 拍） |
| 连续帧周期 | 128 拍/帧，无边界停顿 | 260 拍/帧（128 输入 + 1 DRAIN + 128 读回 + 3 流水排空） |
| K 输出载荷 | 4096 bit/帧（512 字节） | **同样 4096 bit/帧**；中点不减少 FP8 载荷 |
| 额外逻辑/存储 | 4 个 enc8：207 LUT、114 FF、0 BRAM | 2264 LUT、1332 FF、1 BRAM36，另有 1024 bit min/max 在 FF 中 |
| 重排/两遍成本 | 无缓存、单遍 | 需缓存 8192 bit 原始 K，两遍读写；32 bit/拍输出仍未按 tile4 列向量重排 |

结论边界：中点平移没有降低 FP8 K 载荷，付出的是局部缓存、极值维护、两遍处理、更长帧间隔和明显更多 LUT/FF/BRAM；回传结果只说明该独立预处理的精度/成本实测，不外推整机速度、功耗或 Fmax 收益。

## 5. 尚需验证的环节与限制

- 已完成：Icarus 全量逐字与联测、XSim 6 例交叉、Vivado Synth→Route 的 OOC 物理结果。未做板级、比特流、整机加载、真实系统吞吐/功耗测试。
- 硬件侧尚未验证：`k_mid_to_tile4` 中 TB 重排缓冲若进入真实链路所需的存储/轮转硬件未实现；跨模块时序整合、与上层调度及 SRAM 接口、实际帧率/占用带宽未验证。
- 功能仿真使用固定样本与定向边界；压力集为合成分布，不能外推真实模型。软件精度与触发比例受样本分布限制，见 `reports/software_report.md`。
- 仿真日志为本地工具输出；原始工具日志包含本机工作路径，不包含密钥或凭据。
