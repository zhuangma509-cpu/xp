# RTL 来源、差异与修复说明

所有正式 RTL 均位精确、四态可仿真；未修改 `handoff/` 只读副本。

## 来源与哈希（SHA-256）

| 正式文件 | SHA-256 | 来源 |
|---|---|---|
| `rtl/fp8.v` | `d8f5c31cc32b25b378bddf04795cb7c9dace7ad2dd00153d86c4305385b50c22` | 与 `handoff/prototype/fp8.v` 逐字节相同 |
| `rtl/tile.v` | `cbd853e0fd1568bee051c75fb45b9e3241ae81ad15ce5f642a28d38131b88b19` | 复制自 `handoff/prototype/tile.v`（SHA-256 `39ad69df4a11957698d37433f2f1c22db1985d729bb6882461dd20f5a9b29f41`），仅做下述错误掩码锁存修复 |
| `rtl/dot32_4a.v` | `953dbffc6ff4dcf1d5d74fc595b865676d330aae788fdf95dd51b39ebec8593b` | 与 `handoff/prototype/dot32_4a.v` 逐字节相同 |
| `rtl/synth4b_tops.v` | `0a20f0b9818d7deefd673f4af15347b584654d5402801ac48da87820336a9e11` | Phase 4B 新写静态综合顶层封装（不是手写功能逻辑） |

## `fp8.v`

- `enc8`：UQ8.8 无符号 E4M3FN 编码（RNE，tie-to-even），1 拍延迟；最大输入 255.99609375 进位到 256（code `0x78`）。
- `dot8 #(MODE=0/1/2)`：32 项有限乘积，4×4 尾数乘法，级联移位、42 位二补码精确累加（18 位小数），NaN 传播与每事务 `invalid` 单拍脉冲。
- 原型的定点量化器/编码器未发现需要修改的逻辑；穷举 65536 原码与 Icarus/XSim 均与独立模型一致。
- 编码平局变异测试在隔离副本进行（见 `runs/negative_mutations/quant_tie`），正式文件哈希未变。

## `tile.v` 修复

原原型在 `v[0]` 时只驱动 `row0` 的 `row_err <= errors[0]`，而 `dot8 invalid` 是每事务单拍脉冲；后续 `row1..N-1` 输出时错误掩码已丢失。修复为：

- 声明 `errs [N*N-1:0]`，把全部 PE 的 `invalid` 接入该向量；
- 新增 `err_lat [N*N-1:0]`，在 `v[0]` 拍锁存整块 N×N 错误矩阵；
- `row_err` 在 `v[0]` 拍输出 `errs[N-1:0]`（row0），后续行从 `err_lat[N*idx +: N]` 取对应行，与各自缓存的 `sums` 同步输出；复位清除 `err_lat`。

其余阵列结构（N=4/8、行缓冲、`row_valid`/`row_id` 节奏、每拍 32 个输入节拍）未改动；验证见 `reports/rtl.csv`、`reports/rtl4a.csv` 与 `reports/review.md`。

## `synth4b_tops.v`

- 为 Vivado OOC 提供固定顶层：`synth_enc8`、`synth_dot0/1/2`、`synth_tile4/8`、`synth_dot_ref`、`synth_dot_qkv0`。
- 直接实例化对应 RTL 模块和参数（MODE=0/1/2、N=4/8、4A `dot32_4a` 的 W/SUM_F/SHIFT），只暴露真实功能端口；没有常量喂养、输出裁剪或附加功能逻辑。
- 综合参数 `-flatten_hierarchy none`，不强制 DSP/LUT 映射。

## 测试台与脚本

- `tb/*.v`、`scripts/phase4b/*.py`、`model/*.py` 均为本阶段独立编写；独立模型不调用验收器 `handoff/qa4b/check.py` 生成结果。
- 负向变异仅作用于 `runs/negative_mutations/` 下的隔离副本，未进入正式综合。
