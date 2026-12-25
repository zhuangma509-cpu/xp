# Yosys 与 Vivado 映射交叉核对

- Yosys 版本：0.33（WSL）；Vivado：2018.1。两者映射与 LUT 计数口径不同：Yosys `synth_xilinx -family xc7 -noiopad -noclkbuf` 输出 LUT1..LUT6 原语数量之和与 RAM32M/FF/DSP 原语数；Vivado `report_utilization` 的 Slice LUTs 等为打包后的利用率统计。**两工具结果分别报告，不取较小值合并**。
- 所有 Yosys run 在 `flatten` 前做 `check` 与锁存/除法/取模断言；映射后再做 `check` 与 `$dlatch/$adlatch/$div/$mod/$divfloor/$modfloor` 断言。

## 1. 整机 P=C=1 映射（Yosys E0/E1，含 BASE2）

| 配置 | rc | 预映射检查 | 映射后检查 | DSP48E1 | RAM32M | FDRE | FDCE | FDPE | LUT1..6 合计 | MUXF7/MUXF8 | CARRY4 | 日志 |
|---|---:|---|---|---:|---:|---:|---:|---:|---:|---|---:|---|
| V0_e0p1c1 | 0 | PASS | PASS | 80 | 47 | 16960 | 18847 | 1 | 24825 | 1016/57 | 1137 | `runs/physical/yosys_crosscheck/V0_e0p1c1/yosys_synth_xilinx.log` |
| V0_e1p1c1 | 0 | PASS | PASS | 96 | 47 | 16960 | 18847 | 1 | 25846 | 1143/145 | 1193 | `runs/physical/yosys_crosscheck/V0_e1p1c1/yosys_synth_xilinx.log` |
| V1_e0p1c1 | 0 | PASS | PASS | 80 | 47 | 16960 | 18843 | 1 | 24836 | 1022/50 | 1136 | `runs/physical/yosys_crosscheck/V1_e0p1c1/yosys_synth_xilinx.log` |
| V1_e1p1c1 | 0 | PASS | PASS | 96 | 47 | 16960 | 18843 | 1 | 25870 | 1182/158 | 1192 | `runs/physical/yosys_crosscheck/V1_e1p1c1/yosys_synth_xilinx.log` |
| V2_e0p1c1 | 0 | PASS | PASS | 80 | 47 | 17512 | 19309 | 1 | 24781 | 1096/65 | 1216 | `runs/physical/yosys_crosscheck/V2_e0p1c1/yosys_synth_xilinx.log` |
| V2_e1p1c1 | 0 | PASS | PASS | 88 | 47 | 17256 | 19309 | 1 | 25459 | 1152/85 | 1192 | `runs/physical/yosys_crosscheck/V2_e1p1c1/yosys_synth_xilinx.log` |
| V3_e0p1c1 | 0 | PASS | PASS | 80 | 113 | 5224 | 19309 | 1 | 20681 | 1102/68 | 1216 | `runs/physical/yosys_crosscheck/V3_e0p1c1/yosys_synth_xilinx.log` |
| V3_e1p1c1 | 0 | PASS | PASS | 88 | 113 | 4968 | 19309 | 1 | 21356 | 1078/81 | 1192 | `runs/physical/yosys_crosscheck/V3_e1p1c1/yosys_synth_xilinx.log` |

注意 E1（BASE2）下 Yosys DSP：V0/V1 为 96，V2/V3 为 88（原 `phase2/exp_rom_base2.v` 与阶段 3.5 的 `exp_lane_base2` 映射不同）；E0 均为 80。Vivado 的实际映射见下表与 `reports/physical.csv`，两者不一致时并列说明。

## 2. Yosys 与 Vivado 对照（整机）

| 配置(Yosys) | Vivado 实验 | Yosys DSP | Vivado DSP | Yosys RAM32M | Vivado RAM32M(check) | Yosys FDRE/FDCE | Vivado FF | Yosys LUT 合计 | Vivado LUT | Vivado BRAM36 等效 | Vivado WNS(ns) |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|
| V0_e0p1c1 | V0_lut_20ns (route) | 80 | 80 | 47 | 0 | 16960/18847 | 35303 | 24825 | 18219 | 4 | 0.057 |
| V0_e1p1c1 | V0_base2_10ns (route) | 96 | 80 | 47 | 0 | 16960/18847 | 35302 | 25846 | 20503 | 4 | -13.652 |
| V1_e0p1c1 | V1_lut_10ns (route) | 80 | 80 | 47 | 0 | 16960/18843 | 35299 | 24836 | 18361 | 4 | -6.163 |
| V1_e1p1c1 | V1_base2_10ns (route) | 96 | 80 | 47 | 0 | 16960/18843 | 35298 | 25870 | 20505 | 4 | -14.035 |
| V2_e0p1c1 | V2_lut_20ns (route) | 80 | 80 | 47 | 0 | 17512/19309 | 36301 | 24781 | 17533 | 4 | 4.342 |
| V2_e1p1c1 | V2_base2_20ns (route) | 88 | 80 | 47 | 0 | 17256/19309 | 36437 | 25459 | 18461 | 4 | 4.397 |
| V3_e0p1c1 | V3_lut_15ns (route) | 80 | 80 | 113 | 66 | 5224/19309 | 24015 | 20681 | 14635 | 4 | 1.588 |
| V3_e1p1c1 | V3_base2_20ns (route) | 88 | 80 | 113 | 66 | 4968/19309 | 24151 | 21356 | 15566 | 4 | 3.149 |

表中 Vivado 取自对应版式和 EXP_MODE 的已完成/最接近完成的整机实验（优先通过周期）；更细的周期与阶段见 `reports/physical.csv`。任务书提到的 Phase-3 BASE2 Yosys 96 DSP 在本轮 V0/V1 E1 复现；V2/V3 的新 BASE2 路径在 Yosys 为 88 DSP，需以各自工具日志为准。

## 3. 独立 loader 映射（V2 旧 loader vs V3 RAM loader）

| 来源 | 工具 | 检查/状态 | DSP | RAM32M | FDRE | FDCE | LUT 逻辑/记忆 | 说明 |
|---|---|---|---:|---:|---:|---:|---|---|
| `loader_v2` | Yosys | rc=0 pre=PASS post=PASS | 0 | 0 | 12288 | 150 | LUT1..6=4582 | `runs/physical/yosys_crosscheck/loader_v2/yosys_synth_xilinx.log` |
| `loader_v3` | Yosys | rc=0 pre=PASS post=PASS | 0 | 66 | 0 | 150 | LUT1..6=588 | `runs/physical/yosys_crosscheck/loader_v3/yosys_synth_xilinx.log` |
| `loader_v2_10ns` | Vivado 2018.1 | route=OK OOC=PASS | 0 | 0 | 12288 | 150 | LUT=3830 (Logic=3830, Memory=0, DistributedRAM=0) | `runs/physical_loader/loader_v2_10ns` |
| `loader_v3_10ns` | Vivado 2018.1 | route=OK OOC=PASS | 0 | 66 | 0 | 150 | LUT=888 (Logic=624, Memory=264, DistributedRAM=264) | `runs/physical_loader/loader_v3_10ns` |

两工具均观察到 V3 loader 把三块 cache 映射为 66 个 RAM32M 且 FDRE 从 12288 降为 0/仅余控制寄存器；V2 loader 为 12288 FDRE + 150 FDCE、无 RAM32M。Vivado 的 `LUT as Distributed RAM` 统计（264）与 RAM32M 原语数属于不同报告口径，均保留原始报告。
