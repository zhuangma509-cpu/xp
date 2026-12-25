# 失败、修订与重跑记录（failures）

本文件只记录真实发生过的失败、缺陷修订和保留方式；未删除失败日志或把失败改为通过。最终正式验证与物理结果均通过，未发现需要保留为“最终失败”的架构项。

## 1. Phase 4A 旧包报告缺陷（未覆盖旧包，已重建）

- 旧 `FlashAttention_Phase4A_Review.zip` 的 `reports/rtl4a.csv` 中 27 条 `quantizer_unit` 行存在生成缺陷：读取不存在的 `format` 键，`sim` 为空，`words`/`expected_digest` 填成配置名，`expected_summary` 为空，`actual_summary` 只有 Icarus，缺独立向量数列。
- 处理：不改写旧包或旧日志，在 4B 中从旧原始日志/结果逐项重建为 `reports/rtl4a.csv`；无意义字段填 `NA`；具体核对见 `reports/errata4a.md`。旧包 ZIP SHA-256 `2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431` 保持不变。

## 2. 原型 `tile.v` 错误掩码缺陷（正式复用前修复）

- 原型 `handoff/prototype/tile.v`（SHA-256 `39ad69df...`）仅在 `v[0]` 拍输出 `row0` 的 `row_err`；由于 `dot8` 的 `invalid` 是单拍脉冲，后续行输出时错误掩码已经丢失，无法把错误只反映到受影响行/列。
- 修复：正式 `rtl/tile.v`（SHA-256 `cbd853e0...`）增加整块错误矩阵锁存 `err_lat`，后续行从 `err_lat` 取各自掩码；复位清除。其余阵列结构与参数未改，来源/差异记录在 `rtl/CHANGES.md`。
- 修复后由 Icarus/XSim 控制测试（单行 Q NaN、单列 K NaN、复位、连续块、错误后正常块）及 100 个组合测试复核通过；负向变异测试前后正式 RTL 哈希不变。

## 3. XSim 失败尝试（原始目录保留）

以下尝试未通过，目录原样保留，未计入 PASS 覆盖；成功流程使用修正后的 TB/选项重跑并另存。

1. `runs/xsim/enc8/failed_attempt_original_tb/xsim.log`
   - 现象：原 TB 方式在 XSim 2018.1 下时间 0 即报 `FAIL enc8 bad N=65536`（plusarg/接口未正确取得 N），xsim 正常退出但测试失败。
   - 处理：适配为 XSim 可用的 TB/调用方式重跑；`runs/xsim/enc8/exhaustive` 与 `sequences` 均 PASS（65536 全码、307200 序列，与原 digest 一致）。失败日志保留。
2. `runs/xsim/flows/failed_attempt_no_debug/`
   - 现象：流程 `enc8→tile4` 在同一轮中调用了需要波形的 Tcl，日志报 `[Simulator 45-10] The current simulation was compiled without trace information`，运行前即退出，`pass_in_log=false`、`valid_rows=0`。
   - 处理：XSim 编译/展开启用调试波形所需选项，重跑得到 `runs/xsim/flows/enc8_to_tile4_sample0_direct` PASS 并保留 `sim_tb.wdb`；失败目录保留。
3. `runs/xsim/flows/failed_attempt_channel_order/`
   - 现象：XSim 流程回填数据时通道/字节打包顺序错误，前 4×4 行出现 16 处 MISMATCH（例如 block0 row0 col0 期望 `00000477680` 实际不同），日志 `FAIL enc_to_tile4 ... errors=16`；编码阶段本身 `ENC_PHASE count=1024 errors=0`。
   - 处理：修正流程 TB 的通道顺序后重跑，成功流程 `enc8_to_tile4_sample0_direct` 64 行/256 score 全匹配且独立模型一致；失败目录保留。
4. `XSim dot1 穷举原始输出换行差异`
   - 现象：XSim 与 Icarus 的 `out_hex.txt`/`err_bits.txt` 原始文件 SHA-256 不同（CRLF vs LF），`run.json` 如实保留 `output_files_identical:false`。
   - 处理：不改原始文件；按空白归一化后的 token 序列逐一相等，记录归一化 SHA 并在 `run.json`/`reports/rtl.csv` 标明。不是数值失配。

## 4. 隔离负向变异（预期失败，正式版本未变）

`runs/negative_mutations/summary.json` 记录：

- `quant_tie`：破坏 E4M3FN 量化 tie-to-even 规则（去掉 `|norm[12]`）。首个失配 raw_index=19（0x0013）、output_edge=20，期望 `0x1a` 实际 `0x19`，共 48 处；TB 报 MISMATCH/FAIL，checker rc=1，首错位置符合预期。
- `array_channel_order`：反转 tile 副本 K 通道顺序。首个失配 block0 row0 col0、output_edge=35，期望 raw=4683392 实际=4942848，共 16 处；TB/checker 报错位置符合预期，checker rc=1。
- 两次变异均在 `runs/negative_mutations/` 隔离副本中进行，正式 `rtl/fp8.v`、`rtl/tile.v`、`tb/tb_enc8.v`、`tb/tb_tile_stream.v` 前后哈希相同（`formal_unchanged=true`），未参与综合。

## 5. 常规工程问题（已解决，未放宽验证）

- Vivado 流程早期汇总脚本在收集报告字段时曾出现 `NameError`；补齐字段解析后重跑 `--report-only` / 受影响目标，最终所有目标结果由实际日志和报告重新解析得到；没有跳过任何目标或手工填数。
- 脚本路径可移植性修订：驱动与 Vivado/XSim 运行器改用相对包根目录及 `FA4B_WORK_ROOT`/`FA4B_VIVADO_BIN` 环境变量覆盖，避免绑定某个工作目录；修订后通过 clean-extract 复验（`runs/clean_reverify/`）。冻结的 `model/`、`scripts/matrix4b.py`、`scripts/phase4b_config.json` 与交接输入未改动。
- 图表生成首版遇到 matplotlib 3.11 的 `boxplot` 参数差异（`labels`→`tick_labels`）和 fig4 注释与标题重叠；已修正并重启生成，最终四组图已人工检查。
- 报告 JSON 中原始工作区绝对前缀只做路径脱敏（改为相对路径或 `<FA4B_WORK_ROOT>` 占位），未改动任何数值、通过状态或原始日志；原始日志仍保留真实命令文本。

## 6. 没有发生的失败

- `tile8` 仅综合资源可装下后，按任务书只做的一次默认完整实现（451.1 s）**通过**：WNS 1.683 ns、WHS 0.022 ns、全布通、阻塞 DRC 0、未约束路径 0。因此本包没有 `tile8` 物理时序/布线失败项，也没有因此触发降级或重试；没有修改约束或追频。
- 最终结果数组与官方 checker 全部通过；无未解决的数值失配或协议失败。范围与未做事项见 `reports/limitations.md`。
