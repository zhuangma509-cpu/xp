# Phase 3.5 Review 报告

## 1. 范围与版本

- 任务边界：N=16、d=32、单头、无 mask/额外缩放、UQ8.8、Q-first、kb=0→1、一个 8×8 脉动阵列、8 路 VPU、两个倒数单元、官方 402-bit 顶层与 Golden 语义、UQ8.8 RNE/饱和与官方 ROM 不变。
- 版本均由 `manifests/V*.json` 显式给出源文件与 SHA-256，每个清单唯一正式顶层 `flash_attention_top`；`qa/baseline.sha256` 保护第三阶段原始 21 个基线/官方文件，`official/code` 与 `code` 官方六原件未改。
- V0 `base` `p35-base-fd2f2dd53039`：第三阶段原工程，官方样例 1229 周期。
- V1 `sched` `p35-sched-d47fd01316c5`：仅后端调度版 `p3_backend_sched.v`，1139 周期（−90）。
- V2 `pipe` `p35-pipe-d97e79c28ec6`：核心 `flash_attention_core_pipe.v` + `opt_sm.v`/`opt_exp_lane.v`（不实例化旧 `softmax_frontend`/`exp8_row`，保持官方两套 ROM），1059 周期（−80）。
- V3 `ram` `p35-ram-1d87c9ee66ac`：loader `phase2_loader_ram.v`（Q/A/B 缓存 RAM 化），1059 周期（与 V2 逐拍一致）。

## 2. 功能与验证结果

- 冻结矩阵：`reports/phase35_matrix.csv` 共 106 行全部 `PASS`；V0/V1/V2 各 8 行（8 样例×E0/E1×P=C=1×normal/stress×Icarus/XSim），V3 82 行（8 样例×8 P/C 组合×normal/stress×Icarus/XSim + 25 固定输入×E0/E1×P=C=1×normal×Icarus），另含官方原稿 `tb_flash_attention.v` + `simple_sram_8port.v` 对照；所有行独立 Golden 期望、独立目录、真实读/写计数（Q/K/V 64/128/128、O 64、512 地址唯一、16384 MAC）与 0 mismatch；跨仿真器同配置周期一致。
- 额外测试：`reports/extra_tests.csv` 共 85 行全部通过，包括 19 项单元/穷举（`opt_exp_lane` 单 lane d=0..1048576 全扫、8 lane 不同值/tag/停顿/复位、loader/VPU/倒数/后端单元）、10 项生命周期/复位、22 项压力钩子与 trace、11 项负向检查（篡改期望、重复写、错误 tag 等均按预期失败并定位）、9 项 lint/位宽审查、14 项周期归因。详见 `reports/warnings.md`。
- 周期与等待归因：V0 1229→V1 1139（−90，两组 CORR/写排空 45×2，批间隔 29→16）；V1→V2 1139→1059（−80，四 SM 块 34/40/34/40→17×4）；V3 与 V2 周期一致。V3 P/C：P1C1=1059、P1C0=1124（+65）、P0C1=1185（+126）、P0C0=1250（+191），P 与 C 增量严格可加；`prefetch_overlap` 仅背景观测量，不参与相加。`wait_cycles` 旧口径 233 实为 GROUP_WAIT+FINAL_WAIT，不是纯外部访存等待。完整逐拍证据见 `reports/cycles.csv`（1204 行）与 `reports/cycles35.md`、`runs/extra/cycles/`。
- V3 P=C=1 压力模式：1233 周期、FIFO 峰值 16、冲突 29 次；V2/V3 确定性压力激励下总线逐拍一致；V0/V1/V2/V3 全部配置 E0/E1 在 normal 下与自身 Golden 一致，跨仿真器周期一致。

## 3. 物理实现结果（Stage F）

- 详细记录见 `docs/physical_notes.md`、`reports/physical_summary.md`、`reports/physical.csv`（64 行，精确匹配 `qa/physical_header.csv` 25 列）、`reports/key_path_comparison.md`、`reports/yosys_vivado.md`。
- 16 个 OOC 实验（`xc7a35tcpg236-1`、`flash_attention_top`、`-mode out_of_context`、`-flatten_hierarchy none`、默认 opt/place/route 指令、固定 `HD.CLK_SRC=BUFGCTRL_X0Y16`、综合前读入单时钟与 2 ns min/max 边界延迟 XDC）全部完成布线（routing_errors=0、unrouted=0），无阻断 DRC，`check_timing` 无未约束/无时钟问题，hold/pulse-width 均通过。
- 通过 OOC 时序（WNS/WHS≥0、TNS/THS=0、route complete、无阻断 DRC）：`V0_lut_20ns`（WNS +0.057）、`V3_lut_15ns`（+1.588）、`V3_lut_20ns`（+3.308）、`V3_base2_20ns`（+3.149）、`V2_lut_20ns`（+4.342）、`V2_base2_20ns`（+4.397）。
- 未通过时序但完整布线：10ns 下 V3 LUT −0.621 / BASE2 −1.177；V2 LUT −0.950 / BASE2 −1.019；V0 LUT −7.108 / BASE2 −13.652；V1 LUT −6.163 / BASE2 −14.035；另 V0 BASE2 20ns −4.521、V0 LUT 15ns −3.357。失败端点均集中在旧 Softmax/Exp 长路径（V0/V1）或后端输出 `fifo_*→sram_addr/wdata` 路径（V2/V3），保留失败报告与日志。
- 资源：全部 run 在预算内（最大 LUT 20503/20800，最大 FF 36437/41600，BRAM36=4/50，DSP=80/90）；结构核对为 1 个阵列、8 个 `p3_mul35`、DSP 阵列 64 + VPU 16，OOC 无 IOB buffer，402 位业务端口保留；8 个 ROM 实例与全部非零 INIT 已逐 LUT/MUXF 核对。
- DSP 两工具分别报告：Vivado 全部 80；Yosys E0 全 80、E1 V0/V1 96、V2/V3 88（`reports/yosys_vivado.md`），未按较小值合并。
- V3 vs V2：周期相同（1059），V3 资源更小（LUT 14636 vs 17539、FF 24015 vs 36301（LUT）；BASE2 15566 vs 18471 LUT、24151 vs 36437 FF），V3 loader 66 RAM32M 替代 12288 FDRE；V3 通过 15ns/20ns（LUT）与 20ns（BASE2），V2 仅验证 20ns 通过、10ns 差约 1 ns。推荐 V3。

## 4. 执行时间与限制

- 实测官方样例拍数 N：V0 1229、V1 1139、V2 1059、V3 1059。共同通过档 LUT 20ns：V0 24.58 µs、V3 21.18 µs（同频约 1.1605×）；V3 已验证最快 LUT 档 15ns：15.885 µs，V0 最快仅 20ns。BASE2 仅 V3 在 20ns 通过，无 V0 成对通过档，不声明 BASE2 成对收益。
- 限制：OOC 不解决 cpg236 封装用户 IOB 不足，不代表上板成功或实测 Fmax；10ns V3 输出端口路径仍有约 0.6–1.2 ns 缺口；未测量动态功耗/能耗，未做 retiming/phys_opt 额外实验；DCP 本地保留并列入 `reports/dcp_index.csv`；早期 ROM filter 偏差已由独立探测归档并仅在派生 summary 修正，原始日志/报告保留。
- 归档结构：`README.md`、`docs/`、`rtl/`、`official/`、`model/`、`verification/`、`scripts/`、`constraints/`、`qa/`、`reports/`、`runs/`、`manifest.sha256`。未包含任务书/PDF、虚拟环境、工具安装、许可证、账号、整盘缓存或对话记录。
