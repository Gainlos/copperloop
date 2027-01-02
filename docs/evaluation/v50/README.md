# 参与者能看到什么

原生验收镜像带有旧版 CopperLoop。被测程序另用一个从允许清单生成的本地镜像，仅含 Python 3.12.13、NumPy 2.5.5、Shapely 2.2.0 和必要运行库。执行前检查镜像层摘要、配置、包版本、用户和项目可见性。只读挂载独立代码包，关闭网络，设置资源限制，使用新的内存工作区。

[实验方案](PLAN.md) · [实测记录](measurements.json) · [复测记录](repeat.json) · [汇总](summary.json)

两轮各启动八个独立进程。两种工况分别走直接 JSON 输入和实际 MCP 工具调用。四个普通进程均正常给出选值，在约定路径读不到参考解、缓存、检索索引及上轮会话四类合成标记。四个阳性对照仅增加合成目录，每次都检测到全部四类标记。逐帧检查未发现标记内容被带入会话。程序启动时先报告环境，再接收工况。两轮记录完全一致。

宿主把四次普通选型结果用于四份工单，各输入方式合成一份。八份文件集合与 [v47](../v47/README.md) 对应验收记录逐一匹配，去重后四份。这个实验没有重新运行 KiCad，布局由宿主完成。受测脚本已知且可复算。指定路径和受控标记只说明本次配置下的可见性，无法保证公开答案保密，也没有验证外部任意程序的隔离。

## 本地复现

```sh
A=docs/evaluation/v50
copperloop lineage isolation "$A"
copperloop lineage build --image "$IMAGE"
copperloop lineage exercise "$A" --image "$GUEST" --out runs/isolation-1
copperloop lineage exercise "$A" --image "$GUEST" --out runs/isolation-2
copperloop lineage pair "$A" runs/isolation-1 runs/isolation-2
```

第一条只核验记录。build 从本机指定的原生源镜像生成新的本地 Docker 镜像，返回 image 字段用于 GUEST。源镜像的精确身份见 [runtime.py](../../../src/copperloop/lineage/runtime.py)。两次构建复算的文件系统归档均为 106,987,520 字节，层摘要相同。新导入的镜像 ID 可能不同，请使用同一个已验证镜像做配对。未分发镜像或上游设计。

每个批次先记录预定任务。故障时保留阶段、错误类别、容器清理状态及双向帧长度，回收无法确认则停止。超时覆盖会话通信，镜像检查、启动和清理另计。宿主上的同步计算没有独立的强制时限。正常会话中每次工具请求都在发送前核对编号。所有帧连同换行均限制为 32 KiB。
