# FlashAttention 阶段 3.6 交付说明（Review）

**结论：LUT 10 ns 未通过（四版均完整布通但 setup 负裕量，未达到 100 MHz）；按任务书 F5 推荐保留 V3 为正式候选。** V4-RH 联合版把 10 ns 失败端点从 V3 的 66 个降到 1 个（WNS/TNS -0.055/-0.055 ns），消除了 SRAM 地址/使能接口失败路径，但剩余 VPU 内部寄存器路径仍不满足 setup；其默认与 post-place `phys_opt_design` 分支均未通过。11 ns LUT/BASE2 下 V3 与 V4-RH 同档均通过（V3 LUT 11 ns +0.186、BASE2 11 ns +0.092；V4-RH LUT 11 ns +0.393、BASE2 11 ns +0.359），没有可验证的通过档位提升，且 V4-RH 资源与复杂度更高。本阶段不进入下一阶段；功能、逐拍差分、额外测试与物理证据全部保留。

## 四版本同条件 LUT 10 ns 物理对照（E1）

口径：Vivado 2018.1，`xc7a35tcpg236-1`，`flash_attention_top`，OOC，`P=C=1`，`HD.CLK_SRC=BUFGCTRL_X0Y16`，默认 synth/opt/place/route，无时序例外；仅代表该 OOC 边界。

| 版本/配置 | WNS (ns) | TNS (ns) | 失败端点 | 关键路径类别（数量，最差） | 路由资源 LUT/FF/BRAM36eq/DSP | 结果 |
|---|---:|---:|---:|---|---|---|
| V3 LUT 10 ns（REUSED） | -0.621 | -13.229 | 66 | sram_addr 33（-0.621）；sram_en 8（-0.470）；internal 25（-0.164） | 14647/24015/4/80 | 布通，setup 未通过 |
| V4-R LUT 10 ns | -0.994 | -16.163 | 62 | sram_addr 36（-0.994）；internal 26（-0.422） | 14710/24103/4/80 | 布通，setup 未通过 |
| V4-H LUT 10 ns | -0.425 | -3.397 | 8 | sram_en 8（-0.425） | 14775/24149/4/80 | 布通，setup 未通过 |
| V4-RH LUT 10 ns | -0.055 | -0.055 | 1 | internal 1（-0.055） | 14853/24237/4/80 | 布通，setup 未通过；默认主线保留 |
| V4-RH LUT 10 ns（phys_opt_post_place） | -0.055 | -0.055 | 1 | internal 1（-0.055） | 14853/24237/4/80 | 独立分支无改善，停止 |

四版均完整布通、路由错误 0、阻断 DRC 0、check_timing/约束覆盖/脉宽/异步通过，失败仅为 setup WNS/TNS 为负（hold WHS≥0、THS=0）。四版 DSP 均为 80（阵列 64 + VPU 16）、BRAM36 等效 4、0 锁存、无 IOB。主对照 10 项配置 = 4 项 V3 REUSED + 6 项新跑；加回退/对照/分支 5 项共 15 个配置均单独保留证据。

## 两模式补测与回退档位

| 配置 | 档位/策略 | 布通 | WNS/TNS (ns) | 失败端点 | LUT/FF/DSP | 结论 |
|---|---|---:|---:|---:|---|---|
| V3 LUT | 10 ns REUSED | 是 | -0.621/-13.229 | 66 | 14647/24015/80 | 基线失败 |
| V3 LUT | 11 ns 同档对照 | 是 | +0.186/0 | 0 | 14637/24015/80 | 同档对照通过；V4-RH LUT 11 ns 不构成相对档位提升 |
| V3 LUT | 15 ns REUSED | 是 | +1.588/0 | 0 | 14635/24015/80 | 已通过安全档 |
| V4-RH LUT | 10 ns default | 是 | -0.055/-0.055 | 1 | 14853/24237/80 | 默认结果，失败 |
| V4-RH LUT | 10 ns phys_opt_post_place | 是 | -0.055/-0.055 | 1 | 14853/24237/80 | 起始 DCP 已记录，分支无改善 |
| V4-RH LUT | 11 ns default | 是 | +0.393/0 | 0 | 14838/24237/80 | 首个合格档，停止中间扫描 |
| V4-RH LUT | 15 ns default | 是 | +1.974/0 | 0 | 14839/24237/80 | 已通过 |
| V3 BASE2 | 10 ns REUSED | 是 | -1.177/-20.107 | 51 | 15569/24151/80 | 基线失败 |
| V3 BASE2 | 11 ns 同档对照 | 是 | +0.092/0 | 0 | 15575/24151/80 | 同档对照通过；V4-RH BASE2 11 ns 不构成相对档位提升 |
| V3 BASE2 | 20 ns REUSED | 是 | +3.149/0 | 0 | 15566/24151/80 | 已通过安全档 |
| V4-RH BASE2 | 10 ns default | 是 | -0.022/-0.022 | 1 | 15791/24373/80 | 首错为 VPU 内部路径，进入 11 ns 补测 |
| V4-RH BASE2 | 11 ns default | 是 | +0.359/0 | 0 | 15778/24373/80 | 首个合格档，停止中间扫描（未运行 12.5/15 ns） |
| V4-RH BASE2 | 20 ns default | 是 | +4.850/0 | 0 | 15777/24373/80 | 已通过 |

所有 10 ns 失败均为 setup WNS/TNS 负，不是未布通；未测档位不宣称失败；BASE2 不与 LUT 外推。F3 post-place `phys_opt_design` 分支：起始 DCP 为分支自己的 `place.dcp`（SHA-256 `6ca9e52ca9f0535fadc0d30e1e8524cad2170f7b9a51387475246e45dc7f57df`），与默认基线 `place.dcp` 12 个条目哈希不同；`phys_opt_design` 生成了新 checkpoint（7 个条目哈希变化），post-physopt max-only WNS +0.509，但最终 route 仍为 -0.055/1 端点，与默认一致；详情及最差路径见 `reports/review.md`、`docs/physical_notes.md` 和分支目录 `branch_dcp_identity.txt`。

## 功能、协议与消融证据

- 冻结矩阵 106/106 PASS（V3 8、V4-R 8、V4-H 8、V4-RH 82），所有行整数 Golden 对照通过、输出误差 0、官方 TB 与监视器周期一致；sample normal 正式拍数 1059，stress 1233。
- 消融逐拍差分 12/12 PASS（Icarus 四版 P=C=1 × E0/E1 × normal/stress，`+BUS=1 +TRACE=1 +CYCLES=1`），总线/事件/周期与 V3 一致；24 个关键窗口 VCD 见 `reports/diff36_vcds.csv` 与 `runs/diff36/vcd/`。
- 额外测试 35/35 PASS（后端、loader、负例、模型证明）另加生命周期 12/12 PASS（V3/V4-RH × E0/E1 × ext/full/reset）；明细与独立运行/断言覆盖计数见 `reports/extra36.csv`、`reports/extra36_counts.md`。
- 基础 8 项门禁：V4-R/V4-H/V4-RH 各 8/8 PASS（`runs/physical/_gates/`）。
- 阶段 3.5 遗留已关闭：`docs/errata35.md`、`runs/smoke35/` 重新实测 4/4 PASS（保留旧记录）、V3 LUT/BASE2 10 ns 全量负裕量端点由原 DCP 导出并核对。
- Yosys 结构交叉检查 10/10 完成（`docs/yosys_notes.md`、`reports/yosys36.csv`），与 Vivado 结果分开列报，不混用。
- 约束/端口检查与告警分类：所有 run `check_timing` 干净、路由错误 0、阻断 DRC 0；`reports/warnings36.csv` 共 246 条均为工具/非阻断 DRC 告警（`vivado.log` 141、`route_drc.rpt` 105）；每 run 16 个综合源 staged 哈希复核 15/15 PASS。
- smoke35 重做 4/4 rc=0；smoke36 对候选包 A（SHA-256 `2e1f86536315e1990cc2fefe833cdb5ac3a300410d0ee353fbb976bcb1f00507`）干净解压复验 5/5 PASS（含 XSim 与 H 定向），证据见 `docs/smoke36.md` 与 `runs/smoke36/`。

## 版本与开关定义

| 版本 | loader | backend | build_id |
|---|---|---|---|
| V3 | Phase-3.5 冻结 | Phase-3.5 冻结 | p35-ram-1d87c9ee66ac |
| V4-R | Phase-3.6 新 loader（R） | Phase-3.5 冻结 | p36-ram_addr-c9fa3ff6d333 |
| V4-H | Phase-3.5 冻结 | Phase-3.6 新 backend（H） | p36-head-6c9dfef65518 |
| V4-RH | Phase-3.6 新 loader（R） | Phase-3.6 新 backend（H） | p36-joint-590ef4d17082 |

- `EXP_MODE`（仿真 `E`）：0=LUT 指数 ROM，1=BASE2 指数 ROM；物理报告用 `exp=0/1`。
- `ENABLE_PREFETCH`（`P`）：loader 预取缓存开关，默认 1；`ENABLE_CROSS_Q`（`C`）：跨 Q 复用开关，默认 1。
- `P35_BLOCK_SM`：仅仿真定义的宏，使测试平台使用阶段 3.5 块 softmax 顶层接口；不进入综合源清单。
- `stress` 仅用于验证封装，不在正式顶层打开。R 与 H 的改动、握手和边界见 `docs/design.md`；原型到正式补丁见 `docs/prototype_patches.md`。

## 握手与接口约定

- 正式顶层为官方 `flash_attention_top`；`start` 在空闲时接受，`busy` 运行期间保持，`done` 为单拍完成脉冲；运行中复位可恢复并保留目标地址。
- 外部 SRAM 读/写节奏由 `load_valid/load_ready` 及读请求/响应握手约束；R 改动仅预计算首地址与递推，不改变合法读拍、stall 优先级、越界拒发和无请求退出语义；H 改动保持 FIFO 深度 16、134 位队首镜像、空/单元素旁送和有元素才弹出语义。
- 总线仅在合法访问期间活动，完成后静默；监视器逐拍检查地址、数据、使能和计数；负例 TB 注入 8 类定向故障确认可检测。

## 工具版本与完整命令

环境（`runs/logs36/doctor36.log`）：Python 3.13.16；WSL Icarus Verilog 12.0；WSL Yosys 0.33；Vivado/XSim v2018.1 (64-bit)，器件 `xc7a35tcpg236-1`；WSL bash。无额外第三方包。

```sh
python scripts/doctor36.py --probe-vivado --log runs/logs36/doctor36.log
python scripts/verify_manifest36.py
python qa36/check36.py .
python scripts/fa36.py single --version V4-RH --exp 0 --profile normal --sim icarus
python scripts/fa36.py matrix
python scripts/fa36.py matrix --reuse
python scripts/fa36.py extra --part all
python scripts/fa36.py diff
python scripts/fa36.py physical yosys
python scripts/check_base8_36.py
python scripts/fa36.py physical --e1 --workers 3
python scripts/fa36.py physical --e2e4 --workers 3
python scripts/fa36.py physical --export-reused
python scripts/fa36.py physical --parse-only
python scripts/physical36.py --run-spec V4-RH_lut_11ns:V4-RH:0:11.0 --workers 1
python scripts/physical36.py --run-spec V3_lut_11ns:V3:0:11.0 --workers 1
python scripts/physical36.py --run-spec V4-RH_base2_11ns:V4-RH:1:11.0 --workers 1
python scripts/physical36.py --run-spec V3_base2_11ns:V3:1:11.0 --workers 1
python scripts/physical36.py --run-spec V4-RH_lut_10ns_physopt_post_place:V4-RH:0:10.0:phys_opt_post_place --workers 1
python scripts/branch_identity36.py
python scripts/check_staged36.py
python scripts/refresh_physical_analysis36.py
python scripts/reports36.py
python scripts/acceptance36.py
python scripts/fa36.py summary
python scripts/package36.py --output <短路径>/FlashAttention_Phase36_Review_A.zip
python scripts/smoke36_verify.py   # 在解压后的候选包 A 根目录执行
python scripts/package36.py --output <短路径>/FlashAttention_Phase36_Review.zip
python scripts/compare_ab36.py <A.zip> <B.zip> --report <外部报告路径>
python scripts/verify_package36.py <解压后的B> --zip <B.zip>
python scripts/fa36.py reverify
```

物理实现使用短工作目录 `C:/fa36phys/<config>`；固定 XDC 为 `constraints/phase35_ooc.template.xdc`（逻辑内容与 `constraints/phase36_ooc.template.xdc` 相同，仅首行注释不同），读在综合前，单时钟 `clk`，所有非时钟输入（含 `rst_n`）与全部输出 2.000 ns max/min，无 false path/multicycle/异步组或其他例外，无 `DONT_TOUCH`。回退按 F2/F3 在 10 ns 失败后只运行了上列档位与对照；V4-RH LUT/BASE2 11 ns 首个合格档即停止，未运行 12.5/15 ns（BASE2）或 LUT 20 ns。详细构建、复验与打包流程见 `docs/from_zero.md`。

## 风险、限制与未决事项

- 仅报告该 OOC 边界下实际运行档位；LUT 10 ns 未通过（四版失败均完整布通/零路由错误/零阻断 DRC，仅 setup 负裕量），不做上板、bitstream、功耗或实测最高频率结论，不从单次 WNS 反推 Fmax；未运行的档位不宣称失败。
- V4-RH 的 10 ns 剩余最差路径为 `pending_row_reg[0]/C → u_vpu/g_mul[7].u_mul/lo_reg/B[3]`（7 级，data 8.074 ns，logic 1.386/route 6.688）；BASE2 10 ns 首错为 `d_rescale_issued_reg/C → u_vpu/g_mul[4].u_mul/lo_reg/A[5]`（-0.022 ns）；post-place `phys_opt_design` 分支无改善。是否在下一阶段针对 VPU 内部路径做结构优化由项目方决定，本阶段未改流水拍/仲裁/FIFO/封装。
- `docs/errata35.md` 记录并更正阶段 3.5 资源/统计表述；原阶段 3.5 报告原样保留在 `reports/phase35_reference/`，原包与原始记录未改动。
- H 定向 TB 因 Icarus 不能 force 非打包数组元素采用模块级合法夹具（`runs/extra36/H_fixture_limitation.md`）；整机行为由矩阵与逐拍差分覆盖；`est_f_arr` 强制仅在受支持环境验证，无静默仿真器回退。
- 端点表中 `clock_skew_ns` 与 compact 导出缺失属性按 N/A 记录原因并在详细报告保留；Yosys 与 Vivado 结果独立报告；DCP 仅本机保留，不入包（索引与 SHA 见 `reports/dcp_index.csv`）。
- 两次回退运行曾因外层 10 分钟任务超时在 place/synth 中途被终止，已保留追加日志并完整重跑后取证；最终结果只取完整 summary。未决事项：10 ns 100 MHz 目标未达到；V3 保留为正式候选，V4-RH 作为同档 11 ns 的已验证联合备选。

## 证据索引

- 汇总与结论：`reports/summary36.json`、`reports/review.md`、`reports/acceptance36.md`
- 仿真：`reports/phase36_matrix.csv`、`reports/extra36.csv`、`reports/extra36_counts.md`、`reports/diff36.csv`、`reports/diff36_vcds.csv`、`runs/matrix/`、`runs/extra36/`、`runs/diff36/`、`runs/smoke35/`、`runs/smoke36/`
- 物理：`reports/physical36.csv`、`reports/run_index.csv`、`reports/resources36.csv`、`reports/warnings36.csv`、`reports/endpoint_*.csv`、`reports/worst_paths36.csv`、`reports/directed_paths36.csv`、`reports/physical_acceptance.csv`、`reports/staged_hashes36.csv`、`reports/yosys36.csv`、`reports/dcp_index.csv`、`runs/physical/`
