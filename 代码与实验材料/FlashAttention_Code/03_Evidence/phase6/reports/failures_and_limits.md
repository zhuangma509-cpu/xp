# Phase 6 真实调试记录、已知限制与不宣称边界

## 1. 本轮工程排错记录（如实保留，未修改任何正式 RTL）
- **Icarus BASE2 子实例参数覆写**：初版 `run_official_sim.py` 对 Icarus 使用 `-P tb_flash_attention.dut.EXP_MODE=1`，但 Icarus 未覆写子实例 `dut` 的 `EXP_MODE`（仍按默认 LUT=0 输出，触发官方 TB `$stop`）。已改为统一使用仿真专用 `submission_candidate/sim/tb_override_base2.v`（`defparam tb_flash_attention.dut.EXP_MODE = 1`，严格置于 `sim/`，不进入 `filelist_synth.f`）并配合 `vvp -n`；修正后 Icarus BASE2 与 XSim BASE2 均在干净解压目录中实测通过（512/512，1059 拍，digest `db5c60d0...`）。
- **Windows XSim 与 WSL 编码/引号细节**：已将 XSim 调用统一为 `cmd.exe /c <bat>` 列表参数，并为 WSL stdout/stderr 增加 UTF-8 容错与空字节清理，确保 `run_official_sim.py` 在 Windows 下稳定可复跑。

## 2. 沿用并明示的真实限制与 BLOCKED/PARTIAL 项（不美化）
- **16×16 同固定块映射（BLOCKED）**：条件 DSP 需求 `256+16=272 > xc7a35tcpg236-1 可用 90`，同映射不可实现，`schedule_model.csv` 对应 6 行留空时间。
- **Stress 调度模型（PARTIAL / ABSTRACT_BOUNDARY）**：基线离散事件模型未注入 stress 暂停/反压/写阻塞事件，欠预测 `75/136/113/174` 拍，按原样保留不拟合。
- **模型抽象边界**：normal 各 P/C 开关组合精确命中为**开关配置一致性复核**，非七组独立留出验证；模型以聚合偏移/屏障近似后端与 FIFO，不宣称已通过模型验证逐槽 FIFO/缓存容量。
- **K 优先遍历成本边界**：`384→320 beats`（`6144→5120 B`）为条件性解析流量估计，不宣称整机提速；额外 1 组 Q 核心数值字段 `U/D1/m0 = 1176 B` 不等于完整硬件成本；`1400 B (U+hist)` 与 `1796 B (全切片)` 为特定存储复制估算，非严格下界。
- **OOC 物理边界**：3.6.1 A（LUT `+0.063 ns`）/ F（BASE2 `+0.008 ns`）10 ns OOC 与 3.6 11 ns 回退档均未在本轮重新综合/布线；OOC 不覆盖器件 106 IOB 封装限制，不宣称板级 Fmax、比特流或动态功耗。
- **拓展研究隔离**：4A 定点量化、4B 独立 FP8 `tile4`/`tile8`（DSP=0）、4C 局部 K 预处理（260/128 拍）均未并入正式提交 RTL，不可将局部或理论数据混作整机结果。
- **交接项目方项**：最终课程报告成稿、第 27 页进阶学术查证（含 FP16/MXFP8、FA 版本文献对照、`O(N^{9/4})` 待核查项）及正式脱敏 AI 对话 trace 提交均由项目方负责。
