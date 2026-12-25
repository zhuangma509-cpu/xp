# 定点 RTL 协议、仿真覆盖与联合集成边界

## 1. 参数化无符号量化器 `rtl/phase4a/quantizer4a.v`

`quantizer4a #(SRC_I, SRC_F, DST_I, DST_F, RNE)`：

- 输入 `x[SRC_I+SRC_F-1:0]` 和输出 `narrow[DST_I+DST_F-1:0]`、`backfill[SRC_I+SRC_F-1:0]`、`sat`。
- `DROP = SRC_F - DST_F`；`DROP==0` 和 `DROP>0` 两套 `generate` 分支。`DROP>0` 只使用整数位选：`q=x[SW-1:DROP]`、`r=x[DROP-1:0]`，RNE 用 `r > HALF` 或 `r==HALF && q[0]`；`round_inc` 与 `{1'b0,q}` 相加为 `QW+1` 位，保留最高进位后再与目标最大值比较；饱和时 `narrow` 强制全 1、`backfill` 零扩展后左移 `DROP`。因此不存在负索引、零宽 part select、有符号截断进位或漏饱和。
- 注册包装 `quantizer4a_reg`：`valid_in` 采样并携带 `x`；下一个上沿更新 `valid_out/narrow/backfill/sat`，延迟明确为 1 拍；`valid_in=0` 时数据保持；同步低有效 `rst_n` 清零 valid 与数据寄存器。
- TB `verification/phase4a/tb_quantizer4a.sv` 同时测组合核心与注册边界，逐向量打印 `PASS: ...` 或带首个差异的 `FAIL`，并统计断言数/错误数。
- 单元覆盖 27 种不同格式/舍入：对 0..65535 做全码扫描；P/A 目标（源 UQ1.15）对 0..32768 做全码扫描；S/U/D 目标每个至少 4096 个随机+边界特殊向量。Icarus 27/27 PASS；XSim 4 个格式 PASS：`input_qkv8_4_rne`（UQ8.8→UQ8.4 RNE）、`input_range2_uq2_6_rne`（UQ8.8→UQ2.6 RNE）、`pa_uq1_7_rne`（UQ1.15→UQ1.7 RNE）、`guard_d4_16_rne`（UQ8.8→UQ8.16 RNE）。汇总共 779,406 向量、5,456,058 次断言；见 `runs/phase4a/quantizer/quantizer_summary.json`。
- 负向变异测试：在 `input_qkv8_4_rne` 的向量索引 9 注入错误期望后，TB 失败并指出差异（`runs/phase4a/quantizer/_negative_mutation/`）；说明测试平台能检出错误而不是只报 PASS。

## 2. 32 项串行窄位宽点积 `rtl/phase4a/dot32_4a.v`

4 个版本（`W=输入位宽, SUM_F=输出小数位, SHIFT=SUM_F差值`）：

| 版本 | W | SUM_F | SHIFT | ACC_W |
|---|---|---|---|---|
| REF | 16 | 16 | 0 | 37（实际累加器 37 位，输出端口固定 `[36:0]`） |
| QKV4 | 12 | 8 | 8 | 29 |
| QKV2 | 10 | 4 | 12 | 25 |
| QKV0 | 8 | 0 | 16 | 21 |

协议：

- 每个点积输入 32 个串行 (a,b) 拍；`in_valid` 接受乘积，不连续/气泡拍不推进计数；第 32 拍标记 `last`；累加器在下一拍输出完整 37 位 `s_raw` 并置 `out_valid` 一拍，同时清零累加器以支持下一笔立即开始（**II=1**）。
- 首个输入拍到 `out_valid` 共 32+1=**33 个捕获沿**；乘积寄存器宽度 `2W`，累加前零扩展到 `2W+5` 位；输出前零扩展到 37 位再左移 `SHIFT`（无符号扩展，绝不回填/窄化乘法结果）。
- 同步低有效复位清计数、乘积/最后标志、累加器、sum 与 `out_valid`；复位优先，能在第 32 拍前/中安全丢弃半笔。
- TB `tb_dot32_4a.sv` 逐笔比对期望 `s_raw`；`tb_dot32_control.sv` 定向测背靠背 II=1、随机气泡、最后一拍前复位恢复、最后一项必须计入及固定 33 沿延迟，并检查输出计数/无残留。
- Icarus：4 版本 × 38912 点积 = **155,648** 个点积全部通过（每版本 1,245,184 个输入拍、38,913 断言及定向控制 6 事务/31 气泡/16 断言）；XSim：每版本 `sample/max/edge_k_lsb` 三个 case 通过。汇总 `runs/phase4a/dot/dot_summary.json`。

## 3. 量化器接原 V4-RH 核心的联合仿真

脚本 `scripts/phase4a/rtl4a.py`，TB `verification/phase4a/tb_stage1_quantizer.sv` 与冻结官方 TB/顶层不改。

1. **阶段 1｜真实量化器**：三个真实 `quantizer4a_reg` 实例按配置逐字处理 512 个输入原始 Q/K/V 16-bit 码，输出 RTL 回填内存镜像与 Q/K/V 饱和计数；软件按同一整数语义从原始码独立算出期望回填与饱和计数。校验 RTL 回填字列表逐字等于软件期望、RTL 饱和计数等于期望、原始输入摘要不变。
2. **阶段 2｜原核心**：只把阶段 1 的 **RTL 回填内存镜像** 复制进原 V4-RH 核心的输入 .mem（附 SHA-256 校验），使用未修改 RTL/ROM/官方 TB/压力监视器重构并仿真；期望输出由软件精确模型对同一 RTL 回填镜像计算。核心输入只来自真实 RTL 量化器输出，不以软件数组替代。预处理时间单独记录，不计入核心周期。
3. 覆盖与唯一性：`qa4a/integration.csv` 102 条唯一键（`sim,case,config,exp,profile`），实测 `reports/rtl4a.csv` 中联合行 **100 普通 + 2 压力 = 102 行全部 PASS**，无遗漏/重复；另有 27 量化器单元行 + 4 点积单元行，共 133 行。普通联合：Icarus 84 行 + XSim 16 行；压力联合：Icarus 2 行（`edge_k_lsb K6 e0/e1`）。16 个同时有 Icarus 与 XSim 的普通键逐字摘要/周期一致。
4. 周期与摘要：`sample REF` 在 Icarus/XSim、LUT/BASE2 均为 **1059** 周期；普通行 1059 周期；压力 `edge_k_lsb K6` 为 **1233** 周期。每行报告 config、status、期望/实际摘要、错误计数、周期、日志路径。

**明确边界**：联合仿真只集成输入 Q/K/V 的真实量化器 + 原核心，**未**把 P/A/U/D 窄化或 GUARD/Exp 定点位宽集成进完整芯片，未改 SRAM 带宽/物理宽度、缓存生命周期或接口；压力监视器/官方顶层未改。因此 102 条联合结果只证明该输入量化路径与原核心配合正确，不代表 13984 行软件配置都能在整机 RTL 运行，也不代表整机资源随配置缩放。

## 4. 仿真工具与日志位置

- Icarus 通过 WSL 调用（12.0），编译/仿真日志在对应 `runs/phase4a/quantizer/<fmt>/`、`runs/phase4a/dot/<ver>/`、`runs/phase4a/joint/` 行目录。
- XSim 通过 Vivado 2018.1 `xvlog/xelab/xsim`，日志同目录 `xsim_*` 文件；`.pb/.jou/.vvp` 为临时产物，不进入交付包；新解压包运行 `--only` 会自动重新编译。
- 汇总：`runs/phase4a/quantizer/quantizer_summary.json`、`runs/phase4a/dot/dot_summary.json`、`runs/phase4a/joint/joint_summary.json`、`runs/phase4a/joint/joint_rows.json`。
