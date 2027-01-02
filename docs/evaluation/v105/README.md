# 布线检查通过，电路符合要求吗？

[预定工程](PLAN.md) · [双版本原生回执与文件指纹](study.json) · [电气依据](../v104/README.md) · [路线](../SYNTHESIS.md)

**13 份工程的原生结构检查全部通过，电气验收拒绝 4 份。** 12 种接法各取一个代表，另用独立分压器加故障电流反例。正序与倒序独立生成，文件和原生结果逐份一致。每次生成都重新执行 KiCad 9.0.8 与 10.0.8。52 次原生检查中没有 ERC、DRC 错误、未接通网络或图板差异。9 版没有警告，10 版每份有 13 条封装库差异警告。每次均导出九层 Gerber 与一份 Excellon。

| 代表 | 改接 | 线长 mm | 过孔 | 端点验收 |
|---|---|---:|---:|---|
| N01 | 无 | 236.822 | 11 | 合格 |
| N03 | R7.2 改接 LOW | 257.230 | 15 | 合格，该接法仅一组可行选型 |
| N04 | R7.2 改接 LOW，R6.1 改接 V12 | 260.541 | 16 | 按下识别下限余量 −182.469 mV |
| N07 | R4.1 改接 HIGH，R7.2 改接 LOW | 266.598 | 17 | 合格，两路参考之间有并联支路 |
| N11、N12 | 上下门限相互加载 | 240.611、238.330 | 14、15 | 均不满足按下时的下限要求 |
| N13 | 与 N01 同接法，阻值不同 | 236.822 | 11 | 接点电流 5.707 mA，超过模型上限 5 mA |

从原始夹具恢复受保护的 13 个元件和位置。只有失去或新增焊盘的网络可重布。读回全部 34 个焊盘、原理图标签及料号，与 KiCad 导出的 XML 连接摘要对照。核对原始网络，再把变化的走线与宿主实际签发的工程相绑定。这个工作流允许多种连接关系，但要求保留程序签发的铜线，未实现任意手工布线的等价验证。

15 种离线篡改均在原生运行前被拦截。覆盖比较器反相、未授权端子、更改标签、替料、删改目标与保护网络、规则及文件集合等。篡改测试不计入 52 次原生检查。[开发数据来源和署名](../v88/README.md)沿用原夹具。没有调用新模型或外评。仅用于静态仿真和开发验证，不能用于制板或装车。

## 使用

```sh
uv run --frozen copperloop netboard check docs/evaluation/v105
uv run --frozen copperloop netboard inspect docs/evaluation/v105 N04
uv run --frozen copperloop netboard report docs/evaluation/v105 --out networks.html
```

以上命令使用归档。网页支持用两组电路图对照端子、参考电压、十项最差余量与原生警告。需要重新生成时，取 [v89](../v89/README.md) 第三套项目目录作为 SOURCE，准备相同版本的公开材料和本地离线映像。两个输出目录和网页文件都应使用新路径。只有 ci.netboard 运行原生工具。

```sh
uv run --frozen python -m ci.netboard SOURCE FIRST
uv run --frozen python -m ci.netboard SOURCE SECOND --reverse
uv run --frozen copperloop netboard compare docs/evaluation/v105 SOURCE FIRST SECOND
uv run --frozen copperloop netboard read docs/evaluation/v105 SOURCE FIRST/N04/project
```
