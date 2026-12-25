# 告警与位宽/锁存处置（Phase 3.5）

本报告区分第三阶段遗留告警与本阶段新增告警；所有工具均按原等级输出，未使用 `-nowarn`、翻译屏蔽、DRC 降级或虚假 false path。原始日志位于 `runs/lint/`、`runs/physical/` 与 `runs/matrix/`。

## 1. 工具与总体计数

| 工具/检查 | V0 base | V1 sched | V2 pipe | V3 ram | 来源 |
|---|---|---|---|---|---|
| Icarus 12.0 `-Wall`（E0+E1） | 11 类 / 22 行（@* 数组敏感） | 同 11 类 | 同 11 类 | 同 11 类 | `runs/lint/<V>/e{0,1}/icarus_wall.log` |
| Icarus 其它类别（宽度/未驱动/多驱动/无时钟/组合环） | 0 | 0 | 0 | 0 | 同上 |
| Yosys 0.33 pre-opt check | 0 problems | 0 | 0 | 0 | `runs/lint/<V>/e{0,1}/yosys_lint.log` |
| Yosys memory→register 提示（唯一） | 21 | 21 | 26 | 23 | `runs/lint/<V>/lint_summary.log` |
| Yosys pre-opt 锁存推断信号 | n, jw + E1 旧 Base2 四个临时变量 | 同 V0 | 仅 n, jw | 仅 n, jw | 同上 |
| Yosys post-opt `select -assert-none t:$dlatch t:$adlatch` | 通过（0 锁存） | 通过 | 通过 | 通过 | 同上；`runs/physical/yosys_crosscheck/*/yosys_synth_xilinx.log` |
| Yosys pre/post-map 意外 `$div/$mod` | 0 | 0 | 0 | 0 | `runs/physical/yosys_crosscheck/*/yosys_synth_xilinx.log` |

## 2. 第三阶段遗留告警

1. **Icarus `@* is sensitive to all N words in array`（每版 11 行）**：`rtl/phase2/p_cache.v:88` 的 `p_mem`（64 字）以及 backend 中 `d1_arr/d2_arr/a_arr/d_arr/r_arr/est_mem/hist_mem`（8 字，V0 在 `rtl/phase3/p3_backend.v:129-133,375-384,416`，V1–V3 为同一组合逻辑复制到 `rtl/phase35/p3_backend_sched.v:129-133,377-386,418`）。这些是组合 `always @*` 读取小数组的敏感性扩展提示，不是宽度、未驱动或多驱动问题；读值在对应有效拍才被使用，整机 106 行仿真与断言通过。保留未改，避免触碰已验证的算术/控制语义。
2. **Yosys 循环索引临时锁存**：`p3_vpu.n`（`rtl/phase3/p3_vpu.v:245` 周边）与 `p3_backend.jw`（V0 `rtl/phase3/p3_backend.v:424`；V1+ `rtl/phase35/p3_backend_sched.v:426`）为 Verilog 循环整数在 `always @*` 中未赋初值导致的 pre-opt latch 推断。它们不是状态寄存器，`opt` 后被完全移除；post-opt 断言无 `$dlatch/$adlatch`，且综合/布线后网表无锁存器（见 physical 报告 `Register as Latch=0`）。
3. **V0/V1 在 BASE2（E1）下的旧 `exp_lane_base2` 临时变量**：`rtl/phase2/exp_lane_base2.v` 组合块中的 `den/qq/rem/half` 在 Yosys pre-opt 被推断为临时锁存器（仅 E1 出现）。V2/V3 使用新的四级时钟流水 `rtl/phase35/opt_exp_lane.v`，不再产生这四个临时锁存；V0/V1 中它们同样在 post-opt 移除，仿真/综合结果正确。记录为“旧模式遗留、已被 opt 移除”，不是新增逻辑锁存。
4. **Yosys memory→register 提示**：V0/V1 的 21 项包含 backend 小数组、旧的 `p_cache p_mem`、旧 loader `q_cache/a_cache/b_cache`、旧 `softmax_frontend m_store`、`score_buf` 等。Yosys 0.33 在 `proc` 阶段把带异步复位或异步读门控的数组转为寄存器列表提示，属预映射观察，不等于最终 LUT 成本；以 Vivado/Yosys 映射报告为准（见 `reports/physical.csv` 与 `runs/physical/yosys_crosscheck/`）。
5. **位宽遗留审查 `raw_d`**：`rtl/phase3/p3_vpu.v:137,162` 的 21 位累加寄存器接收 22 位 RHS；合法域内 `A<=32767` 时 `RNE(D1*A/2^14)<2^20`，最高位恒 0，`A=32768` 与 `A=0` 走独立旁路，因此无静默截断。工具未发宽度警告；已被 VPU 单测及整机矩阵覆盖。详见 `runs/lint/width_review.log`。

## 3. 本阶段新增告警与说明

1. **V2/V3 新 `opt_sm` 小数组 memory→register 提示（新增 6 项）**：`halves/pairs/m0/mf/mr/meta`（`rtl/phase35/opt_sm.v:60-66,86,143`）是 SM 行/块状态的轻量存储，Yosys 提示转为寄存器列表；V2/V3 同时移除了旧 `softmax_frontend` 的 `m_store` 提示（-1 项），因此 V2 为 21-1+6=26 项。V3 中 `score_buf` 提示指向新 `flash_attention_core_pipe.v:825`，属相同数组行为。寄存器实现与流水行为一致，整机仿真、压力测试与 trace 检查通过。
2. **V3 loader 取消三组 cache 的 memory→register 提示（-3 项，23 项）**：`rtl/phase35/phase2_loader_ram.v` 将 `q_cache/a_cache/b_cache` 数据写入从异步复位块分离并保留异步读，Yosys pre-map 不再把它们列为转寄存器。独立 loader 映射实测：V2 旧 loader 为 12288 FDRE + 150 FDCE（无 RAM32M）；V3 为 150 FDCE + 66 RAM32M，与交接包原型观察一致（本机 Yosys 0.33 实测，非照抄）。Vivado 推断见 `reports/physical.csv` 与 `reports/review.md`。
3. **V2/V3 新 Exp 流水位宽**：`opt_exp_lane` 对 LUT 的 8 位索引、BASE2 的 `t[7:0]`/`t[12:8]` 均给出合法域证明与全扫测试（`runs/lint/width_review.log`，见 `reports/extra_tests.csv` 的 `exp_lane_*` 与 `opt_exp_lane_*` 行）；无宽度截断告警。
4. **Vivado 2018.1 综合/实现告警**：按配置记录在 `runs/physical/<config>/vivado.log` 和 `reports/physical.csv` 的 `notes`；常见类别为未连接调试端口/顶层常量端口优化提示（`Synth 8-3332` 等）与 OOC 下无板级 IOB 的预期状态，不在本阶段屏蔽。若出现阻塞 DRC，按原始规则分类记录，未降低 DRC 等级。

## 4. 结论

- 所有锁存器推断均为 pre-opt 临时量并被移除；最终网表无锁存器。
- 所有宽度问题均已审计并有合法域论证/全扫或矩阵证据；没有新增未处置的位宽或未驱动信号。
- 第三阶段遗留告警保持原样并记录；本阶段新增差异集中在 `opt_sm` 小数组与 V3 loader 的 RAM 推断，符合设计预期。
