# xp · FlashAttention 芯片设计

本项目用一套共享的 8×8 脉动阵列实现 FlashAttention。正式工程为 **V4-RH**，采用 UQ8.8 定点输入，默认使用 LUT 指数路径，也支持 BASE2。要了解设计和测试结果，先看[课程实验报告](./课程实验报告.pdf)。要运行工程，先看[复现说明](./代码与实验材料/FlashAttention_Code/README.md)。

## 正式工程

| 想查看什么 | 入口 |
| --- | --- |
| 课程要求与设计结果 | [大作业要求](./大作业-FA模块.pdf) · [实验报告](./课程实验报告.pdf) |
| 硬件设计 | [顶层模块](./代码与实验材料/FlashAttention_Code/01_Verilog_HDL/main/rtl/phase3/flash_attention_top.v) · [流水线核心](./代码与实验材料/FlashAttention_Code/01_Verilog_HDL/main/rtl/phase35/flash_attention_core_pipe.v) · [全部 RTL](./代码与实验材料/FlashAttention_Code/01_Verilog_HDL/main/rtl/) |
| 构建与仿真 | [综合文件清单](./代码与实验材料/FlashAttention_Code/01_Verilog_HDL/main/filelist_synth.f) · [仿真文件清单](./代码与实验材料/FlashAttention_Code/01_Verilog_HDL/main/filelist_sim.f) |
| 软件参考模型与验证 | [整数模型](./代码与实验材料/FlashAttention_Code/02_Software/main/model/) · [验收脚本](./代码与实验材料/FlashAttention_Code/02_Software/main/scripts/) · [各阶段软件](./代码与实验材料/FlashAttention_Code/02_Software/) |
| 实验数据、波形与时序报告 | [实验归档](./代码与实验材料/FlashAttention_Code/03_Evidence/) · [文件来源索引](./代码与实验材料/FlashAttention_Code/SOURCE_INDEX.csv) |

正式综合只用清单中的 16 个文件。其他阶段包含独立的实验模块和测试平台，混合编译可能产生重名冲突。

## 复核与后续研究

- [内部复核](./内部复核/评估.md)记录了补充仿真和源码比对，相关脚本与结果见[复核目录](./内部复核/)。
- [后续优化注意事项](./FlashAttention_后续优化注意事项.md)和[技术深化路线](./技术深化/路线与验收.md)说明了下一步实验。预研数据与正式工程的实测结果分开记录。
- 调研材料可以按[三个方向](./独立调研Prompt/三大方向/)浏览，也可以从[22 条任务目录](./独立调研Prompt/目录.md)逐条查看。
- AI 使用记录分为 [ChatGPT 技术对话](./AI使用记录/ChatGPT_技术对话.md)和 [DeepSeek 工程对话](./AI使用记录/Deepseek_工程对话.md)。

## 校验代码包

在仓库根目录使用 Python 3.10 或更高版本运行以下命令，核对代码包中的文件与原始校验清单是否一致。

```bash
cd 代码与实验材料/FlashAttention_Code
python3 -B prepare_project.py --verify-only
```
