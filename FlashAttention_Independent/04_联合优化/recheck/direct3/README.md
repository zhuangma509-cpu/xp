> 研究档案公开节选。部分历史输入、工具与报告未随附。运行请从[公开复现说明](../../../README.md)开始。

# 旧三核教师原台默认值复测

**guard6、slim、rapid 的顶层默认值 1 均直接通过。** 每核独立冷启 1,233 帧，逐帧周期分别为 323、337、320，各 631,296 个读回字零差异。三份输出都与各自的 Wide 等峰整数模型、另 14 份既有读回逐字相同。14 份记录包含重复测试，不增加独立输入种数。


来源和工具与各核 .compile、.json、.log.gz、.u16be 保留命令、源码摘要、逐帧日志和大端读回。[复查脚本](verify.py)按 ID 核帧、比较整份原始数据并再验源码。复用只读的 ../review/teacher.py 数据和工具函数。从 04 根运行下列命令，前四行核存档，后两行实跑到新目录。原跑每核 7 个分片，SHARDS 可调。

~~~bash
source ../../fpga/env.sh
cd recheck/direct3
export OPENBLAS_NUM_THREADS=1
python3 -B verify.py direct | diff -u verify.log -
SHARDS=7 python3 -B run.py replay
python3 -B verify.py replay
~~~
