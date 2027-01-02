# PCBA-Bench 公开任务校准

本目录单独记录 CopperLoop 的外部开发校准。使用[作者固定版本的发布说明](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/blob/fbccbf2c5963aa622b4497722a574a8c49b25cec/README.md)与[文件清单](https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/blob/fbccbf2c5963aa622b4497722a574a8c49b25cec/manifest.csv)。这些任务随包附带答案与评分程序，禁止并入盲测集。没有调用模型、运行 App 或由 CopperLoop 生成电路。

## 结果与可用范围

**3/10 题在当前环境同时复现参考解 1 和空提交 0。** 这三题可用于后续同环境接入校准。其余七题保留部分分或未评分状态，不拿来判定 Agent 能力。没有从这组对照中确认电路硬件本身存在缺陷。

| 批次 | 空提交得 0 | 参考解得 1 | 两侧均正确 | 符合预期场次 | 部分分 | 未评分 |
|---|---:|---:|---:|---:|---:|---:|
| [首三题](first-three.json) | 3/3 | 1/3 | 1/3 | 4/6 | 1 | 1 |
| [后七题](additional-seven.json) | 5/7 | 2/7 | 2/7 | 7/14 | 1 | 6 |
| 合计 | 8/10 | 3/10 | 3/10 | 11/20 | 2 | 7 |

表中“未评分”对应 JSON 的 `null`，不补零。仅以首轮两组的 20 场为分母。[一次环境调试](ht-fer-setup.json)和[四题共八场故障诊断重放](diagnostics.json)单列，均不替代原始分。另有一次仅用于定位 ht-fer 失败阶段的独立排障观察（0.29），未保存完整回执，也不参与统计。错误关键词来自固定词表，反映日志出现过的状态，无法定位根因时保留未知。

| 公开题 | 空提交 | 参考解 | 归类与置信边界 |
|---|---:|---:|---|
| `ht-fer-v0.2-change` | 0 | 0.29 | 内核能力缺失证据充分。构建隔离报错与 Landlock ABI 的 ENOSYS 一致，不能将原因进一步归结到某一种 CPU。 |
| `dw-hub-v2.0-upgrade` | 0 | 1 | 成对通过。只确认最终验收。 |
| `ac-mx-v1-design` | 0 | 未评分 | 工具链异常。首轮 308.756 秒后未评分，重放 370.673 秒后捕获 infrastructure_error，未确定具体工具或根因。 |
| `pf-desk-v2.0-upgrade` | 0 | 0.15 | 原生工具阶段未得到可解析结果。复验仍为 0.15，具体硬件或工具原因未知。 |
| `rf-tab-v0.9-change` | 未评分 | 未评分 | 两侧均观察到映射失败。官方入口在临时目录加载本地库，同配置的 `/tmp` 设置了 noexec。推测与挂载限制相关，未进行放宽权限的反事实实验。 |
| `sf-spk-v1.0.1-design` | 0 | 未评分 | 工具超时迹象。46.516 秒后见 timeout，官方多处子进程设置 45 秒上限，无法判定具体哪一处。外层未超时。 |
| `vp-aux-v0.1-design` | 0 | 1 | 成对通过。参考侧约 762 秒。 |
| `rf-dock-v0.1-design` | 0 | 1 | 成对通过。按官方约定从 `/app/output` 交接。 |
| `lw-dim-v1-change-b` | 0 | 未评分 | 评分端标记 infrastructure_error，根因未知。仅凭静态 seccomp 关键词无法判断具体系统调用是否失败。 |
| `ht-ktl-v2.0-upgrade` | 未评分 | 未评分 | 权限要求冲突明确。官方入口显式要求 UID 0，两个非 root 控制场次均提前结束。 |

[运行环境实测](runtime.json)只读检查了 ac-mx 诊断容器。Docker Engine 29.5.3 在 Apple Silicon 上运行 linux/amd64，容器报告 x86_64 与 6.12.76-linuxkit。KiCad CLI 9.0.8、ngspice 44.2、Python 3.13.5，dw-air 镜像配有 ARM GCC 14.2.1。所有记录均沿用作者的工具版本，不与 CopperLoop 原生 KiCad 10 成绩合并。

## 来源与执行范围

[来源清单](inventory.json)逐项记录树版本、ZIP 的 SHA-256 和字节数、任务入口、资源限制、镜像摘要与隔离要求。十份 ZIP 共 14,669,126 字节，940 个文件。下载后先核对固定 manifest 的 SHA-256，再交叉核对该版本 Hugging Face 的 LFS 元数据，最后验证全部压缩包及成员路径。静态扫描只输出评分器源码中发现的 Landlock、seccomp 和 prctl 关键词，不能据此断言运行时一定支持或不需要某个内核功能。

以无模型的 Docker 运行正式包内的 `solution/solve.sh` 与最终 `tests/test.sh`。多阶段任务只测最终验收，未执行中间步骤评分。空提交直接在空的交付目录上验收。参考提交在一个独立容器产生，经过内存中的普通文件白名单检查，再交给全新的评分容器。每次均核对 `reward.txt` 与 `result.json`，未得到有效分数时保留空值。参考期望 1，空提交期望 0，任何一侧不符都不能认定该题已完成校准。运行耗时包括容器启动和交付物交接，排除构建与版本探针。

**与 Harbor 的差异**　这组记录只验证公开包的 Docker 终评入口。所有运行角色均固定 UID/GID 65532，覆盖部分元数据中声明的 root 评分身份。构建沿用发布包中的 Dockerfile 和固定基础镜像，只传入 `environment/` 上下文，禁止构建步骤联网。评分、参考解和工具探针在不同容器中执行，关闭网络，清空 capabilities，禁止获得新权限，根文件系统只读，禁止挂载宿主目录、凭据及 Docker socket。每个容器限 2 CPU、256 进程和任务声明的 3968 或 4096 MB 内存，不额外提供 swap。临时目录、角色输入、交付目录和评分日志各自使用限额 tmpfs，退出即销毁。没有把官方题库压缩包、解答、测试代码或执行原始日志置于本目录。

## 本地复验

从仓库根目录执行。Python 3.11 以上，脚本只用标准库。默认离线，只有 `--fetch` 可以补齐公开快照。默认缓存为被 Git 忽略的 `runs/v113/pcba/`，沿用准备阶段的临时目录。请让它远离 App 的文件系统、检索索引与可见上下文。

```sh
export UV_NO_CONFIG=1 UV_OFFLINE=1
uv run --frozen python -m ci.pcba_public --fetch > /dev/null
uv run --frozen python -m ci.pcba_public | cmp - docs/evaluation/external/inventory.json
uv run --frozen pytest -q tests/test_pcba_public.py
```

运行控制实验需要本地 Linux Docker 引擎或 Docker Desktop，支持 `linux/amd64`、本机 Unix socket 和 Docker 的传统构建器。该构建器允许为构建步骤显式设置 CPU 与内存上限。建议在支持 Landlock 和 seccomp 的原生 x86-64 Linux 上复验。只在首次准备时匿名拉取三只固定镜像。其压缩层总计约 1.22 GB（按 digest 去重），解压、构建缓存和工作空间还会额外占用磁盘。

```sh
host=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
config=$(mktemp -d "$PWD/runs/v113/pcba/docker-config.XXXXXX")
uv run --frozen python -c 'from ci.pcba_public import IMAGES; print(*IMAGES, sep="\n")' |
  while read -r image; do
    docker --config "$config" -H "$host" pull --platform linux/amd64 "$image" || exit 1
  done
```

以下命令依次运行首三题、后七题，也可用 `--task` 单独重跑一题。标准输出是可保存的脱敏 JSON，进度写入标准错误。存在异常、未评分或参考分数不符时，退出码为 1，请保留这次结果。

```sh
uv run --frozen python -m ci.pcba_public_controls --run
uv run --frozen python -m ci.pcba_public_controls --run --extension
uv run --frozen python -m ci.pcba_public_controls --run --task ht-fer-v0.2-change
```

## 异常复验条件

- `ht-fer-v0.2-change` 的 C11 构建会调用 Landlock。Apple Silicon 上的 `linux/amd64` 容器内，独立 ABI 查询返回 `ENOSYS`（38）。参考提交仍由官方程序计 0.29。不要把这个分数解释为模型的功能设计失败。首次调试还发现只读 HOME 阻止生成 KiCad 配置。为该目录添加独立 tmpfs 后，正式运行保留只读根文件系统。
- `ht-ktl-v2.0-upgrade` 的官方入口在初始阶段明确要求容器内 UID 0，随后要切换用户并设置 seccomp。应在另行审查过、完整支持作者隔离规范的原生 Harbor 环境复验。本运行器保留非 root 约束，不修改该检查。

下一次复验先锁定镜像、资源和官方时限，在原生 x86-64 Linux 上记录 Landlock、seccomp、KiCad 启动与官方随包动态库可加载性。优先比较出错样本在两个环境的失败阶段。对 rf-tab 核验受信任库目录与临时目录的挂载策略，对 pf-desk 定位第一条失败的原生命令，对超时与未决项记录子进程退出码和阶段用时。保持评分器、正式输入和安全边界不变，禁止把参考解或测试带入被测进程。
