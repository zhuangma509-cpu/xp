# FlashAttention 阶段 3.6.1 一页说明

**最终结果：V4-RH LUT 10 ns 通过（A：WNS +0.063 ns，0/67957 setup 失败），V3 LUT 10 ns 同策略未通过（E：−0.584 ns，66/67513 失败），V4-RH BASE2 10 ns 同策略通过（F：+0.008 ns，0/68333 失败）。** 新增策略/复演 4 次（A、REPLAY_A、E、F），默认 DCP 恢复 0 组；A 严格通过后 B/C/D 未运行，G 为 `G_NOT_TRIGGERED`（A–D 非全失败且主线已过）。未进入阶段 4。

## 关键结论

- 旧分支（Phase 3.6 `V4-RH_lut_10ns_physopt_post_place`）因布局后 WNS +0.509 ns 触发 `Vivado_Tcl 4-383` 自动跳过，`4-232` 确认网表未改，最终 −0.055 ns / 1 失败；只作跳过证据，不作为输入。
- **A**：实际执行并改动（日志 `32-710/32-735`，优化 1 个 cell/net；输入/输出探针显示 `u_mul_i_32` LUT5→`_32_comp` LUT6、`u_mul_i_69` LUT6→`_69_comp` LUT5 替换改名，网络引脚重排）；原最差路径 `pending_row_reg[0]→g_mul[7].u_mul/lo_reg/B[3]` −0.055→+0.654 ns；当前最差 `pending_row_reg[0]→g_mul[5].u_mul/lo_reg/B[4]` **+0.063 ns**（7 级，route 占 82.592%），近临界 2 条。
- **REPLAY_A**：同一输入、同一命令、全新进程，报告/时序/资源/路径与 A 一致，复演通过；两结果 DCP 字节 SHA 不同（`94b279c6…` vs `2b3d9152…`），仅报告一致。
- **E**：实际执行并改动（32-735/32-745；WNS Gain 0.037 ns，TNS Gain 0.633 ns），但 WNS −0.584 / TNS −12.595 ns，66 个失败端点（33 `fifo_f→sram_addr`、8 `loader→sram_en`、18 `pending_row→g_mul`、7 `FSM→array c_out`）；最差 `fifo_f_reg[3][0]→sram_addr[21]` −0.584 ns，未达到 10 ns。
- **F**：实际执行并改动（32-710/32-735；`_84` 改名 LUT6，新增 2 个 LUT3 复制单元并保留旧 LUT5）；原最差 `d_rescale_issued→g_mul[4]` −0.022→+0.168 ns，当前最差 `a_arr_reg[1][7]→g_mul[4].u_mul/lo_reg/A[5]` **+0.008 ns**（6 级，route 占 84.672%）。
- **额外硬件代价**：A 相对输入资源不变（LUT 14853、FF 24237、BRAM36 等效 4、DSP 80）；F 相对输入 **+2 个 LUT3**（LUT 15791→15793，FF 24373、BRAM 4、DSP 80 不变；工具摘要 `Added Cells 0` 与探针实际 +2 的差异见复核报告）。
- **建议保留版本**：优先保留 **V4-RH LUT 10 ns（方案 A）**；**V4-RH BASE2 10 ns（方案 F）** 也通过，可并列保留；Phase 3.6 的 11 ns 原始通过档保持不动，可作保守回退。固定样例 1059 拍（BASE2 压力 1233 拍）；11 ns 11.649 µs → 10 ns 10.590 µs，对应时钟档位比 1.10、计算时间少约 9.09%（仅基于实际 10 ns PASS 档位，不代表上板/实测 Fmax/功耗）。

## 前置版本与证据边界

- 前置为冻结 **Phase 3.6**：`FlashAttention_Phase36_Review.zip`，SHA-256 `3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae`（4623 条）；其 11 ns 原始通过档：V3 LUT +0.186/+0.012，V4-RH LUT +0.393/+0.023，V3 BASE2 +0.092/+0.003，V4-RH BASE2 +0.359/+0.016 ns。本包未修改该归档、原 Phase 3.6 树和任何输入 DCP。
- 所有结果均为 Vivado 2018.1、`xc7a35tcpg236-1`、`flash_attention_top`、OOC、10.000 ns、`HD.CLK_SRC=BUFGCTRL_X0Y16`、402 端口（227 出/175 入）的真实 post-route 重开报告；A/REPLAY/E/F 路由完整、0 routing error、0 阻断 DRC、`check_timing` 0 异常、0 未约束端点、1 时钟、0 例外；A/E/F 均无 hold/pulse 失败。
- 功能层：对冻结 Phase 3.6 zip 重验 manifest/106 条证据/12/12 旧证据对比全部通过；原版 RTL 的新鲜 Icarus+XSim 冒烟 4/4 PASS（LUT 官方样例 1059 拍、BASE2 压力 1233 拍、512 字摘要与期望一致）。**RTL 冒烟不证明实现网表全部行为；本阶段只作 OOC 物理收尾，不上板、不宣称 Fmax/功耗或阶段 4。**

## 两条复跑/恢复命令路径

以下 `<PKG361>` 为解压后的本包根目录（Vivado 依赖本机 2018.1，默认路径 `D:/Xilinx/Vivado/2018.1/bin/vivado.bat`）；`<PHASE36_ROOT>` 为 Phase 3.6 冻结工程根目录。

**路径 1：从本地既有 DCP 复跑 A（不重建上游）**

```bash
cd <PKG361>
python scripts/run_trial361.py --run-id A_LOCAL --branch A --step A --version V4-RH --exp 0 \
  --input-dcp <PHASE36_ROOT>/runs/physical/V4-RH_lut_10ns/route.dcp \
  --expected-input-sha 16f8ec025f48d1d164f4b59a91ef8fbe6af7a7a1e991d3e0a97b929bbd882738 \
  --tcl scripts/trial361.tcl --out <FRESH_RUN_DIR>
python scripts/reopen_export361.py --run-id A_LOCAL_REOPEN --label "local rerun" \
  --dcp <FRESH_RUN_DIR>/result.dcp --tcl scripts/reopen_export361.tcl --out <FRESH_REOPEN_DIR>
python scripts/audit361.py <FRESH_RUN_DIR>/after <FRESH_RUN_DIR>/vivado.log
python scripts/audit361.py <FRESH_REOPEN_DIR> <FRESH_REOPEN_DIR>/vivado.log
```

同法替换输入与 `--branch E --step E --version V3 --exp 0`（`da537fdc…`）或 `--branch F --step F --version V4-RH --exp 1`（`ff336066…`）可复跑对照；输入 SHA 均见 `reports/dcp361.csv`。三组输入 DCP 本阶段均核验存在且未改动，因此**实际默认恢复为 0/3 组**。

**路径 2：DCP 缺失时从冻结源码恢复默认基线（REBUILT，最多 3 组；本阶段未执行）**

```bash
# 在全新、无中文的短目录 <PHASE36_ROOT> 解压 Phase 3.6 冻结 zip，并校验/重建默认基线
python scripts/verify_manifest36.py
python scripts/physical36.py --run V4-RH_lut_10ns --workers 1
# 需要时另跑 --run V3_lut_10ns 或 --run V4-RH_base2_10ns（每组仅一次）
# 恢复产物含 opt/place/route，路由 DCP 位于
# <PHASE36_ROOT>/runs/physical/V4-RH_lut_10ns/route.dcp
```

恢复得到默认 `route.dcp` 后，将其路径和 `--expected-input-sha` 填入路径 1 的 `run_trial361.py` 即可（恢复的默认基线若已通过，只算独立复核，不计入 A/B 收益）。功能复核可直接运行 `python scripts/recheck_functional361.py --phase36-zip <PHASE36_REVIEW_ZIP> --work <FRESH_WORK> --out <FRESH_OUT>`。

## 包内导航

`reports/review.md`（结论、逐项原因、未决事项）；`reports/trials361.csv`（全部尝试含 NOT_RUN/跳过/复演）；`reports/endpoints361.csv`、`reports/tracked_paths361.csv`、`reports/metrics361.csv`（逐端点/路径/状态）；`reports/dcp361.csv`（22 个输入与输出 DCP 身份、SHA、保留位置）；`runs/`（各实验 before/after、命令、日志、重开、补充、冒烟；本包不含 DCP/bit/vvp）；`scripts/`、`constraints/`、`manifests/`。
