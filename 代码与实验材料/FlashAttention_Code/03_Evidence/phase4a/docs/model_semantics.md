# 数值模型语义与检查方法

对应源码：`model/phase4a/model4a.py`（SHA-256 `3811e7da3100e70560c11ff65623ce6cfd4d76db6dff2d23850d9c91e43430b3`）。

## 1. 统一比较坐标

- 输出和大多数内部量均使用无符号定点原始码（raw code），实数 = raw / 2^f。
- 输入 Q/K/V 固定为原 16×32 UQ8.8 码（raw 16 bit，f=8）。`O64` 是以同一组 16×32 输入做高精度参考的结果；每个实验配置相对 `REF`（未做任何窄化）和 `O64` 比较误差。
- 矩阵坐标：`exp=0` 为 LUT 指数，`exp=1` 为 BASE2 指数；`config` 46 种；`case` 152 个（legacy 26、dev 72、holdout 48、edge 6）；每例 16×32=512 个输出码。
- 主表 `reports/matrix4a.csv` 共 2×46×152=**13984** 行；`reports/outputs.npy` 为 uint16 C 序 `[2,46,152,16,32]`。`outputs.npy` 的 SHA-256 为 `fd87c5665f9960e9b8d11439b986638c3f3641f28d3a57a8af576bfa195a6843`。

## 2. 唯一允许的量化语义

模型只允许以下操作，全部用整数实现，不使用浮点近似：

1. 输入原始码 `x` 为 UQ(f0=8) 的非负整数（0..65535）。
2. 目标格式 UQ(ib, fb)，且 `ib ≤ 源整数位`、`fb ≤ f0`；`DROP = f0 - fb`。
3. 若 `DROP=0`：直接判断 `x > 目标最大码`，是则饱和到全 1，`narrow = x`（窄位截取），`backfill = narrow`。
4. 若 `DROP>0`：`q = x >> DROP`，`r = x & ((1<<DROP)-1)`：
   - RNE：`r > 2^(DROP-1)` 或 `r == 2^(DROP-1) 且 q 为奇数` 时 `q += 1`；
   - floor：丢弃低位不增。
   - **先保留 `q+1` 进位位判饱和**：`q_inc > (1<<(ib+fb))-1` 则 `sat=1,narrow` 为全 1；否则 `narrow=q_inc[ib+fb-1:0]`。即不会先截断进位再判断而漏掉溢出。
   - `backfill = narrow << DROP`（先零扩展到原始位宽再左移），回到源小数标度。
5. `sat` 只表示该量化点发生源端饱和；输出端 `output_sat` 表示最终 `yraw > 65535` 被限幅到 65535 的次数。
6. 特殊 `DROP=0` 与高位宽窄化采用 generate 分支，不存在负移位、负 part-select、零位宽选择或有符号截断进位。

## 3. 计算与插入顺序

配置站点（`site`）为 `REF, Q, K, V, QKV, RANGE, MIX, TR_QKV, S, P, A, U, D, GUARD_U11/U10, GUARD_D4/D3`，共 46 行，定义在 `qa4a/configs.csv`。依次：

1. **输入 Q/K/V**：按配置对指定矩阵做 UQ8.8 → UQ8.fb 量化（QKV 同时作用三个，MIX 对 Q/K/V 用不同 `fb`，RANGE 为 UQ6.2/UQ4.4/UQ2.6，TR_QKV 为 floor，GUARD 类只留指定保护位宽）。
2. **分数矩阵** `S_before = Q_used @ K_used.T`（32 项整数点积，f=16）；若站点是 `S`，对 `S_before` 做 f0=16 的量化得到 `S_used`。
3. 按两块 8 键计算局部与全局最大值：`m0=max(S[r,0:8])`、`mf=max(m0,max(S[r,8:16]))`。
4. **指数**：
   - LUT：`d > 524288 (8.0)` → 0；否则 `idx=RNE(255*d/524288)` 查 `rtl/phase2/rom_lut.hex`；P/A 原始小数位 f=15。
   - BASE2：`d >= 1048576 (16.0)` → 0；否则 `t=RNE(94548*d/2^24)`，`j=t & 255`，`k=t >> 8`，`out=RNE(rom_base2[j]/2^k)`；P/A 原始 f=15。
   - P0=Exp(m0-S0)、P1=Exp(mf-S1)、A=Exp(mf-m0)。模型区分源超界归零 `out_of_range_zero` 与舍入后恰为 0 `rounded_zero`。
5. **P/A 量化**（站点 P 或 A）：P 是源 f0=15 量化到目标 fb；A 同理。
6. **D/U 累加**（f=16 与 f=23 预处理）：`D1=sum(P0)`、`D2=sum(P1)`、`U1=P0@V[:8]`、`U2=P1@V[8:]`；`D_pre = 2*D2 + RNE(D1*A / 2^14)`；`U_pre = U2 + RNE(U1*A / 2^15)`。
7. 若站点 D/U，再对 `D_pre`（f0=16）或 `U_pre`（f0=23）量化一次。
8. **归一化输出**：`yraw = RNE(2*U_used / D_used)`，`out = min(yraw, 65535)`；f=8 输出码。

`REF` 不量化任何内部站点；`RANGE*` 只窄化输入范围；`MIX*` 三位数字依次为 Q/K/V 小数位；`TR_QKV/TR_S/TR_P/TR_A` 使用 floor 舍入（与同格式 RNE 配置如 QKV4 对照）；`GUARD_D4/D3` 对 D 在 UQ8.4 目标外只保留指定小数位；`GUARD_U11/U10` 对 U 只保留 11/10 位整数精度。

## 4. 负向与边界语义

- 所有站点量化都接受 0..65535 输入；模型对 `D_pre<=0` 或量化后 `D<=0` 直接抛出 `ValueError`，拒绝零分母/wrap 后继续计算。
- **UQ8.4 输入 x=65535**：`narrow_before_sat=4096` 超过 12 位最大码 4095，正确行为是 `sat=1,narrow=4095,backfill=65520`；若截断进位/按 12 位 wrap 会错得 `narrow=0,backfill=0`。实测见 `runs/phase4a/negatives/negatives_summary.json`（`uq8_4_correct_backfill65520`、`wrap_backfill0`）。
- **GUARD_D4 全等分数**（`all_equal_scores`，LUT）：`D_pre=1048576`（实数 16.0），目标 16 bit 最大码 1048575，正确 `sat=1,narrow=1048575`，16 行饱和；若用低位 wrap 会得 `D=0`。模型在假想的 wrap 场景显式报错退出（子进程 rc=2），不把 0 替成 1；正确路径的 512 输出码 SHA-256 为 `9a8a1eed39027de3c8c3532e59c2363ce556ce11da32067806d28f9ce9005393`。这些负向例**未计入**13984 行。
- BASE2 在 `d>=1048576` 源超界归零，LUT 在 `d>524288` 归零；两者溢出门限不同，详见 Exp 报告。

## 5. 独立标量校验

- `model4a.attention4a_scalar` 是与向量/矩阵实现完全独立的 Python 任意精度标量镜像，逐元素复用同一语义但独立写路径。
- `scripts/phase4a/analysis_extra.py::scalar_report` 对全部 46 配置×2 模式共 92 组 ×13 个代表例（sample、6 个 edge、每个新增分布首个 dev 例）= **1196 组** 做独立标量对照，比较所有中间键（`S_before/S/m0/mf/P0_raw/P1_raw/P0/P1/A_raw/A/D1/D2/U1/U2/D_pre/D/U_pre/U/Yraw/output` 等）及 sat 计数、断言/中间量比对 4,467,060 项；结果 `groups=1196, passed=1196, failed=0, first_diff=null`，见 `reports/scalar_check.json` 与 `runs/phase4a/scalar/`。
- 另有 24 个相关配置×152 例共 7296 行的硬件倒数/估计/校正路径等价检查全部通过（`runs/phase4a/reciprocal/reciprocal_summary.json`）；范围限定为 REF/输入/QKV/RANGE/MIX/TR_QKV，不宣称覆盖 GUARD 配置。
- 全矩阵验收器 `qa4a/check4a.py .` 独立核对 13984 行、92 份输出签名、304 个原版基准、MIX444 等价、SHA 与逐行误差；输出：`OK 13984 rows, 304 exact references, output hashes, paired errors and MIX444 control`。
