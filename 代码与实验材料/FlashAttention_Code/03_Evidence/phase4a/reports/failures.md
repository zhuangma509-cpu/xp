# 失败、偏差与修正记录

本文件如实保留开发过程中遇到的问题、修正与复验状态，不掩盖失败，也没有因通过而篡改验收器、输入、摘要或研究结论。所有受测模型/RTL/TB/冻结输入/原始仿真综合日志保持原始运行结果；涉及脚本/文档/汇总的修正如下。

## 1. 设计内负向试验（预期失败，已检出）

- **量化器变异测试**：在 `input_qkv8_4_rne` 的向量索引 9 注入错误期望值后，Icarus TB 按设计失败（`pass=false`、diff 计数非零，`runs/phase4a/quantizer/_negative_mutation/`），证明 TB 能发现错误而非恒 PASS；随后正常配置重新通过 27/27。记录于 `quantizer_summary.json` 的 `negative_mutation.detected=true`，不属于产品失败。
- **软件负向例**：`UQ8.4 x=65535` 与 `GUARD_D4 all_equal_scores` 的假想 wrap 路径分别被设计为产生错误 `backfill=0` / `D=0`；正确模型路径返回 `sat` 与正确 narrow，wrap 子进程显式报错 rc=2 并拒绝把 D=0 替换为 1。两者单独保存在 `runs/phase4a/negatives/`，不纳入 13984 行。这是对检查语义的验证，不是矩阵失败。

## 2. 工具/脚本问题与修正

1. **基线工具探测 `xsim_version` 失败**：最早 `baseline4a.py` 在 `C:\` 调用探测时得到 `rc=1`（环境/cwd 问题）；修正探测 cwd 与版本摘要后重跑 `fa4a.py baseline`，`reports/baseline_checks.json` 现在 `xsim_version rc=0, text="Vivado Simulator 2018.1"`、`overall_ok=true`；基线 frozen 哈希、Phase3.6 zip 哈希、V4-RH Icarus sample 1059 拍全部 PASS。原始失败痕迹仅作为调试历史，最终基线报告为真实重跑结果。
2. **Exp 检查文件路径不一致**：历史小结曾把 Exp 检查写到 `reports/exp_checks.json`，实际脚本输出在 `runs/phase4a/exp/exp_checks.json`；没有伪造或复制假报告，文档/README 统一引用真实路径，并重跑 `fa4a.py exp` 确认 `overall_ok=true`、173 行 `exp4a.csv` 与 RTL Exp lane PASS。
3. **`synth4a.py` 除法/取模文本检测误报**：早期 token 扫描把 Verilog 时间尺度指令/注释中的斜杠误记为 RTL `/` 或 `%`；修正词法/统计后各配置 `div_mod_cells=0, rtl_div_tokens=0, rtl_mod_tokens=0`，并通过 `--report-only` 从真实 Vivado 报告重建汇总，未重跑或改动综合结果。
4. **综合汇总耗时字段被报告模式覆盖**：`--report-only` 曾把 `runs/phase4a/synth/synth_summary.json` 的 `elapsed_s` 误写为本次汇总耗时 0.3 s；已恢复为完整 Vivado 批次墙钟 `375.7 s`（依据 `runs/phase4a/synth_run_stdout.log`），并在 summary 中加入 `elapsed_note` 说明差异；同时修正脚本使 `--report-only` 保留上一次完整运行的 elapsed。资源/时序/日志等数据未改。
5. **联合仿真后台中断（90/102）**：一次联合批处理因后台会话中断只完成 90/102 行；中断前不完整结果未用于最终结论。随后用 `--only` 逐项补跑缺失行并重算/校验全部 102 行（全部 PASS），补跑日志保存在各自行目录与 `runs/phase4a/joint_resume_stdout.log`。同时修正 `rtl4a.py`：`--only` 后按完整 102 行顺序重写 `joint_rows.json`，避免部分补跑把文件截短；最终 `reports/rtl4a.csv` 133 行、联合 102 行 PASS，`integration.csv` 唯一键全覆盖。原始中断记录 `joint_run_stdout.log` 保留，补跑记录 `joint_resume_stdout.log` 保留。
6. **图件迭代**：`fig2` 修正整数位坐标含义，`fig3` 调整对比度/可读性，`fig4` 修正最差误差标签显示，`fig5` 调整布局与算力/整机分离标注；均为呈现修正，数据来自同一报告，未删数据、未换种子；最终 SVG/PNG 均人工目视检查，绘图输入 CSV 保留在 `figures/data/`。
7. **路径/个人信息清理**：`baseline4a.py` 早期在报告中写入传入的绝对路径，`exp4a.py` 早期硬编码本机 Phase 3.6.1 路径；已改为只记录有意义的基名 `phase36`/zip 文件名，并将 Phase 3.6.1 原始参考报告打包到 `runs/phase4a/phase361_reference/`（标注 `source_phase=phase3.6.1`）；重跑 baseline 与 exp 后，脚本、报告、CSV、图数据不含本机个人绝对路径。原始工具日志（Vivado/XSim/Icarus）按证据原样保留，可能自然包含工作区/工具路径；没有放入任务书、PDF、个人材料、旧 zip、DCP、venv 或工具安装。
8. **统一入口初版缺陷**：`fa4a.py` 初版 `rtl quantizer --only` 的 `ok` 表达式对 `--skip-xsim` 情形的 `xsim_pass=None` 判定不严，已改为必须 Icarus PASS 且（跳过 XSim 或 XSim PASS）；`full` 后官方验收日志头部含绝对 argv/cwd，已增加统一干净日志 `_save_check_log` 重写 `runs/phase4a/check4a.log`（reverify 同样保存）；`reverify`/`pack`/`review` 均在正式候选包流程中真实验证。测试阶段 `runs/phase4a/cli_logs/` 的开发调用日志不进交付包（最终只保留正式复验日志 `runs/phase4a/recheck/`）。
9. **结构化/幂等修正**：`rtl4a.py` 联合行只接受 102 条完整集合才写 `joint_summary.json`；`software4a.py full` 只重算确定性输出，验收器若失败会返回非零；`fa4a.py` 不默认调用 `dev` 或 `qa4a/freeze.py`，避免覆盖冻结材料。

10. **候选包复验发现 `dot4a.py --only` 与 reverify 判定缺陷（已修正并整包重验）**：第一版候选包解压到 `C:/fa4a_recheck4a` 后，全量软件 18.1s、验收器、量化器 44.8s、MIX660 sample XSim 联合 50.0s、K6 edge_k_lsb Icarus 联合 11.1s 均通过，但 `dot4a.py --only QKV0` 虽然实跑 Icarus full/control 与 XSim `full=PASS ... ctrl=PASS xsim=PASS`，仍把局部结果当作非完整 4 版本批次并返回 rc=1，并用局部内容覆盖了候选包内的 `dot_summary.json`；同时 `fa4a.py` reverify 的通过判定错误地查找 `PASS:` 字串（实际输出为 `icarus=PASS`、`full=PASS`），导致 quantizer/dot 的 `ok` 误判为 false。修正：`dot4a.py --only` 改为仿照 `quant4a.py` 写 `debug_<name>.json`、按当前所选版本通过与否返回 0/1 且不覆盖全量 `dot_summary.json`；`fa4a.py` reverify 改为检查实际 `icarus=PASS/xsim=PASS` 与 `full=PASS/ctrl=PASS/xsim=PASS`。该失败只影响复验驱动返回码/日志判定，不涉及受测模型、RTL、TB、冻结数据或原全量结果（开发树全量 `dot_summary.json` 未被覆盖，`outputs.npy`/`matrix4a.csv` 哈希复验前后一致）。修正后重建候选包（4128 条目、4127 清单）并从零解压到新短路径重跑六步：`reverify` rc=0、`ok=true`，耗时 157.9s（全量软件 17.5s、验收器 3.3s、量化器 37.0s、点积 41.2s、XSim 联合 43.6s、Icarus 联合 10.3s）；真实日志已带回 `runs/phase4a/recheck/`。第一版失败候选日志仅作为调试历史，不进入最终包。

## 3. 真实结果状态

- 最终所有正式实验均通过：官方验收器 `OK 13984 rows, 304 exact references, output hashes, paired errors and MIX444 control`；独立标量 1196/1196、失败 0；Exp 专项 `overall_ok=true` 且 RTL lane 0 error；量化器 27/27 Icarus + 4/4 XSim + 负向变异检出；窄点积 4/4 版本 155,648 点积通过（Icarus + XSim 3 例/版本 + 定向控制）；联合 102/102 PASS；综合/布线 8/8 PASS；官方 11 个 qa4a 文件与 V4-RH 22 条哈希未变。
- **没有真实测试失败被隐藏或绕过**；没有因误差过大删除/筛除数据、没有更换随机种子、没有修改验收器/输入/摘要、没有用模型输出冒充 RTL 或综合结果、没有跳过并标 PASS。
- 候选包新短路径复验结果与任何新发现（若有）补充记录在 `runs/phase4a/recheck/reverify_summary.json` 及本文件末尾（正式复验后仅追加事实，不改受测源码/数据）。

## 4. 未决/限制（非本次失败）

- 量化器 4 配置仅综合，未布线；独立点积/量化器不接整机阵列；联合只覆盖输入量化器 + 原核心；无新整机物理/DCP/bitstream/上板/功耗/Fmax；Exp `d>8` 强制零控制仅软件；K 平移控制仅实验参考；Phase 3.6.1 A/F 为导入报告不重跑。详见 `docs/limitations.md`。
