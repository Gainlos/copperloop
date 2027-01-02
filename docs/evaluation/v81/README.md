# 在八层扩展坞上加一条独立附件支路

[约定及变更记录](PLAN.md) · [两次生产的验收](checks.json) · [程序入口](../../../ci/pcba_hub_eco.py) · [上一版控制器](../v80/README.md)

自编程序在公开基线的空区增加第二个竖直插座、锁断开关、检测电阻和窗口比较器。PCB 保留原有 64 件的机械结构、位置和已用引脚，补齐隐藏的 MPN 与数据手册信息。723 段原走线与 60 个过孔完整保留。新增 19 件、207 段铜线共 454.0009 mm、33 个过孔。两个独立生产容器的 12 文件及全部核验数据逐字节相同。确定性开发解，尚未在本步骤进行官方评分。

## 从失败到交付

1. 原打算用 PB2 的 ADC 测偏置，PB13 使能。保留原铜时，两个引脚均找不到出口。临时试改未采用。改为板上已有的 [TLV3012B](https://www.ti.com/lit/ds/symlink/tlv3012.pdf) 检测上、下界，[STM32G071](https://www.st.com/resource/en/datasheet/stm32g071cb.pdf) 的 PB5、PB6 读结果，PB4 使能，PB14 故障。控制器保留其余逻辑。实际重编译 Thumb 指令，换算引脚后 2,884 个刺激帧的输出与前版一致。四种窗口组合只有两路都成立时响应新的正确写入。采样是人为输入，尚无模拟电路耦合。
2. 无区填充、元件未旋转这一前提下，显式配置 43 对端点。在 0.1 mm 网格搜索正面、两内层和背面，允许通孔换层，先处理微控制器出线。初次成功布通后 KiCad 仍检出 6 处庭院重叠，包括原电源模块。改位后检测线搜索达到 23 万状态上限。提前处理检测线，保留原模块的完整庭院。没有整体重布或最优性结论。
3. 两次都从只读输入重新生成并保存工程，后续容器只读入交付副本，独立覆铜再验。KiCad 9 走原生 Python 填充器和 CLI，10 使用 CLI 重覆铜并保存。导出的 XML 与板上 270 个去重连接均相同。制造输出各有 15 个指定层和一个 Excellon 文件，检查文件名与结束标识，未做独立 CAM 轮廓、锡膏或加工厂放行。额外 11 种反例覆盖原样板、错单、错脚、错端口、削弱规则、移件、删铜、过孔和线宽等。

| 环境 | DRC 错误 | 未连接 | 图板差异 | DRC 警告 | ERC 错误 / 警告 |
|---|---:|---:|---:|---:|---:|
| 9.0.8 原工程 | 0 | 0 | 0 | 6 | 0 / 2 |
| 9.0.8 修订 | 0 | 0 | 0 | 6 | 0 / 2 |
| 10.0.8 原工程 | 8 | 0 | 64 | 59 | 0 / 2 |
| 10.0.8 修订 | 8 | 0 | 0 | 78 | 0 / 2 |

**不能作制造放行。** 两份 KiCad 10 的错误指纹完全相同，原 USB-C J1、J2 与定位孔的间距读数 0.1944 mm，小于 0.25 mm。保留公开题的原有接插件和规则。两环境均有四条原走线端点警告和两条电气引脚类型警告。其余 DRC 警告是本地与安装库封装不一致。10 的库差异从 55 到 74。原生 9 的结果不能抵消 10 的差异。工程不可直接打样或连接实物。

## 有界估算

- U11 采用公开目录中的 TPS2553DBVR-1，R27 选 66.5 kΩ。依据 [TI 表 9-2](https://www.ti.com/lit/ds/symlink/tps2553-1.pdf) 对应 1% 电阻选择的限流区间约 351–449 mA。这是选型依据，未实测时序、带载压降或热。
- [计算脚本](../../../src/copperloop/hubeco/window.py)在八枚 1% 电阻、两个参考电压端点、4.75–5.25 V 和 0–50 µA 假设泄漏的 4,096 个端点组合上计算直流窗口。关闭后端口约 234–319 mV。用 1 Ω 代替短路，另留 15 mV 扰动后最低裕量约 13.51 mV。只取 1.2 µF 总等效电容，理想瞬断后从 5.25 V 到 0.5 V 最长约 3.585 ms。未含线缆或附件额外电容、真实输入漏电、器件动态及固件延迟。更高泄漏可翻转结论，已作反例。以上不能替代整机运行。

## 使用

```sh
uv run --frozen copperloop hubeco check docs/evaluation/v81
uv run --frozen copperloop hubeco window docs/evaluation/v81
uv run --frozen python -m ci.pcba_hub_eco runs/my-hub
uv run --frozen copperloop hubeco project docs/evaluation/v81 runs/my-hub/project
uv run --frozen copperloop hubeco compare docs/evaluation/v81 runs/my-hub/record.json
```

前两条只读记录。第三条需要已缓存的[公开输入](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec)和两个固定本地镜像。最后两条比对文件摘要与记录。资料来自 hhhhhhejia/PCBA-Bench，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。归档只含自编代码、摘要、结果与引用。源工程和修改副本保留在本机。
