# CopperLoop v1.3 原生 KiCad 产品来源初筛

本页记录下载前的初筛。[准入计划](PLAN.md)随后冻结了下列来源、顺序和划分。[文件锁](source-lock.json)列出 9 个固定提交中的 79 个文件，共 8,248,523 字节。脚本对照 GitHub 的递归 Git 树，只接受清单中大小一致的普通文件，并核对 Git blob SHA-1，再记录原始字节的 SHA-256。文件锁不包含上游设计内容，也不表示已通过电气或工程验证。

在仓库根目录执行 `python -c 'from copperloop.intake.fetch import fetch_sources; fetch_sources(offline=False)'` 可按锁下载缺失文件。此命令只访问固定提交的原始文件地址。执行 `python -c 'from copperloop.intake.fetch import fetch_sources; fetch_sources()'` 可离线复核。缓存按 `~/.local/share/copperloop/v1.3.0/sources/<ID>/` 保留仓库路径，请只在工作副本上运行工程检查。

**3 个功能家族各列 1 个开发候选、1 个留出候选和 1 个候补。** 共 9 个独立仓库和 9 位不同的上游维护方，GitHub 均未标记为 fork。此次只审查元数据，尚无通过工程资格审查的产品。所有编号与划分均为提案。

[机器清单](sources.json) 提供固定提交、路径、字节数和链接。`candidates` 为主清单，`reserves` 为候补。`bytes` 是对应提交的 Git 树记录，`extra_schematics` 是可能需要的其他原理图，`auxiliary_paths_bytes` 列出目录中可见的规则文件、库表、符号等线索。实际依赖尚未解析。

## 建议分组

| 功能家族 | 开发 | 留出 | 候补 |
|---|---|---|---|
| 指示与显示 | LED01 点阵 | LED02 灯带接口 | LED03 灯带控制 |
| 电源 | PWR01 TPS5430 降压 | PWR02 AP63205 降压 | PWR03 线性双电源 |
| 传感与接口 | SNS01 环境传感 | SNS02 环境传感 | SNS03 光学传感 |

分组依据限于 README 所述用途。按家族预先冻结功能定义和准入条件，尤其注意 LED01 的板载显示和 LED02 的外接负载不同。若不能构成同一可测功能，记录缺口。候补不能在看到模型结果后加入，也不能直接替代不同功能的样本。

## 来源与许可

下列项目各自附有硬件许可证。可分别对照 [S 版第 3 节](https://github.com/tomunderwood99/PixelBonnet/blob/697fb21a504af15694b9c5975ca5be6b65b7e810/LICENSE#L125-L165)、[P 版第 3 节](https://github.com/zeroerrata/buck-converter-12v-5v/blob/6b3162fd9f318763bcaba2b0697a13a0082358cc/LICENSE#L76-L105)和 [W 版第 3 节](https://github.com/MbFredys/PCB-Mini-Environmental-Sensor/blob/2066cfccaf9175812ac58f30f8d5b0e9ccc67c56/COPYING#L134-L172)中有关原文及修改版分发的条款。登记时保留来源声明、署名、许可版本和适用范围。实际发布衍生工程前仍需按各自条款检查修改说明、源码提供和第三方内容。此清单只链接上游，没有再分发设计。

路径相对仓库根目录。点击仓库名可核对固定提交的目录，点击许可及声明可核对原文。

### LED01 · LMX1 7×9 RGB 点阵 · 开发候选

- [WuaLeds/LMX1-7x9-Led-Matrix](https://github.com/WuaLeds/LMX1-7x9-Led-Matrix/tree/b3bcbd9ff51907f95582976a6680b2abf5744d63) 固定于 `b3bcbd9ff51907f95582976a6680b2abf5744d63`。
- 主板 `LMX1-7x9-Led-Matrix.kicad_pcb`（942097 B），主图 `LMX1-7x9-Led-Matrix.kicad_sch`（400107 B），工程 `LMX1-7x9-Led-Matrix.kicad_pro`。
- [CERN-OHL-S-2.0](https://github.com/WuaLeds/LMX1-7x9-Led-Matrix/blob/b3bcbd9ff51907f95582976a6680b2abf5744d63/LICENSE) · [README 许可声明](https://github.com/WuaLeds/LMX1-7x9-Led-Matrix/blob/b3bcbd9ff51907f95582976a6680b2abf5744d63/README.md#L152-L165)。README 明示涵盖原理图、PCB、符号和封装，配套固件独立授权。
- KiCad 9+。仅计主板，Output/panel 下的各尺寸拼板及输出物均与主板同源。

### LED02 · PixelBonnet 灯带接口板 · 留出候选

- [tomunderwood99/PixelBonnet](https://github.com/tomunderwood99/PixelBonnet/tree/697fb21a504af15694b9c5975ca5be6b65b7e810) 固定于 `697fb21a504af15694b9c5975ca5be6b65b7e810`。
- 主板 `pixelbonnet.kicad_pcb`（594177 B），主图 `pixelbonnet.kicad_sch`（164158 B），工程 `pixelbonnet.kicad_pro`。
- [CERN-OHL-S-2.0](https://github.com/tomunderwood99/PixelBonnet/blob/697fb21a504af15694b9c5975ca5be6b65b7e810/LICENSE) · [README 许可声明](https://github.com/tomunderwood99/PixelBonnet/blob/697fb21a504af15694b9c5975ca5be6b65b7e810/README.md#L60-L68)。README 将 KiCad 设计、原理图及板模型列入硬件许可。
- KiCad 10。灯带为外接负载。排除另行授权的 EEPROM 脚本及非必要的 3D 模型。

### PWR01 · TPS5430 降压模块 · 开发候选

- [M4a1x/TPS5430](https://github.com/M4a1x/TPS5430/tree/0b9cc6ced8c34ee8868ee4a6ed9eb517894f1ca7) 固定于 `0b9cc6ced8c34ee8868ee4a6ed9eb517894f1ca7`。
- 主板 `TPS5430.kicad_pcb`（952496 B），主图 `TPS5430.kicad_sch`（157594 B），工程 `TPS5430.kicad_pro`。
- [CERN-OHL-S-2.0](https://github.com/M4a1x/TPS5430/blob/0b9cc6ced8c34ee8868ee4a6ed9eb517894f1ca7/LICENSE) · [README 许可声明](https://github.com/M4a1x/TPS5430/blob/0b9cc6ced8c34ee8868ee4a6ed9eb517894f1ca7/README.md#L31-L33)。README 表明项目可用 S v2 或更高版本，此处按随附 v2 登记。
- 作者使用 KiCad 6 nightly，需验证新版可读性。README 称参考 TI 数据手册，其他同参考设计归为同源待查。

### PWR02 · AP63205 降压模块 · 留出候选

- [zeroerrata/buck-converter-12v-5v](https://github.com/zeroerrata/buck-converter-12v-5v/tree/6b3162fd9f318763bcaba2b0697a13a0082358cc) 固定于 `6b3162fd9f318763bcaba2b0697a13a0082358cc`。
- 主板 `kicad/buck_12v_5v.kicad_pcb`（257310 B），主图 `kicad/buck_12v_5v.kicad_sch`（21461 B），工程 `kicad/buck_12v_5v.kicad_pro`。
- 另见 `kicad/buck.kicad_sch`、`kicad/input.kicad_sch`、`kicad/output.kicad_sch`。
- [CERN-OHL-P-2.0](https://github.com/zeroerrata/buck-converter-12v-5v/blob/6b3162fd9f318763bcaba2b0697a13a0082358cc/LICENSE) · [README 许可声明](https://github.com/zeroerrata/buck-converter-12v-5v/blob/6b3162fd9f318763bcaba2b0697a13a0082358cc/README.md#L112-L114)。README 说明整项设计依 P v2 发布，并列出 KiCad 项目目录。
- KiCad 10。目录另有 3 份原理图，按层次工程整体审查。与同作者其他板分组隔离。

### SNS01 · Mini Environmental Sensor 环境传感板 · 开发候选

- [MbFredys/PCB-Mini-Environmental-Sensor](https://github.com/MbFredys/PCB-Mini-Environmental-Sensor/tree/2066cfccaf9175812ac58f30f8d5b0e9ccc67c56) 固定于 `2066cfccaf9175812ac58f30f8d5b0e9ccc67c56`。
- 主板 `Kicad Files/Mini_Environmental_Sensor.kicad_pcb`（344163 B），主图 `Kicad Files/Mini_Environmental_Sensor.kicad_sch`（168753 B），工程 `Kicad Files/Mini_Environmental_Sensor.kicad_pro`。
- [CERN-OHL-W-2.0](https://github.com/MbFredys/PCB-Mini-Environmental-Sensor/blob/2066cfccaf9175812ac58f30f8d5b0e9ccc67c56/COPYING) · [README 许可声明](https://github.com/MbFredys/PCB-Mini-Environmental-Sensor/blob/2066cfccaf9175812ac58f30f8d5b0e9ccc67c56/README.md#L63-L65) · [补充声明](https://github.com/MbFredys/PCB-Mini-Environmental-Sensor/blob/2066cfccaf9175812ac58f30f8d5b0e9ccc67c56/LICENSE)。README 及 LICENSE 均指向 W v2，COPYING 提供完整许可。
- 作者明示未生产实测。路径包含空格。仅评估设计文件时也须独立验证有效正例。

### SNS02 · Freya Terra 多传感器板 · 留出候选

- [Freya-Vivariums/Freya-Terra-Sensor](https://github.com/Freya-Vivariums/Freya-Terra-Sensor/tree/2cfd1336cca915309418387d4d580f529078c4ae) 固定于 `2cfd1336cca915309418387d4d580f529078c4ae`。
- 主板 `Hardware/Freya-sensor.kicad_pcb`（564237 B），主图 `Hardware/Freya-sensor.kicad_sch`（125334 B），工程 `Hardware/Freya-sensor.kicad_pro`。
- [CERN-OHL-W-2.0](https://github.com/Freya-Vivariums/Freya-Terra-Sensor/blob/2cfd1336cca915309418387d4d580f529078c4ae/Hardware/LICENSE.txt) · [README 许可声明](https://github.com/Freya-Vivariums/Freya-Terra-Sensor/blob/2cfd1336cca915309418387d4d580f529078c4ae/README.md#L60-L61) · [补充声明](https://github.com/Freya-Vivariums/Freya-Terra-Sensor/blob/2cfd1336cca915309418387d4d580f529078c4ae/LICENSE.txt)。根许可证第 9 至 17 行明确覆盖 Hardware 下的 KiCad 设计。
- 排除软件、固件与外壳。README 另列商标规则，公开衍生设计前需复核。

### LED03 · ShieldLED 灯带控制板 · 候补

- [shieldled/reference-board](https://github.com/shieldled/reference-board/tree/f603049f3af4d93c1d146bc574ac2d74af441e09) 固定于 `f603049f3af4d93c1d146bc574ac2d74af441e09`。
- 主板 `esp32controller.kicad_pcb`（1795927 B），主图 `esp32controller.kicad_sch`（517393 B），工程 `esp32controller.kicad_pro`。
- [CERN-OHL-P-2.0](https://github.com/shieldled/reference-board/blob/f603049f3af4d93c1d146bc574ac2d74af441e09/LICENSE) · [README 许可声明](https://github.com/shieldled/reference-board/blob/f603049f3af4d93c1d146bc574ac2d74af441e09/README.md#L112-L117)。README 指明硬件设计依 P v2 发布，第三方库有独立条款。
- KiCad 10。若需分发第三方库，先核对 Libraries/footprints/ATTRIBUTION.txt 与对应许可。

### PWR03 · Bipolar 线性双电源 · 候补

- [jvedder/Biploar-power-supply-KiCAD](https://github.com/jvedder/Biploar-power-supply-KiCAD/tree/dbc2c6033f98b8297a6a8a4374471db937e0404e) 固定于 `dbc2c6033f98b8297a6a8a4374471db937e0404e`。
- 主板 `Bipolar power supply.kicad_pcb`（300775 B），主图 `Bipolar power supply.kicad_sch`（89885 B），工程 `Bipolar power supply.kicad_pro`。
- [CERN-OHL-P-2.0](https://github.com/jvedder/Biploar-power-supply-KiCAD/blob/dbc2c6033f98b8297a6a8a4374471db937e0404e/LICENSE) · [README 许可声明](https://github.com/jvedder/Biploar-power-supply-KiCAD/blob/dbc2c6033f98b8297a6a8a4374471db937e0404e/README.md#L4-L16)。README 声明整项工程适用 P v2，并另附依赖风险说明。
- 文件名包含空格。与降压模块的实现不同，不能直接替换后沿用原工况或评价定义。

### SNS03 · PMW3360 光学传感转接板 · 候补

- [siderakb/pmw3360-pcb](https://github.com/siderakb/pmw3360-pcb/tree/cd8874d863a454403262b8525a7f16351b66f0b8) 固定于 `cd8874d863a454403262b8525a7f16351b66f0b8`。
- 主板 `pmw3360_pcb_pinheader/pmw3360_pcb_pinheader.kicad_pcb`（213512 B），主图 `pmw3360_pcb_pinheader/pmw3360_pcb_pinheader.kicad_sch`（72236 B），工程 `pmw3360_pcb_pinheader/pmw3360_pcb_pinheader.kicad_pro`。
- [CERN-OHL-P-2.0](https://github.com/siderakb/pmw3360-pcb/blob/cd8874d863a454403262b8525a7f16351b66f0b8/LICENSE-CERN-OHL-P) · [README 许可声明](https://github.com/siderakb/pmw3360-pcb/blob/cd8874d863a454403262b8525a7f16351b66f0b8/README.md#L101-L105)。README 将原理图、PCB、封装与符号归 P v2 并区分两类固件许可。
- KiCad 7。FFC、JST、排针版合为一个来源，只登记排针版。光学传感与环境传感的功能范围不同。

## 隔离、同源性与可验证范围

- 按[历史示例](../v12/source-audit/demos-v1.json)、[上游清单](../v12/source-audit/upstream-v1.json)和本地筛查记录排除已使用或筛查过的示例、模板、既有上游及其已知派生项目。按候选仓库、维护方或工程名在 `docs`、`src`、`tests`、`runs/research` 的 Markdown、JSON、TXT 和 Python 记录做名称复核，未见对应项目。GitHub 的 fork 标志、不同维护方与仓库名只支持初筛，无法排除手动复制、共享参考设计或训练集暴露。
- 预登记时按整个上游设计分组。若后续自动比对发现电路、层级子图或布局近重复，连同历史项目和派生版本一起处理，已接触的组转为开发数据。不同拼板、连接器版本、修订、工况和子图不能扩大产品数。
- 仅访问 GitHub 公开元数据、README 和许可文本。未下载项目包，未查看 PCB、原理图、图像、BOM、规则或库表内容，未做试题生成、求解或模型测试。留出端仍需在隔离环境核对文件完整性、原理图与板图一致性、库依赖、功能可测性、通过见证与失败起点。对开发人员只返回预登记的抽象判定。
- 9 项设计均有明确硬件许可依据，未将只见仓库许可徽章或硬件授权不明的项目纳入。LED03 的第三方库许可仍需单独核查。文件大小不证明有足够的实装元件，任何候选都尚未取得功能或量产验证。
