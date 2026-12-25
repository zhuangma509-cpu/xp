# Phase 5 真实失败、修正与反例记录

本文件只记录实际保留的失败/修正/反例，不删除测试、不改为成功、不掩盖不合格项。

## 1. 原 4C 归档问题与修正

- 原冻结 `FlashAttention_Phase4C_Review.zip`（SHA-256 `08432b4ee4b7b602f1978c683cf0eaff18b0bc95ca0ab037e1b522c5027b2e41`，318 entries）缺少任务书要求的 `runs/reverify/reverify_result.json`；其自带 `scripts/phase4c/reverify_checks.py` 存在，但原包未包含该产物。原归档保持未改动；本包在 `4c_closeout/` 以原归档新鲜短路径解压后先验原 manifest 317/317，再执行原 reverify 脚本，真实 rc=0、stdout=`REVERIFY PASS`、result JSON sha `01c48d0aa5f2e259fcea6b4ec1591f2aad3c4956751792249639eedf3320d2f6`，并保留 stdout/stderr/rc 和 4C 独立清单。
- 原 4C `fresh_wide_04` case172 row7 的旧诊断归因为“换赢家”是错误的。修正副本与独立诊断证明其参考/量化 top1 都是 Key8，只是权重被量化严重失真；真正赢家翻转在 `fresh_wide_02` case170 row9（参考 Key15 → 中心化/首两遍 Key7）。原包未修改，`4c_closeout/corrected_docs/` 为修正副本，`results/4c_row_diagnostics.csv` 保存逐行 scores/probs/V 参考/量化输出/差值。
- 4C 结果不支持“中间化/开关全面改善”的说法：stress 均值 mid=2.893133 虽有下降但最大绝对误差由 direct 249.836 增到 mid 252.344；Switch stress mid=2.179581 比 direct=2.165353 略差。两条均保留在 `evidence/phase4c/summary4c.json` 与 `results/exp_comparison.csv`。

## 2. 历史时序失败保留

- 4C 物理点中 `k_mid_pre` 最终 WNS=+0.399ns、hold0、WPWS4.5、路由 2133/2133、DRC blocking 0、check_timing nonzero 0、LUT2264 FF1332 BRAM36=1 DSP0，为 PASS；早期 round0 失败证据 hash `f5ac78ce0b49c38e2a385116c1e5693e6443155049f72494baa0b067fcadc8e4` 保留在历史清单，不以失败冒充通过。`k_direct4` PASS WNS=+4.317ns、LUT207 FF114、BRAM0 DSP0。
- Phase3.6/3.6.1 物理历史中 V3 LUT 在 10ns WNS=-0.584ns、TNS=-12.595、setup fail 66/67513 FAIL；V4-RH LUT 旧路由 WNS=-0.055ns FAIL；最终 A（LUT）WNS=+0.063ns、F（BASE2）WNS=+0.008ns、hold fail0、DRC blocking0、route check nonzero0 为 10ns OOC PASS。11ns 下 V4-RH 和 V3 均可通过，因此不能声称 V4-RH 在 11ns 有 tier 优势。证据：`evidence/phase361/metrics361.csv`、`evidence/phase36/physical36.csv`、`evidence/phase35/phase35_anchors.txt`。

## 3. 模型/理论项失败或边界

- s=16 同固定块 8x8 协议映射条件资源 256(array)+16(VPU)=272 DSP > xc7a35tcpg236-1 可用 90 DSP，物理不可实现；`results/array_scaling.csv` 标记 `THEORETICAL_INFEASIBLE_SAME_MAPPING`，`results/schedule_model.csv` 的 6 个 s16 行留空时间并写约束，`results/schedule_events.csv` 只给 12 条无时间依赖骨架。未伪造 s16 cycles/time/LUT。
- stress 离散事件模型欠预测实测：model_validation 的 stress 边界偏差 75/136/113/174 cycles（按 P/C），因 stress 注入 array_pause/row_hold/sm_hold/wh_block 等事件且模型未拟合；已标 `ABSTRACT_BOUNDARY`/`PARTIAL`，不修改定义也不把拟合常数塞进模型。
- strict serial 18 行是明确理论对照，不是实测；s=4 没做 RTL/物理验证，s=8 strict 1322 cycles 与真实 P=C=00 trace 1250 cycles 不同，不能混写。
- 4C 局部预处理 260 cycles 是两遍准确率改进的局部成本，payload 同为 4096 bit/帧、缓存 8192 bit；本包没有把它加到 1059 cycles，也不给整芯片 slowdown 比值。
