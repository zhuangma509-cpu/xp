# 复现流程、环境、清单与复验日志

## 1. 冻结基线与版本身份

- 冻结项目根即本包根目录（原开发路径在日志中可能出现，但脚本/报告/清单只依赖相对路径）。
- `qa4a/` 11 个交接文件保持原字节不变：`cases.csv, check4a.py, configs.csv, freeze.py, integration.csv, matrix_header.csv, qkv.npy, reference.csv, reference.py, signatures.csv, v4rh.sha256`；如需核对冻结值可使用 `fa4a.py env` 或直接看 `reports/baseline_checks.json`。**不要运行 `qa4a/freeze.py`**（它是原交接生成器，全量重生成会覆盖冻结文件；统一入口默认不调用）。
- V4-RH 清单 `manifests/V4-RH.json`：build_id `p36-joint-590ef4d17082`，正式顶层 `rtl/phase3/flash_attention_top.v` SHA-256 `70440f42c7c025a7bfda4e3b70ea06622f53a206220825ba3d3e32e680228b11`；`v4rh.sha256` 中 22 条哈希经 `reports/baseline_checks.json` 核对全部一致，未改任何官方顶层/TB/SRAM/Golden/ROM/manifest。
- 前序冻结包 `FlashAttention_Phase36_Review.zip` SHA-256 核对为 `3cd23021637fc31dad03fe8ad4e2fa115ed7a6fd718dab9ef0d4a3b7bbc91dae`；Phase 3.6 V4-RH Icarus 交叉核验 `sample` e0/e1 各 PASS 1059 周期（`reports/baseline_checks.json`）。
- 模型版本 `phase4a-int-v1`，`model/phase4a/model4a.py` SHA-256 `3811e7da3100e70560c11ff65623ce6cfd4d76db6dff2d23850d9c91e43430b3`；随机数固定 `np.random.PCG64(np.random.SeedSequence([20261222, g, i]))`（seed=20261222），不通过改种子规避误差。
- 冻结 Dev 结论文件 `reports/dev_freeze.json` SHA-256 `af707889b785b16b7363b7fa8290b527b1722f13c5ed7c54f32834b48f524409`；holdout 48 例只在 dev 选择冻结后报告，没有按 holdout 重选。

## 2. 环境与依赖

- Python 3.13.16（标准库 + NumPy 2.5.4 + matplotlib 3.11.2；官方验收器 `qa4a/check4a.py` 仅依赖 NumPy）。
- WSL Linux 环境下：`iverilog` 12.0、`yosys` 0.33（`fa4a.py` 的 `env`/日志通过 `wsl -e bash -lc` 探测）。
- Windows 侧 Vivado 2018.1（Simulator 与设计工具）：默认 `D:/Xilinx/Vivado/2018.1/bin`（`common4a.VIVADO_BIN`/脚本调用），XSim 用于 4 个量化器格式、4 个点积版本各 3 例和 16 条联合普通行；Vivado 用于 8 配置 OOC 综合（4 点积含布线）。
- 不需要 GPU、虚拟环境、旧压缩包或 DCP；综合/联合工作目录使用短 ASCII 临时路径（`C:/fa4a_work`、`C:/fa4a_syn4a`）避免长路径/中文路径问题；包内不含临时编译产物。

## 3. 命令与日志

统一入口 `python scripts/phase4a/fa4a.py <subcommand>`，每次写 `<log-dir>/<时间戳>_<cmd>.json/.log`（默认 `runs/phase4a/cli_logs`），内容含 python/numpy/matplotlib/iverilog+yosys/xsim/vivado 版本、seed、build_id、模型 SHA、参数、子步骤脚本 SHA/rc/耗时/日志路径、开始/结束时间与总耗时；`--named` 额外写固定名 `<stem>.log/.json`。命令清单：

| 子命令 | 作用 | 主要输出 |
|---|---|---|
| `env` | 冻结哈希/工具/交付清单 | 日志 |
| `quick` | 哈希 + 官方验收器 + 报告行数 | `runs/phase4a/check4a.log` |
| `baseline [--phase36-root --phase36-zip]` | 基线环境/黄金双路/Phase3.6 交叉检查 | `reports/baseline_checks.json` |
| `dev`（显式） | 重新冻结 dev 选择（默认不运行） | `reports/dev_freeze.json` |
| `full` | 重建 13984 行矩阵 + 官方验收器 | `reports/outputs.npy,matrix4a.csv`、`runs/phase4a/full/full_meta.json` |
| `single` | 单元素详细追踪/复现 | stdout/JSON（`--out` 可选） |
| `scalar` | 1196 组独立标量对照 | `reports/scalar_check.json` |
| `summary --which ...` | 重建统计/最差例/倒数/负向/标量报告 | `reports/summary4a.csv,score_stats.csv,range_stats.csv,shift_control.csv,worst_cases.csv` 等 |
| `exp` | Exp 专项扫描、加权、模式比较、Phase3.6.1 导入表、Exp lane Icarus 复跑 | `reports/exp4a.csv`、`runs/phase4a/exp/` |
| `rtl quantizer/dot/joint/all` | RTL 单元与联合仿真（可 `--only`） | `reports/rtl4a.csv`、各 `runs/phase4a/` 结果 |
| `synth [--only --force --report-only]` | Vivado 2018.1 OOC 综合/点积布线 | `reports/synth4a.csv`、`runs/phase4a/synth/` |
| `figs` | 重建五组图与数据 CSV | `figures/fig*`、`figures/data/` |
| `check` | 官方验收 + 行数/覆盖/哈希本地审查 | stdout JSON、`runs/phase4a/check4a.log` |
| `reverify` | 新路径候选包复验序列 | `runs/phase4a/recheck/` |
| `pack --out <zip>` | 写 `manifest.sha256` 并生成 zip | 包根清单与 zip |
| `review [--zip]` | 校验清单哈希、相对路径、禁止项、zip 重复条目与归档哈希 | stdout JSON |

单独脚本也可直接运行：`software4a.py {dev,full}`、`analysis4a.py`、`analysis_extra.py`、`exp4a.py`、`quant4a.py`、`dot4a.py`、`rtl4a.py`、`synth4a.py`、`figures/plot4a.py`、`qa4a/check4a.py .`。

## 4. 数据流与报告生成

1. 冻结输入：`qa4a/qkv.npy`（152×3×16×32 原始码，`cases.csv` 记录 SHA/分组）、`configs.csv`（46 行）、`reference.csv`（304 条基准）、`signatures.csv`（92 个输出签名）、`integration.csv`（102 条联合覆盖）。
2. `software4a.py full` 先确认 dev 冻结未被篡改，再生成 `outputs.npy`、`matrix4a.csv`、`outputs_sha256`，最后调用 `qa4a/check4a.py .` 并把输出写入验收日志。官方验收器独立检查 13984 行、92 签名、304 基准、MIX444 等价、SHA 与误差。
3. `analysis4a.py` 从 `matrix4a.csv/outputs.npy` 生成 `summary4a.csv`、`score_stats.csv`、`range_stats.csv`、`shift_control.csv`；`analysis_extra.py` 生成最差例/标量/倒数/负向；`exp4a.py` 生成 `exp4a.csv` 与 Exp 日志；`synth4a.py` 解析 OOC 报告生成 `synth4a.csv`；`rtl4a.py` 合并量化器/点积/联合结果为 `rtl4a.csv`。绘图脚本只读这些报告，不人工改数。
4. 所有统计可由包内数据重算；`figures/plot4a.py` 生成各图 CSV 输入和 SVG/PNG。历史数据/报告无删改、无换种子；失败尝试与修正见 `reports/failures.md`。

## 5. 候选包复验与最终打包顺序

严格按任务书 §6.2：

1. 开发树清理临时产物（`__pycache__`, `.pyc`, `.vvp`, `.pb`, `.jou`, `.Xil`, `xsim.dir`, `_compile`）后写 `manifest.sha256` 并 `pack` 生成候选 zip。
2. 候选包解压到新的短 ASCII 路径（本次使用 `C:/fa4a_recheck4a`，为空目录开始），用 `sha256sum -c manifest.sha256` 或 `fa4a.py review` 确认清单全部通过，并确认包内无临时编译目录。
3. 在解压根目录执行：
   ```bash
   python scripts/phase4a/fa4a.py --log-dir runs/phase4a/recheck --named reverify
   ```
   该命令依次：`software4a.py full`（重建全量软件矩阵）+ `qa4a/check4a.py .`（保存干净验收日志）+ `quant4a.py --only input_qkv8_4_rne` + `dot4a.py --only QKV0` + `rtl4a.py --only joint_xsim_normal_MIX660_sample_e0` + `rtl4a.py --only joint_icarus_normal_K6_edge_k_lsb_e1`。每步记录 seed/build_id/工具版本/参数/rc/耗时/日志；总结果写入 `runs/phase4a/recheck/reverify_summary.json`。
4. 将 `runs/phase4a/recheck/` 的真实日志带回开发树，清理复验产生的临时编译/缓存产物（不改任何受测源码），重写 `manifest.sha256`、重打最终 `FlashAttention_Phase4A_Review.zip`。
5. 最终包校验：`fa4a.py review --zip <最终zip>` 检查全部文件哈希、清单无缺/无多、路径全为相对 POSIX、无禁止扩展/目录、zip 条目无重复、归档内每个文件哈希等于清单；另用 `unzip -l`/`zipfile` 检查条目并运行官方验收器记录输出。最终 zip 复制到工作区附件要求位置并计算 SHA-256。
6. **复验后若改动受测源码或数据，必须重跑受影响结果与复验**；本次最终打包前除修正测试驱动 `dot4a.py` 的 `--only` 返回语义与 `fa4a.py` 的 reverify 通过判定、新增真实复验日志/文档/清单外，未改受测模型、RTL、TB、冻结数据与实验输出；修正后已重建候选包并在新短路径完整重跑六步复验全部通过。

## 6. 复验实际摘要

见 `runs/phase4a/recheck/reverify_summary.json` 与 `runs/phase4a/recheck/*.log`（本包真实复验输出，最终候选包全部六步 rc=0、`ok=true`；各步耗时约 17.5s/3.3s/37.0s/41.2s/43.6s/10.3s）。复验内容边界：全量软件 + 1 个量化器格式 + 1 个点积版本 + 1 条 MIX660 LUT XSim 联合 + 1 条 K6 edge_k_lsb BASE2 Icarus 联合；不重跑全部 27 格式/4 点积/102 联合/8 综合（这些开发证据及原始日志均在包内）。

## 7. 文件清单约定

`manifest.sha256` 每行 `<64位SHA-256><两空格><相对路径>`，按路径排序，排除清单自身；`pack/review` 会自动排除 `__pycache__/.pyc/.vvp/.pb/.jou/.zip/.dcp/.bit/.pdf`、`.Xil`、`xsim.dir`、`runs/phase4a/joint/_compile/`、`runs/phase4a/cli_logs/` 等非交付产物，并拒绝把 zip 写进包根内部。原始运行日志中保留工具生成的绝对路径（仅日志文本，非脚本/报告数据依赖）。
