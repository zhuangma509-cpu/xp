# xp · FlashAttention 芯片设计

**写课程报告请从 [报告交接](报告交接/README.md) 开始。** 第一次接触项目，可直接下载 [单文件报告资料](报告交接/报告资料合订本.md)。它按两人组任务整理了课程要求、选型、算法、时序、资源、精度、两道附加硬件题、七项分析及证据边界。

|截至 2026-12-28|工作点|口径|
|---|---|---|
|[slim · 课程主选](报告交接/工程/slim/README.md)|337 拍 × 14 ns = 4,718 ns|整段 32 维点积、单路 V，便于说明单阵列复用与存储开销|
|[guard307 · 性能对照](报告交接/工程/guard307/README.md)|307 拍 × 11.5 ns = 3,530.5 ns|16+16 分段、双路 V，另有 12 ns 集成对照|
|[sync350 BASE2 · 冻结基准](报告交接/历史/sync350验收.md)|350 拍 × 14 ns = 4,900 ns|显式 EXP_MODE=1，保留原版用于对照|

时间按裸核拍数乘目标周期计算。**完整原生门级时延签核未通过，未做板测。** 四期工程完成独立功能复验与综合，布后数据取三期相同九源的指定工作点。旧版 V4-RH 及旧报告仅作历史参考。

- [四期研究与选型](报告交接/四期研究.md) · [课程条款](报告交接/课程对照.md) · [附加硬件工程](报告交接/工程/extras/README.md) · [仿真与实验数据](报告交接/证据/)
- [九核与早期研究复现](FlashAttention_Independent/README.md) · [三期物理复核](FlashAttention_Independent/05_独立评测与选型/02_工程可靠性/physical/final/物理复核.md) · [逐角时延结果](FlashAttention_Independent/05_独立评测与选型/02_工程可靠性/native/verification/results/index.md)
- [大作业课件](大作业-FA模块.pdf) · [历史报告](课程实验报告.pdf) · [V4-RH 复现](代码与实验材料/FlashAttention_Code/README.md) · [旧版归档](代码与实验材料/FlashAttention_Code/03_Evidence/) · [内部复核](内部复核/评估.md) · [后续优化](FlashAttention_后续优化注意事项.md) · [预研路线](技术深化/路线与验收.md)

四期工程按各自的 `synth.f` 编译九份源文件，顶层同名，须分开运行。旧版 16 文件清单仅适用于 V4-RH。
