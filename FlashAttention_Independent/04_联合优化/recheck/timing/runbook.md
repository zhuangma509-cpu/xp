> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../../README.md)开始。

# 重跑说明


## 立即复核

```bash
source setup.sh
python3 -B verify.py audit_again
python3 -B check_pulse.py
python3 -B archive.py
```

第一项从现有记录核对引脚、写回、分组、缩件、控制锥、真实开关与首错，机器判据在 `audit_again/checks.json`。第二项查脉冲对照和删脉冲后的错字，输出见 `check_pulse.log`。第三项核源文件指纹，新试验目录也会被第三项扫描。仅当整理新归档时才运行 `archive.py --freeze` 写清单，现有清单拒绝覆盖。

## 独立缩件

```bash
python3 -B minimal/check.py run3 --controls
python3 -B minimal/five.py run5
python3 -B native_grid.py run_native
python3 -B early.py run_startup_cells
```

`run3` 与 `run5` 可只拷贝 `minimal/` 到干净目录，命令保持不变，输出放在该目录中。普通 Verilog 的第一例结果见各 `xsim.log` 的 CHANGE、FIRST 或 RESULT 行。三边沿例用完整正整数网格，五边沿例用四轴单独扫描和固定种子的 20000 次抽样，去除重复后为 21997 个不同组合。额外两个 CI 和 S 设置重用同一组输入。原 CELL 脚本 `native_grid.py` 从归档的 `actual` 重建三颗接法，取 `five_check` 和 `minimal_run` 为对照。全部差异计数写入 `results.json`。输出只比较这三处有效的低两位。

## 复核事件及控制条件

```bash
python3 -B incident.py run_incident
python3 -B replay.py run_direct
python3 -B matrix.py run_matrix
python3 -B chronology.py run_wave packed
python3 -B sweep.py run_suffix
python3 -B calibrate.py run_arcs
python3 -B startup.py run_pulse
python3 -B cone304.py run_addr304
python3 -B cone307.py run_addr307
python3 -B root304.py run_roots304
python3 -B cross_start.py run_controls 307 304
python3 -B address_word.py run_residual
```

这些任务分别读取归档中的 `g6probe`、`actual`、`address304`、`address307` 等真实输入。其输入清单记录实际绑定。整核输入差异、两次探针哈希、末端信号与流水关系见 `incident`、`internal/slow-paired/inside.txt`、`verified/checks.json`。事件在同一 ps 内可分多条记录。用每个引脚的变化序列和同 ps 最后值对照，未把 `always` 调度先后当成额外物理延时。首帧控制边界比对包括 B 和 E，使能 00 时忽略地址。锥对整核的前缀核对另比较空闲地址，未忽略。完整四帧加中止的地址、数据、时序关系由整核门仿检查。

## 整核

以下命令独立运行，预期有非零退出码。真实复跑见 `g6probe.log`、`internal.log`、`g6fast.log`、`rapid.log`、`gate304.log`、`gate307.log` 和同名目录。整核驱动沿用 `../../physical/gate_guard.py`，不进入旧队列。失败返回 1，只过样本但 SDF 有语法问题返回 2。

```bash
bash run_gate.sh re_probe --src ../../results/guard6/design --models ../../results/guard6/probe --runs slow-paired --probe
bash internal.sh re_internal
bash run_gate.sh re_two --src ../../results/guard6/design --models ../../results/guard6/probe --runs fast
bash run_gate.sh re_rapid --src ../../results/rapid/design --models export_rapid/models --runs func
bash gate304.sh re304 func slow-extra fast-extra
bash run307.sh re307 func slow-extra fast-extra
```

- `export_rapid.py`、`export_fast304.py`、`export307.py` 通过只读打开对应最终 DCP 并按原参数导出。指纹见各 `export*/models/input.sha256`。304 取 `../impl/fast14/fast/ooc/result.dcp`，307 取 `../impl/guard12/guard/fresh12/ooc/result.dcp`。307 在 `export307/period12.tcl` 中只改启动时周期断言，检查 12 ns。原始时序导出用 `write_verilog -mode timesim -sdf_anno false`，xelab 命令行单次加载对应 SDF。
- 两核按 split 读次序重排 192 个输入拍，用原黄金字逐地址重组，确保全部 1536 字且无重复，写拍按各自排程核验。304 首次提交 178，307 为 181，首写均为 194。时钟从 168000 ps 后开始，外部 IO 延时 2000 ps。307 使用真实周期 12000 ps，B/E 首样 436000/438000，启动 488000，采到启动为 498000。按 12 ns 重设控制锥时刻与采样器，不缩放 SDF。
- `gate304.py` 扩展静态读入器对 Vivado 转义信号名 `\(null)` 的解析，未动网表和仿真器。304 原有其他匹配全部保持。两核慢快 SDF 的叶元件及内部连线均独立查对。304 为 19766 和 73890，307 为 20268 和 74620，结果见各 `annotations.json`。
- `rapid` 功能网表完成后，待跑的时序任务按优先级在 xelab 前移除，见 `pause.log`。不能将其作为已跑时序角。两个源哈希属于早期失败重试，`mini_result` 首次误用本机不识别的优化参数，后改成 `--O0`，`five_run` 首次变量重名。旧源码分别保留在目录中，`archive.py` 根据原始哈希复核。另有生成括号、事件窗口、读入器、导出前断言和验证阶段区分十六进制文本与解码字节的失败日志。主结论仅读取上述有完整判据的目录。
