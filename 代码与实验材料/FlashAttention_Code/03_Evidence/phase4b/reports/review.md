# FlashAttention Phase 4B 复核报告

本报告汇总本阶段实际运行结果；所有数字来自本包 `results/`、`reports/`、`runs/` 原始输出。范围严格止于 4B：E4M3FN 输入、精确宽累加、分级移位点积、4×4 独立 QK 阵列；E5M2 仅软件对照；8×8 强制功能验证与一次默认物理尝试；旧接口软件桥接；Phase 4A 勘误。未实现 FP8 PV、在线中心、在线存储调度、SRAM 改写或 4C，也未宣称整机 RTL 集成。

## 1. 总体结果

- 官方检查器 `python -X utf8 handoff/qa4b/check.py results`：`handoff hashes PASS`、`exact arrays PASS 10`、`3000 paired metrics PASS`（检查器只核 NumPy 数据，不代替原始仿真/物理报告审查）。
- 主方案三个 P0 目标 `enc8`、`dot1`、`tile4` 均完成真实 OOC 综合 + 布局布线并通过 10.000 ns 约束：**4×4 QK 阵列确实达到 100 MHz 目标**（tile4 布线后 WNS 3.864 ns、WHS 0.015 ns、无阻塞 DRC、无未约束路径）。
- P1 `dot0`、`dot2` 完整实现均通过；4A 固定控制 `dot_ref`、`dot_qkv0` 同参数复跑结果与原 `FlashAttention_Phase4A_Review.zip` 的 `reports/synth4a.csv` 逐字段一致（旧表不存在的列标 NA，见 `reports/vivado4a_parity.json`）。
- P2 `tile8` 综合资源可装下（LUT 8000/20800、FF 11232/41600、DSP 0、BRAM 0、CARRY4 832、64 PE），随后**只做了一次默认完整实现**：451.1 s 后 **PASS**（WNS 1.683 ns、WHS 0.022 ns、路由 17751/17751 全布通、阻塞 DRC 0、未约束路径 0、PE 64）。因此 8×8 停在“默认完整实现成功”，没有物理失败需要归因，也没有继续追频或改做 block4×4。
- 功能回归：Icarus 121 条 PASS + 2 条隔离负向变异预期失败；XSim 110 条 PASS；100 个逻辑组合测试（200 次 Icarus/XSim 运行）全部匹配；两份正式 RTL 在变异前后哈希不变。

### Vivado 2018.1 综合与布局布线汇总（`reports/synth.csv`）

| 目标 | 阶段/状态 | LUT | FF | DSP | BRAM | CARRY4 | WNS/TNS (ns) | WHS/THS (ns) | WPWS | 布线/DRC/未约束 | 关键结构 |
|---|---|---:|---:|---:|---:|---:|---|---|---:|---|---|
| enc8 (P0) | 完整 PASS | 50 | 30 | 0 | 0 | 0 | 4.907 / 0.0 | 0.227 / 0.0 | 4.5 | 66/66=100%，DRC 0，未约束 0 | x=16 bit，fanout 28，延迟 1 |
| dot1 (P0) | 完整 PASS | 114 | 170 | 0 | 0 | 13 | 4.591 / 0.0 | 0.109 / 0.0 | 4.5 | 235/235=100%，DRC 0，未约束 0 | 4×4 significand，42 bit 累加，II 32 |
| tile4 (P0) | 完整 PASS | 2085 | 2898 | 0 | 0 | 208 | 3.864 / 0.0 | 0.015 / 0.0 | 4.5 | 4614/4614=100%，DRC 0，未约束 0 | 16 PE，q/k fanout 784/816 |
| dot0 (P1) | 完整 PASS | 117 | 189 | 0 | 0 | 13 | 4.921 / 0.0 | 0.106 / 0.0 | 4.5 | 252/252=100%，DRC 0，未约束 0 | MODE=0 单级移位 |
| dot2 (P1) | 完整 PASS | 108 | 159 | 1 | 0 | 11 | 4.281 / 0.0 | 0.178 / 0.0 | 4.5 | 264/264=100%，DRC 0，未约束 0 | MODE=2 展开 18 bit 乘法 |
| dot_ref (P1/4A) | 完整 PASS | 8 | 45 | 1 | 0 | 0 | 4.932 / 0.0 | 0.231 / 0.0 | 4.5 | 50/50=100%，DRC 0，未约束 0 | 固定控制 W=16，SUM_F=16，37 bit |
| dot_qkv0 (P1/4A) | 完整 PASS | 111 | 66 | 0 | 0 | 22 | 3.288 / 0.0 | 0.217 / 0.0 | 4.5 | 138/138=100%，DRC 0，未约束 0 | 固定控制 W=8，SUM_F=0，21 bit |
| tile8 (P2) | SYNTH_ONLY | 8000 | 11232 | 0 | 0 | 832 | 5.129 / 0.0 | 0.201 / 0.0 | 4.5 | 仅综合，未运行 opt/place/route | 64 PE；资源估算行 |
| tile8_full (P2) | 完整 PASS | 7998 | 11232 | 0 | 0 | 832 | 1.683 / 0.0 | 0.022 / 0.0 | 4.5 | 17751/17751=100%，DRC 0，未约束 0 | 64 PE，reg2reg WNS 2.538 ns（3 级） |

所有完整实现均为同一 `xc7a35tcpg236-1`、10.000 ns、非时钟输入/输出 min/max 2.000 ns、`HD.CLK_SRC BUFGCTRL_X0Y16`，未强制 DSP/LUT、未加 false_path/multicycle、未切输出或常量喂养；`tile8_full` 配置 `unconstrained_internal_endpoints=0`、setup fail 0/27065、hold fail 0/27065、pulse fail 0/11232。`dot_ref`/`dot_qkv0` 是固定控制位宽的 4A 对照，不是 FP8 乘法资源分解。正的 WNS 只说明满足该时钟约束，不是 Fmax 测量。

## 2. Phase 4A 勘误（`reports/errata4a.md`、`reports/rtl4a.csv`）

- 旧 `FlashAttention_Phase4A_Review.zip` 未覆盖；ZIP SHA-256 为 `2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431`。旧 `reports/rtl4a.csv` 的 27 条量化器单元记录存在生成缺陷，本轮从旧原始日志/结果逐项核对重建，未改旧包、未补造缺失测试。
- `mae` 相对 **O64**（Float64 未再量化参考），`delta_mae` 相对同一 Exp 模式的无量化 **Oref**；混用会改变数值。
- `GUARD_U11` E1（base2）全量 MAE = **1.684435689014273**，site_sat=1024（饱和在站点 U，output_sat=0）；同配置 E0 为 1.684850422901674，引用必须标明配置和 Exp 模式。
- 旧 `Q6/K6/V6` 受测张量为 **UQ8.6（8 位整数+6 位小数，共 14 bit）**，RNE 舍入并饱和，源 UQ8.8；不是 6 bit 总宽。
- wide 组 E0：Q6、K6 各使 **5120 个分数元素改变**（20 样本×16×16），但 320 行 `max_set_changed_rows=0`；Q6/K6 最终输出 `changed=0`。V6、QKV6 的 `changed=7589` 来自 V 量化后的加权和，与分数变化分开统计（Q6 `pair_order_flips=1` 也未改变最大值集合）。
- E5M2 最大有限值 57344 覆盖旧 **U 上界约 4095.9375**，但不能覆盖原始 **S 上界约 2097088.00048828**；不能把“E5M2 不能覆盖 S/U”合并成一句。
- 全部舍入统一称 **RNE（round-to-nearest-even）**；旧 `floor` 配置不混称 RNE。
- 重建 `rtl4a.csv` 共 27 行：27 个配置 Icarus 均 PASS、errors=0（9 个 65536 穷举、4 个 32769 点 P/A、其余随机/特殊向量）；4 个配置有原始 XSim 日志单列，其余 23 个 XSim 字段为 NA；单元测试无 16 位输出字流，`words` 字段按 NA。

## 3. 精度矩阵与两个精度反例

`results/matrix.csv` 共 3000 行（15 配置×200 例），含 11 个作用域/分布的 `reports/summary.csv`。全 200 例主要结果（`reports/summary4b.json`）：

| 配置 | MAE | RMSE | max_abs | bias |
|---|---:|---:|---:|---:|
| U8 | 0.41233 | 3.49215 | 243.572 | -0.0960 |
| U6 | 18.8269 | 53.2308 | 252.344 | -17.373 |
| U4 | 25.1417 | 68.3235 | 244.268 | -24.959 |
| U2 | 27.3060 | 72.6183 | 252.012 | -27.260 |
| E4_Q | 0.16224 | 4.24065 | 241.676 | +0.0091 |
| E4_K | 0.54062 | 7.78230 | 242.090 | -0.0137 |
| E4_V | 0.41838 | 1.35375 | 7.992 | +0.0083 |
| **E4_QK（主方案）** | **0.56324** | **7.96004** | **242.090** | +0.0130 |
| E4_QKV | 0.95718 | 8.08603 | 249.836 | +0.0219 |
| E5_QK（软件对照） | 1.31853 | 12.5222 | 252.313 | -0.0317 |
| E5_QKV | 2.04991 | 12.8295 | 253.277 | -0.0286 |

- 分拆：old152 的 E4_QK MAE 0.47597 / max 240.641；fresh48 的 MAE 0.83956 / max 242.090；wide 组 E4_QK MAE 3.52919 / RMSE 21.2541。U8/U6/U4/U2 各出现 2 次上限截断，FP8 配置为 0。
- **均值与多数样本可以背离**：全 200 例 E4_QK 对 U8 的逐例 MAE 更低 168 例、更高 31 例、持平 1 例，但总体均值 E4_QK 0.56324 比 U8 0.41233 更差，原因是 U8 极端离群较小；E4_QK 对 E5_QK 逐例更低 146/更高 25/持平 29，均值也更好；E4_Q 对 U8 均值 0.16224 更好（194 低/5 高/1 平）。E4_QK 优于 E5_QK，但并非每项指标都优于 U8。
- 排名变化分区（`reports/ranking_stats.csv`，全 200 例）：E4_QK 的 `changed_rows=618` = 原唯一最大值被替代 487 + 保留最大值但制造并列 131 + 其他 0；候选并列行 394。U8 的 1590 = 630 + 944 + 16。最大值保留但并列增加不等于原最大值被替换。

### 精度反例 1：wide 最坏输出跳变（E4_QK，`fresh_wide_04` idx 172，第 11 行第 22 列）

- raw 前二：Key1 分数 549583.9856262207，Key12 544910.9836273193，**raw 间隔 4673.001998901367**，raw 唯一最大值 Key1。
- 量化后前二：Key12 554816.0，Key1 551674.0，**量化间隔 3142.0**，最大值集合由 {1} 变为 {12}。
- V 第 22 列：Key1 raw_uint16=1578（real 6.1640625），Key12 raw=63553（real 248.25390625）。
- REF 输出 6.1640625，E4_QK 输出 248.25390625，**输出误差 +242.08984375**；该行 MAE 83.71240234375。整数排名交换被 V 幅值放大为 ~242 的输出跳变。

### 精度反例 2：`new_wide_14` idx 80 第 10 行（Key1/Key6 复验）

- raw 前四：Key1 629995.3139190674，Key11 629443.478591919，Key6 629133.3997650146，Key8 590507.8515625；**Key1-Key6 间隔 861.9141540527344**，raw 唯一最大值 Key1。
- E4_QK 量化前四：Key6 632836.9375，Key1 627100.5，Key11 626908.25，Key8 590921.0；**量化 Key6-Key1 间隔 5736.4375**，最大值集合 {1}→{6}。
- E4_K 同行也复现最大值变 Key6：Key6 634943.34375，Key11 629725.3828125，Key1 628942.66015625。
- 输出第 1 列：REF=V(Key1 raw 981)=3.83203125；E4_QK=V(Key6 raw 62585)=244.47265625，**误差 +240.640625**（Key11 V raw 53825=210.25390625）；该行 MAE 92.0728759765625。

## 4. 三个点积版本差异（`rtl/fp8.v`、`reports/synth.csv`）

三个版本同一接口、同一功能基准（E4M3FN 有限输入，mag×512，32 项精确累加到 42 bit，18 位小数，NaN 任一侧 invalid=1/sum=0，持续 II=32，32nd beat t→out_valid t+3，首输出零基周期 34），差异只在乘法/对齐实现：

| 版本 | 实现差异 | LUT | FF | DSP | CARRY4 | WNS / WHS (ns) | 结果 |
|---|---|---:|---:|---:|---:|---|---|
| MODE=0 `dot0` | 4×4 significand 乘积 `ma*mb` 后单级可变移位 `{28'b0,p}<<sh` | 117 | 189 | 0 | 13 | 4.921 / 0.106 | 完整 PASS |
| MODE=1 `dot1`（主方案） | 同一 4×4 乘积，**分级移位**：先按 `sh[2:0]` 移入 15-bit `lo` 寄存，再按 `sh[4:3]` 移入 `aligned` | 114 | 170 | 0 | 13 | 4.591 / 0.109 | 完整 PASS |
| MODE=2 `dot2` | 将两个 significand 按指数展开到 18-bit `x/y` 后再 `x*y`，仍复用 42-bit 累加 | 108 | 159 | **1** | 11 | 4.281 / 0.178 | 完整 PASS |

- 三版功能逐一验证：每个版本 65536 编码对穷举（2,097,152 beats，invalid 1020，首/末输出边沿 34/2097154）、12,000 对混合符号随机有限数（384,000 beats）、NaN 定向、22 个控制输出（890 checks）；结果全部一致且 errors=0。
- `dot1` 避免 DSP 且分两级移位，是本阶段主方案；`dot0` 单级移位逻辑略多；`dot2` 用 1 个 DSP48E1 换更少 LUT/FF；三者均满足 10 ns，但资源/时序数字不同，不能把差异都归为 FP 乘法。

## 5. 4×4 是否真正达到 100 MHz

是，但含义是“在该 OOC 约束下布局布线通过”，不是 Fmax 或上板结论：

- 约束未放宽：时钟 10.000 ns、输入/输出延迟 2.000 ns min/max、统一 `BUFGCTRL_X0Y16`；无 false_path/multicycle。
- `tile4` 布线后 WNS **3.864 ns**、TNS 0、WHS **0.015 ns**、WPWS 4.5 ns、setup/hold/pulse fail 0；关键路径在 `u_dut/rows[0].cols[2].pe/neg_reg[2]/C -> sum_reg[41]/D`，12 级逻辑，路由占 56.672%，reg2reg slack 3.864 ns；PE 单元 16 个与预期一致，q/k 输入 32 bit 扇出 784/816。
- 配套 `enc8` WNS 4.907 ns、`dot1` WNS 4.591 ns、tile8 完整 WNS 1.683 ns 也通过；`tile8_full` 最紧路径是复位 `rst_n -> row_sum_reg[160]/R`（1 级逻辑，路由占 98.336%，slack 1.683 ns），内部 reg2reg slack 为 2.538 ns（3 级）。未对这些结果做任何约束修改或重试优化。

## 6. 8×8 停止位置

- 功能：Icarus 与 XSim 对 tile8 的数据集/控制/组合样本全部通过；数据集 51,200 输入 beat→12,800 行→102,400 score 检查，PE=64，首行边沿 35、末行 51210，4 块/全矩阵、满速首末 35/138、共 139 边沿（仅预编码、无气泡 QK 计数）。
- 物理：先做仅综合（199.3 s，资源可装下），随后按任务书进行一次默认完整综合+布局布线（451.1 s）：**PASS**，资源 7998 LUT（约 38.45%）、11232 FF（约 27.00%）、0 DSP、0 BRAM、832 CARRY4，WNS 1.683 ns、WHS 0.022 ns、17751/17751 网全布通、routing_errors=0、阻塞 DRC=0、未约束路径=0。**停止在此**：没有失败需要降级或改 block4×4，也没有继续调频；不进入 4C。

## 7. 仿真覆盖与负向验证

- **Icarus**：`enc8` 65536 全码 + 200 例×3×16×32=307,200 个实际编码（与原 digest 一致，并回填 dot/tile）；`dot0/1/2` 各 65536 穷举、12,000 混合符号随机、512 NaN 定向、102,400 数据集点积（`results/model.npy` 各 mode 独立输出一致）；`tile4/tile8` 数据集分别 25,600/12,800 行、102,400 score/模式检查；控制测试覆盖复位、错误掩码、连续块、负向/有符号、NaN 等。Icarus 共 121 条 PASS 记录。
- **XSim 2018.1**：`enc8` 65536 穷举与 307,200 序列；`dot1` 65536 编码对穷举（2,097,152 beats，invalid 1020，首/末边沿 34/2097154）；`dot0/2` 定向控制；5 个模块的控制测试；完整 `enc8→tile4` 样本流程（1024 编码→64 行→256 score，wave `ad006a83...`）与 mid 负读数示例（row0 col0 raw42=`3fffffd0000`=-196608，另 row1 col0=-59456、row1 col2=-157760，wdb 保留）。
- **Icarus/XSim 组合对拍**：5 模块（dot0/1/2/tile4/tile8）×5 样本（sample、edge_k_lsb、new_wide_14、fresh_near_00、fresh_wide_00）×2 模式（direct/mid）×2 节拍（pace0 无气泡/pace1 固定气泡）×2 仿真器 = **100 逻辑测试/200 次运行**，trace/output digest 与首末输出周期全部匹配。pace0：tile4 首 35/末 518（含边界 519 边沿）、tile8 首 35/末 138（139 边沿）；pace1：tile4 首 54/末 827、tile8 首 54/末 215。
- **负向变异**：在临时副本破坏量词 tie 规则（去掉 `|norm[12]`），首个失配在 raw_index=19（0x0013）、输出边沿 20，预期 0x1a 实际 0x19，共 48 处，checker rc=1、TB 报错；破坏阵列通道顺序，首个失配 block0 row0 col0 边沿35，预期 raw 4683392 实际 4942848，共 16 处，checker rc=1。正式 `rtl/fp8.v`、`rtl/tile.v`、`tb/tb_enc8.v`、`tb/tb_tile_stream.v` 变异前后哈希一致，变异体未用于综合。
- 完整原始日志、输出与波形在 `runs/icarus/`、`runs/xsim/`；汇总在 `reports/rtl.csv`（233 行，含 2 条隔离负向预期失败）与 `reports/xsim_combos.json`。XSim dot1 穷举原始 out/err 文件与 Icarus 的换行字节不同（CRLF/LF），按空白归一化后 token 完全相同并记录归一化 SHA；原始文件未改。
- **独立解压目录复验**（`runs/clean_reverify/`）：将暂存包复制到新的短路径目录（当时尚未生成 manifest，`manifest: null`），依次重建软件矩阵、Icarus enc8 65536 与 200 例、Icarus dot/tile 定向控制、`dot1/tile4` 的 Icarus+XSim 16 次子集运行（8 个比较）并运行官方 checker，5 步 rc 均为 0，总耗时 114.95 s；`matrix.csv`、`encE4/encE5/codes/mid.npy` 重建后文件 SHA 与包内原值一致，`model/dot1/tile4.npy` 与 `freeze.json` 未被改动且 digest 一致，子集 16 次运行/8 个比较全通过；复验后原完整 200 次组合报告已恢复，子集报告另存在 `runs/clean_reverify/subset_xsim_combos.*`。最终打包后的独立解压目录再单独核对 `manifest.sha256` 与官方 checker。

## 8. 旧接口不兼容与软件桥接（`reports/bridge.csv`，仅软件审计）

使用实际 `tile4` 输出（`results/tile4.npy`）检查旧 37-bit 无符号 UQ21.16 Softmax 接口：

- **direct（E4_QK）**：old152 共 38,912 个 score，负数 0，**RNE 后高溢出 512**（与旧 4A 预期 512 一致），RNE 前 raw 超 37-bit 上界 3355，非 16 位小数格点 0；max_raw=549,755,813,888。fresh48 高溢出 0。高位溢出必须由下游截幅/扩展处理，旧 37-bit 接口不可直接装下。
- **mid（离线有符号中点）**：old152 负数 **19,458**、高溢出 0、**非 16 位格点 421**（与旧 4A 预期一致）；all200 为 25,778 负 / 647 非格点。旧无符号 37-bit 接口无法直接表示负数，且 18→16 位 RNE 后仍有非格点差异（mid 647 个，direct 0 个）。
- **在线 Softmax 差异**：每模式 200×16×17=54,400 个差值；sign-extend 到 43-bit 做宽减法后全部非负；18→16 位 RNE 后 d16 可落入 37 bit；跨块最大值相等行 direct 298、mid 132。E0 截幅界 524,289（超出旧零区 `>524288`），clamped 数 direct 21,270 / mid 21,248，均保持旧输出；E1 界 1,048,577，clamped direct 16,560 / mid 16,526。旧零区规则与理想值误差 E0 MAE ~9.7e-4（direct）/1.25e-3（mid），E1 ~8.7e-5/1.1e-4。
- **V 往返**：15 位到旧 8-bit/raw 语义时，E4 的 `0x78` 表示值 **256**（宽格式），all200 共 **4593** 次（old152 4466、fresh48 127），旧 UQ8.8 raw>65535 同样 4593 次；非格点 0；roundtrip raw 绝对平均差 110.586，最大 2048（real 8.0）。旧下游 8-bit/raw 路径必须加宽/截幅并显式报告 value=256，不能直接沿用。
- 以上仅为软件桥接，不宣称完成旧整机 RTL 集成；V4-RH、SRAM、在线中心、压缩、在线存储与调度仍属项目后续范围。

## 9. 未解决与后续边界

- `mid` 仍为离线有符号参考，硬件未实现在线极值/中心缓存；需要在线中心时属于后续范围。
- QK 阵列吞吐是预编码、及时供数条件；单个 `enc8` 不能同拍供应全部通道，实际在线编码/预存/停顿/读回开销未并入吞吐数，也未宣称相对旧 1059 周期的整机加速。
- E5M2 仅软件对照；XSim 穷举仅覆盖 `enc8`/`dot1`；旧接口桥接仅软件；未做功耗/SRAM 带宽/Fmax/上板/比特流；未做 4C。详见 `reports/limitations.md` 与 `reports/failures.md`。

## 10. 主要产物索引

- 数据与矩阵：`results/matrix.csv`、`results/{encE4,encE5,codes,mid,model,dot0,dot1,dot2,tile4,tile8}.npy`、`reports/summary.csv`、`reports/ranking_stats.csv`、`reports/precision_counterexamples.json`。
- 仿真与复验：`reports/rtl.csv`、`reports/xsim_combos.{json,csv}`、`reports/xsim_combo_matches.csv`、`reports/enc_runs.json`、`reports/ctrl_runs.json`、`runs/negative_mutations/summary.json`、`runs/clean_reverify/`。
- 物理与脚本：`reports/synth.csv`、`runs/vivado/synth_summary.json`、`runs/vivado/<target>/`、`reports/vivado4a_parity.json`、`rtl/CHANGES.md`、`scripts/phase4b/vivado4b.py`。
- 4A 勘误：`reports/errata4a.md`、`reports/rtl4a.csv`、`reports/errata4a_checks.json`。
- 图表与入口：`figures/`（CSV/SVG/PNG + 重建脚本）、`README.md`、`run.ps1`、`manifest.sha256`。
