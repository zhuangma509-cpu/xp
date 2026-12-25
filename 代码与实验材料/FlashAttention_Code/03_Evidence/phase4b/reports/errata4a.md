# Phase 4A 勘误（Phase 4B 第 2.1 节）

本文件不覆盖旧 `FlashAttention_Phase4A_Review.zip`（旧树只读）。旧回传包存在，ZIP SHA-256 为
`2b974e0541bc9bfc4682e49e8c878fd4663b2ed528ffd6db36476961f4a9c431`。以下旧树相对路径（如 `reports/summary4a.csv`、`runs/phase4a/...`）均指包外保留的 4A 工作树，不在本 4B 包内；下列核对均从该旧工作树保留下来的原始报告、原始日志和构建产物重新取数，未改写旧脚本、旧输入或旧结果。

重建脚本：[scripts/phase4b/errata4a.py](../scripts/phase4b/errata4a.py)
结构化核对值：[reports/errata4a_checks.json](errata4a_checks.json)
修正后的 27 行量化器单元表：[reports/rtl4a.csv](rtl4a.csv)

## 1. 指标定义：`mae` 与 `delta_mae`

取数路径：`scripts/phase4a/analysis4a.py` 的 `summary_report()`（第 20～25、56～67 行），以及 `scripts/phase4a/software4a.py` 的 `metrics_from_output()`（第 56～67 行）。

- `mae`：对 **O64** 的高精度参考，`mean(|O_cfg/256 - O64|)`。O64 定义为 Float64 的 `S=QK^T`、逐行减最大值、自然指数归一化、乘 V；不对输出再量化。
- `delta_mae`：对同一 Exp 模式的无量化参考 **Oref**，`mean(|(O_cfg - O_REF_same_Exp)/256|)`；其中 `O_REF_same_Exp` 是同一数值 Exp 后端、输入不量化的 REF 输出。
- 旧 `reports/summary4a.csv` 的 `mae` 与 `delta_mae` 正是按上述两式生成；两者不能混用，`mae` 不是对 Oref，`delta_mae` 也不是对 O64。

## 2. `GUARD_U11` E1 全量值及误引检查

取数路径：`reports/summary4a.csv`，筛选 `config=GUARD_U11, scope=full, exp=1, mode=base2`。

- `n_cases=152`、`n_elements=77824`。
- `mae=1.684435689014273`（约 `1.684435689`）。
- `site_sat=1024`、`site_elems=77824`、`changed=1024`、`sat_u=1024`、`output_sat=0`；即饱和发生在站点 U，而非最终输出。
- 同一配置 `exp=0 (lut)` 的 `scope=full` 记录为 `mae=1.684850422901674`、`site_sat=1024`。两者 MAE 不同，引用 E1 时必须写 `exp=1 / base2` 的 `1.684435689014273`，不能把 E0 值当作 E1，也不能省略配置或模式。
- 该核对象是 U 站点窄化配置（`U11`，见旧 `qa4a/configs.csv` 的 `GUARD_U11,U,11,23,rne`），不是 Q/K/V 张量配置。

## 3. `Q6`、`K6`、`V6` 的受测张量格式

取数路径：旧 `qa4a/configs.csv`。

| config | site | int_bits | frac_bits | total bits | rounding |
|---|---|---:|---:|---:|---|
| Q6 | Q | 8 | 6 | 14 | RNE |
| K6 | K | 8 | 6 | 14 | RNE |
| V6 | V | 8 | 6 | 14 | RNE |

因此 `Q6/K6/V6` 均为受测张量的 **UQ8.6，共 14 bit**（8 位整数 + 6 位小数，包含源 UQ8.8 到目标格式的 RNE 舍入与饱和），不是 6 bit 总宽，也不是不同位宽。张量格式由 `site` 对应 `Q/K/V` 指定，其余张量保持原始 UQ8.8。

## 4. `wide` 组 E0：分数变化与输出变化分开

取数路径：

- 分数变化：`reports/score_stats.csv`，`exp=0, mode=lut, scope=wide, config=Q6/K6`。
- 输出变化：`reports/summary4a.csv`，`exp=0, mode=lut, scope=wide, config=Q6/K6/V6/QKV6`。

E0 的 `wide` 作用域有 20 个样本、320 行 QK 分数行：

| config | `s_changed_elems` | `s_elems` | `max_set_changed_rows` | `orig_max_displaced_count` | `unique_to_tie_count` | `pair_order_flips` | 最终输出 `changed` | 输出 `Delta MAE` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Q6 | 5120 | 5120 | 0 | 0 | 0 | 1 | 0 / 10240 | 0 |
| K6 | 5120 | 5120 | 0 | 0 | 0 | 0 | 0 / 10240 | 0 |
| V6 | 0（分数不经过 V） | 5120 | 0 | 0 | 0 | 0 | 7589 | 3.862762451171875e-03 |
| QKV6 | 5120（来自 Q6/K6） | 5120 | 0 | 0 | 0 | 0 | 7589 | 3.862762451171875e-03 |

结论：wide 组 E0 中 **Q6 和 K6 各有 5120 个分数元素发生变化**（两项均为 20×16×16=5120 个分数，`s_changed_rate=1.0`），但 Q6/K6 的 **320 行最大值索引集合均未改变**（`max_set_changed_rows=0`；`orig_max_displaced_count=0`、`unique_to_tie_count=0`；虽然 Q6 有 1 次成对顺序翻转，没有影响该 320 行的最大值集合）。对这些行而言，分数变化不能写成输出变化：Q6/K6 的最终输出 `changed=0`。V6/QKV6 的输出变化 `7589` 来自 V 量化后的加权和变化，不是 QK 分数与最大值集合变化。Q6/K6 的 `pair_order_flips` 仅统计非最大元素相对顺序翻转，需与最大值集合变化分开报告，不能混为一项。

## 5. E5M2 数值范围与 S/U 上界

取数路径：`reports/range_stats.csv`，`exp=0, mode=lut, scope=full, tensor=S/U`（旧 152 组）。

- 原始 `U` 上界：`max_real=4095.9375`（约 4096；对应 UQ12.23 站点）。
- 原始 `S` 上界：`max_real=2097088.00048828`（约 2.097×10^6，需要约 21 位整数位）。
- E5M2（1 位符号、5 位指数、2 位尾数，偏置 15）的最大有限值为 `57344`，最小正次正规数为 `2^-16`。
- 因而 **E5M2 的数值范围可以覆盖 U 的上界约 4096**（`57344 > 4095.9375`），但 **不能覆盖原始 S 的上界约 2097088**（`57344 < 2097088.00048828`）。旧 `reports/review.md` 第 122 行把“E5M2 也不能直接覆盖 S/U 的整数范围”合并表述过于宽泛，应改为以上分站点结论：U 在指数范围上可由 E5M2 覆盖（仍需评估尾数精度），原始 S 无法由 E5M2 的指数范围覆盖。
- E4M3FN 最大有限值为 448，同样不能覆盖 U 或原始 S 的指数范围。

## 6. “最近偶数舍入”统一写为 RNE

旧报告 `reports/review.md:131` 使用了“理想四舍五入”这一容易与 round-half-up（四舍五入）混淆的词。旧实现实际为 tie-to-even：

- 旧 `model/phase4a/model4a.py` 的 `rne_int()` / `rne_np()` / `quantize_np()` / `quantize_int()`：当 `2*r > d`，或 `2*r == d` 且当前商 `q` 为奇数（最低位为 1）时才进位；即平局时选择最低位为 0 的偶数网格点。
- 旧 `scripts/phase4a/exp4a.py` 的 `rne_float_code()` 同样实现 `frac == 0.5` 且 `floor` 为奇数才加 1。

本阶段及勘误统一写为 **RNE（round-to-nearest-even，最近偶数舍入）**，不再称“四舍五入”。旧 `qa4a/configs.csv` 中 `rounding=rne`、旧日志/结果中的 `RNE=1` 均与上述实现一致；`floor` 配置另行明确为截断/floor，不混称 RNE。

## 7. 重建 `rtl4a.csv` 量化器单元记录

旧 `reports/rtl4a.csv` 的 27 条 `quantizer_unit` 行存在生成缺陷（旧脚本 `rows_from_units()` 读取了不存在的 `format` 键并把配置名填入 `words`/`expected_digest` 等字段）：`sim` 为空、`words` 填成配置名、`expected_summary` 的 `src=.->dst=.` 为空、`expected_digest` 填成配置名、`actual_summary` 只有 Icarus、没有独立向量数列。

本轮从原始日志和结果逐项重建为 `reports/rtl4a.csv`，共 27 行，逐行核对：

- 原始文件（4A 旧树路径）：`runs/phase4a/quantizer/<config>/meta.json`、`result.json`、`iverilog_compile.log`、`iverilog_sim.log`、`build/nvec.txt`、`build/*.mem`（按 meta 的 SHA-256 校验），以及 4 个配置的 `xsim/xsim.log`。
- 编译日志 `# rc=0`、参数 `SRC_I/SRC_F/DST_I/DST_F/RNE/TAG_ID` 与 `meta.json` 配置一致；仿真日志 `# rc=0` 且 `PASS: quantizer id=... vectors=... assertions=... errors=0` 与 `result.json`、`nvec.txt` 完全一致。
- 27 个配置包括 9 个完整 65536 穷举输入格式（每行 `vectors=65536`、`assertions=458760`）、4 个 32769 点 P/A 格式（`assertions=229391`）、其余随机+特殊向量格式（`assertions=7*nvec+8`），全部 Icarus PASS、`errors=0`。
- 4 个有 XSim 原始日志的配置（`input_qkv8_4_rne`、`input_range2_uq2_6_rne`、`pa_uq1_7_rne`、`guard_d4_16_rne`）也在修正表中单列 `xsim_*` 字段；其余 23 个配置的 XSim 字段填 `NA`。
- 单元测试没有 16 位输出字流，`words` 字段无计数意义，填 `NA`；向量数见 `vectors`，断言数见 `assertions`，错误数见 `errors`，日志路径见 `log_path` / `compile_log_path` / `xsim_log_path`。
- 未以旧表推断数值，也未补造缺失日志；27 个旧日志均存在并通过原始文本核对。
