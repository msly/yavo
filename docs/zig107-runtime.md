# 第 49 批 · Zig 原生运行库跨机器复用

[第 48 批](perf106-linux.md)测到了同机预热的收益。本批在 GitHub 托管执行机之间传递由空 C 程序生成的 Zig 全局缓存，复核另一个作业能否直接复用。代码基线为 [`b45e7c7`](https://github.com/msly/yavo/commit/b45e7c7e428c0b76b57ed2963d7dbca07cbae5b3)，[候选实现](https://github.com/msly/yavo/commit/ec9330d5b392543c3db2b4819575c896d53717c0)及[常规 CI](https://github.com/msly/yavo/actions/runs/49011334288)与下列专项试验分别记录。

**常规 CI 仅在 Linux 和 macOS 的 Native Core 使用跨机器快照。** 两台 Windows 机器恢复了相同的 2,544 个文件。一台的三轮 Release 构建全部加快，另一台全部变慢。Windows 保留原生验收，默认使用作业内独立的空目录。

## 为什么要按原生目标区分

[首轮](https://github.com/msly/yavo/actions/runs/49006800470)只按平台、架构、锁文件和脚本等信息选快照。三台消费机都通过了逐文件摘要核验，但 Linux 与 Windows 仍花费接近冷启动的时间。Windows 从 Intel Model 207 迁到 Model 173，Linux 从 Azure 内核环境迁到 AWS 内核环境。首轮未保存完整的原生目标指纹，无法把所有差异单独归因到 CPU。

| 首轮平台 | 先 Release，空目录 → 恢复后 | 后 Debug，空目录组 → 恢复组 | 组合净节省估计 |
| --- | ---: | ---: | ---: |
| Linux x86-64 | 2.65 → 2.63 s | 11.26 → 11.26 s | −3.1 s |
| Windows x86-64 | 44.04 → 44.37 s | 71.04 → 70.85 s | −4.9 s |
| macOS arm64 | 2.61 → 0.27 s | 9.16 → 0.24 s | +7.4 s |

新版把锁定 Zig 的 `zig targets` 完整输出做 SHA-256，包含本机三元组、CPU 型号和特性。只接受精确键，在恢复后再核对工具链和内容。三个平台都使用与候选分支相同的[预热脚本](../tools/seed/warm_zig.py)及[组合动作](../.github/actions/zig-runtime/action.yml)，试验使用隔离的缓存命名空间。

## 原生目标匹配后的实测

[初始发布与 macOS 复用](https://github.com/msly/yavo/actions/runs/49007410935) · [Linux 补充目标](https://github.com/msly/yavo/actions/runs/49007651311) · [Linux 跨运行复用](https://github.com/msly/yavo/actions/runs/49007768472) · [Windows 跨运行复用](https://github.com/msly/yavo/actions/runs/49008410842)

| 执行机与 Zig CPU 名称 | Release P50 | 随后 Debug P50 | 恢复步骤 | 组合净节省估计 |
| --- | ---: | ---: | ---: | ---: |
| [Linux graniterapids](https://github.com/msly/yavo/actions/runs/49007768472/job/150739302261) | 2.68 s → 159.4 ms | 11.58 s → 105.9 ms | 3 s | 11.0 s |
| [Linux znver3](https://github.com/msly/yavo/actions/runs/49007768472/job/150739302673) | 3.96 s → 249.9 ms | 16.05 s → 163.6 ms | 2 s | 17.6 s |
| [Windows znver3 #2035](https://github.com/msly/yavo/actions/runs/49008410842/job/150741402035) | 86.03 s → 957.1 ms | 134.67 s → 879.5 ms | 6 s | 213.1 s |
| [Windows znver3 #2394](https://github.com/msly/yavo/actions/runs/49008410842/job/150741402394) | 82.96 s → 123.61 s | 135.40 s → 81.76 s | 4 s | 12.4 s |
| [macOS apple_m1](https://github.com/msly/yavo/actions/runs/49007410935/job/150738456134) | 3.71 s → 626.1 ms | 14.30 s → 326.8 ms | 4 s | 13.6 s |

两台 Windows 均为 `znver3`，使用同一[快照来源](https://github.com/msly/yavo/actions/runs/49007410935/job/150738138386)。镜像标识、原生目标指纹、Zig 和种子编译器摘要、快照清单完全相同。一台 Release 从 86.03 秒降至 0.96 秒，另一台从 82.96 秒增加至 123.61 秒。后者三轮恢复后分别用了 123.61、125.51、123.57 秒。随后 Debug 节省的时间掩盖了 Release 单独使用时的退化。当前记录没有 Zig 内部重建追踪，无法判定差异的具体原因。

[首版集成](https://github.com/msly/yavo/actions/runs/49008888839)已由修订版替代。修订版的 Windows 路由不下载或发布跨机器快照，不改变已有的 Yavo 长路径专项。开发机按需在本机预热仍可使用。

正式专项共 4 轮、14 个作业，9 个作业生成新快照，5 个作业在独立执行机上恢复。Linux 和 Windows 的快照来自早先的工作流运行，macOS 的快照来自同轮的另一个作业。新目标首次制备步骤实测 Linux 16–21 秒、macOS 26 秒、Windows 151–220 秒。这些作业不参与收益统计。试验主动补齐了多种 CPU，样本比例不能用来预测生产命中率。

30 对构建的生成 C 摘要逐对相同，15 对 Release 二进制的大小和 SHA-256 逐对相同。Debug 核对运行输出。五台机器各改坏下载目录中的一个字节，均拒绝受损快照并使用新空目录重建，Release 摘要与原结果一致。60 次计时构建与 5 次回退构建各验证 4 组输出，共 260/260 通过。

恢复后 30 次构建中有 9 次不超过 200 ms。按执行机和模式分组，10 组中 3 组 P50 达标，不能把上一批单台 Linux 的结果外推到全部平台。

每个消费作业使用独立的 GitHub 托管执行机。每轮在 `vec_transform.yv` 前追加不同数量的注释，使三份生成 C 各有独立摘要。两组使用相同的源路径、编译参数和输出位置，轮换先后顺序。每组以独立全局目录和空本地目录开始，先 Release，再在同组目录中构建 Debug。每次删除旧产物，启用 `YAVO_NO_CACHE=1`、`YAVO_ALLOC_CHECK=1` 和 `--emit-c`。自举准备另用单独目录，并检查 C 种子字节固定点。

表中时间为每种模式三轮 `yavo build` 墙钟时间的中位数。组合净节省取每轮两种模式耗时之和的配对差中位数，再减去 GitHub 记录的快照步骤整秒耗时。该步骤含目标探测、下载、解包和校验。还原三轮起点用的重复复制、运行产物验证和首次制备均不计入。Debug 已经过同组的 Release 构建。该估算只覆盖一次恢复后顺序构建两种模式，不能代替整条 CI 的耗时对比。

## 使用与边界

- 开发机使用 Zig 默认全局缓存即可。新机器可按[种子说明](../selfhost/seed/README.md#optional-host-runtime-warmup)执行一次 `python3 tools/seed/warm_zig.py`，也可通过 `--mode debug` 或 `--mode release` 只准备一种模式。有自定义 `ZIG_GLOBAL_CACHE_DIR` 时，后续构建沿用同一目录。
- [常规 CI](../.github/workflows/ci.yml) 只有推送到 `main` 时 Linux、macOS 的 Native Core 能创建缺失快照。先用 Zig 0.17.1 编译运行临时空 C 程序，立即保存全局目录和清单，随后才编译项目。Yavo 源码、编译器和业务二进制均不作为预热输入。这两个平台的其他分支只读取，未命中时直接冷建。已显式指定的全局目录优先。
- 恢复时核对平台、镜像标识、Zig 二进制、工具链锁文件、原生目标、脚本摘要、模式及每个文件的相对路径、大小和 SHA-256。缺失、额外、损坏或含符号链接、目录联接的文件树触发空目录回退。损坏快照不回写，清单用于辨别内容变化，发布权限由工作流约束。
- 仅 Native Core 的自举、指南示例、自编译指标和 Optional 所有权检查接收该目录。Full、普通驱动、独立冷缓存和插桩检查保持原有环境。没有改动编译器、语言、运行时、PCH 或 Yavo 的同输出缓存。
- 本机 Linux 功能复核包括 Core 88/88、自举和身份检查 14/14、指南示例 24/24、所有权用例 1 项共 4 个产物。两轮分别通过 C 和二进制固定点，跨临时工作目录比较 stage2 C 时归一了 29 处目录前缀。本机计时不纳入上表。
- 分层计划的 39 条本机命令全部成功，331 项测试中 322 项通过。另有 6 项依赖真实目标矩阵回执、2 项依赖外部 Linux GCC、1 项依赖 Win32 进程对象，合计 9 项跳过。原生进程计量对照使用锁定的 Zig cc。新增预热与恢复测试 12/12，路由控制 16/16。

## 离线复算

[逐轮耗时、归档身份与本机回执](../compiler/validation/zig107-runtime-2026-12-13.json) · [原始 ZIP、GitHub 元数据、试验提交与复算程序](../compiler/validation/zig107-replay-2026-12-13.json)

在包含 `b45e7c7` 的完整仓库根目录使用 Python 3.13 与 Git。先审阅复算包中的 `verify.py` 和 `negative.py`。以下命令在临时 Git 对象库解开试验提交，比对源码、作业、快照、记录的程序输出和计时，再对 11 组故意破坏的记录验证拒绝行为。复算使用归档，不重新编译或运行产物。成功时末行应为 `OK 30 260 11`。

```sh
python3 - <<'PY'
from pathlib import Path
import base64, hashlib, json, os, subprocess, sys, tempfile
assert __debug__
root = Path("compiler/validation")
data = json.loads((root / "zig107-runtime-2026-12-13.json").read_bytes())
info = data.pop("replay")
packet = Path(info["path"]).read_bytes()
assert hashlib.sha256(packet).hexdigest() == info["sha256"]
pack = json.loads(packet)
assert pack["base"] == data["base"]
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp).resolve()
    for name, f in pack["files"].items():
        p = (d / name).resolve()
        assert d in p.parents
        b = ("".join(f["lines"]).encode() if "lines" in f else
             base64.b64decode("".join(f["base64"]), validate=True))
        assert len(b) == f["bytes"] and hashlib.sha256(b).hexdigest() == f["sha256"]
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_bytes(b)
    objects = subprocess.check_output(["git", "rev-parse", "--path-format=absolute",
                                       "--git-path", "objects"], text=True).strip()
    subprocess.run(["git", "init", "--bare", "-q", d / "repo"], check=True)
    env = dict(os.environ, GIT_DIR=str(d / "repo"), GIT_ALTERNATE_OBJECT_DIRECTORIES=objects)
    for op in ("verify", "unbundle"):
        subprocess.run(["git", "bundle", op, d / "trial.bundle"], env=env, check=True)
    ids = [str(r["run_id"]) for r in data["runs"]]
    for cmd in ([d / "verify.py", *ids], [d / "negative.py"]):
        subprocess.run([sys.executable, "-B", *cmd], env=env, check=True)
    assert json.loads((d / "verified.json").read_bytes()) == data
    assert json.loads((d / "rejected.json").read_bytes()) == info["rejected"]
    print("OK", data["native"]["paired_builds"], data["native"]["checked_outputs"],
          len(info["rejected"]))
PY
```
