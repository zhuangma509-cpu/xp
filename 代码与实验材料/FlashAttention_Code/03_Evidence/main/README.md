# FlashAttention 正式提交工程候选件（V4-RH 冻结基线）

本目录为课程工程交付最小闭包（`submission_candidate/`），严格基于冻结清单 `manifests/V4-RH.json`（`build_id = p36-joint-590ef4d17082`）构建。所有 16 个正式可综合 Verilog 模块、官方测试台 `official/code/tb/tb_flash_attention.v`、官方 8 端口 SRAM `official/code/rtl/simple_sram_8port.v` 及官方样本 `q.mem`/`k.mem`/`v.mem` 均与冻结归档逐字节一致，未做任何功能或接口修改。

## 1. 设计规格与冻结身份

- **正式版本**：`V4-RH`（`build_id = p36-joint-590ef4d17082`），`8×8` 单共享脉动阵列，定点 `UQ8.8`，`N=16, d=32`，单头，无 mask，无额外 `1/sqrt(32)` 缩放，Q 优先遍历，默认 `P=1, C=1`，维持官方顶层 `flash_attention_top` 与 8 端口 SRAM 接口。
- **指数模式**：默认 `EXP_MODE=0`（`LUT`），同源保留 `EXP_MODE=1`（`BASE2`）可选。
- **综合源与仿真源分离**：
  - `filelist_synth.f`：仅含 16 个正式可综合 Verilog 文件（含 `exp_rom_lut.v` 与 `exp_rom_base2.v` 组合 `case` ROM），**不包含**独立 FP8 实验、旧同名模块、验证封装、XOR 占位、测试台或外部 SRAM 模型。
  - `filelist_sim.f`：16 个正式 RTL + `official/code/rtl/simple_sram_8port.v` + `official/code/tb/tb_flash_attention.v`。
  - `sim/tb_override_base2.v`：仅用于仿真（Icarus / XSim）在不改动官方 TB 和正式顶层的前提下将 `EXP_MODE` 切换为 `1`（不进入综合源）。

## 2. 目录结构

```text
submission_candidate/
  manifests/V4-RH.json                 # 冻结 V4-RH 源清单与 SHA-256
  filelist_synth.f                     # 16 个正式可综合 RTL 清单
  filelist_sim.f                       # 18 个官方仿真清单（16 RTL + 官方 SRAM + 官方 TB）
  rtl/phase2/, phase3/, phase35/, phase36/
                                       # 16 个冻结 RTL + rom_lut.hex / rom_base2.hex / rom_manifest.json
  official/code/
    rtl/simple_sram_8port.v            # 未修改官方 8 端口 SRAM
    tb/tb_flash_attention.v            # 未修改官方 TB（读 build/{q,k,v,expected}.mem，写 build/rtl_output.mem）
    build/{q,k,v}.mem                  # 官方样本输入（各 512 个 16-bit 十六进制字）
  model/phase3/reference.py            # 独立纯 Python 整数 Golden 模型（读 rtl/phase2/rom_*.hex）
  sim/tb_override_base2.v              # 仅仿真用 BASE2 参数覆写（不进综合）
  scripts/
    verify_candidate.py                # 闭包、SHA-256、ROM、Golden 与卫生检查
    run_official_sim.py                # 一键生成 Golden + Icarus/XSim 仿真 + 512 字独立比对
    run_negative_check.py              # 隔离副本篡改 1 字负向测试
```

## 3. ROM 路径、工作目录与宏说明

- **RTL 内部 ROM**：`rtl/phase2/exp_rom_lut.v` 与 `rtl/phase2/exp_rom_base2.v` 为纯组合逻辑 `case` 表，仿真和综合均不依赖外部 `$readmemh` 路径。
- **Golden ROM**：`model/phase3/reference.py` 自动按相对路径定位 `rtl/phase2/rom_lut.hex` 与 `rtl/phase2/rom_base2.hex`（与两个 `.v` ROM 经 `rom_manifest.json` 校验一致）。
- **工作目录**：官方 `tb_flash_attention.v` 使用相对路径读写当前工作目录下的 `build/q.mem`、`build/k.mem`、`build/v.mem`、`build/expected.mem` 与 `build/rtl_output.mem`。入口脚本 `scripts/run_official_sim.py` 会自动在独立短路径工作目录准备 `build/` 并执行仿真。
- **宏**：正式 16 个 RTL 仅使用标准 `` `ifndef SYNTHESIS `` 保护仿真断言；官方 `tb_flash_attention.v` 编译无需额外宏定义。

## 4. 环境与复现命令

依赖：Python 3.10+（纯标准库，无需第三方包）；仿真器支持 Icarus Verilog（Windows 原生或 WSL）及 Vivado 2018.1 XSim（Windows，请尽量在无空格纯英文短路径下运行）。

### 4.1 闭包与 Golden 自检

```bash
python -B scripts/verify_candidate.py
```

### 4.2 Icarus Verilog（Windows 原生或 WSL 自动探测）

```bash
# 默认 LUT 模式（EXP_MODE=0, P=1, C=1），预期 512/512 逐字匹配，1059 compute cycles
python -B scripts/run_official_sim.py --mode lut --sim icarus --work-dir ./work_icarus_lut

# 可选 BASE2 模式（EXP_MODE=1, P=1, C=1，通过 sim/tb_override_base2.v 覆写，不改 RTL 与官方 TB）
python -B scripts/run_official_sim.py --mode base2 --sim icarus --work-dir ./work_icarus_base2
```

### 4.3 Vivado 2018.1 XSim（Windows）

若 Vivado 未在默认扫描路径，可通过 `--vivado-bin` 或环境变量 `VIVADO_BIN` 指定（例如 `D:\Xilinx\Vivado\2018.1\bin`）：

```powershell
python -B scripts/run_official_sim.py --mode lut --sim xsim --work-dir C:\fa_sim_lut
python -B scripts/run_official_sim.py --mode base2 --sim xsim --work-dir C:\fa_sim_base2
```

### 4.4 Golden 独立比对与首差定位（含负向检查）

```bash
# 独立生成 expected.mem 并与实际 build/rtl_output.mem 逐字比对，失配时输出 first_mismatch（index/expected/got）
python -B model/phase3/reference.py \
  --q official/code/build/q.mem --k official/code/build/k.mem --v official/code/build/v.mem \
  --mode lut --output work_icarus_lut/build/rtl_output.mem --report work_icarus_lut/compare.json

# 负向测试：在隔离临时副本中翻转 expected[257] 1 bit，验证比对器返回非零并精确定位 index=257
python -B scripts/run_negative_check.py --mode lut
```

## 5. 已测物理实现参考（OOC，未在本候选件重跑）

以下结果源自冻结的 Phase 3.6 / 3.6.1 Vivado 2018.1 实测报告（器件 `xc7a35tcpg236-1`，Out-of-Context 约束，正式 RTL 源哈希与本目录完全一致）：

| 档位/模式 | 实测结果 | WNS (ns) | LUT | FF | BRAM36 | DSP | 说明 |
|---|---|---:|---:|---:|---:|---:|---|
| 10 ns OOC — LUT (`EXP_MODE=0`, 3.6.1 A) | PASS | +0.063 | 14853 | 24237 | 4 | 80 | 0/67957 setup fail，0 hold fail，0 阻断 DRC |
| 10 ns OOC — BASE2 (`EXP_MODE=1`, 3.6.1 F) | PASS | +0.008 | 15793 | 24373 | 4 | 80 | 0/68333 setup fail，0 hold fail，0 阻断 DRC |
| 11 ns OOC — LUT / BASE2 (3.6 回退档) | PASS | +0.393 / +0.359 | 14853 / 15791 | 24237 / 24373 | 4 | 80 | 保守回退档 |

> 说明：OOC 仅验证核心边界时序，不覆盖 `xc7a35tcpg236-1` 封装 106 IOB 引脚限制，不能由 OOC PASS 推导出板级实测 Fmax、比特流或功耗结论。
