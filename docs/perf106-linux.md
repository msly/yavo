# 第 48 批 perf106 · 去 Rust 后的 Linux 编译耗时

**四个小程序在 Zig 缓存预热后编辑再编译，56 次都低于 200 ms，最慢 165.14 ms。空 Zig 缓存时 56 次均超过 2.67 秒。** 以 [工程目标](plan.md) 的 P50 判定，预热编辑 8/8 组达标，空缓存 0/8 组达标。范围限于 Linux x86-64 的 [small-c-v1 四个样例](../benchmarks/small-c-v1/manifest.json)。

测试基准为 [主线 `44c4334`](https://github.com/msly/yavo/commit/44c43345dba116c72163d6180f8b564fe9d234ce)。[正式测量](https://github.com/msly/yavo/actions/runs/49003473696)与[跨项目预热对照](https://github.com/msly/yavo/actions/runs/49004024871)各自只增加实验脚本与分支专用工作流。主线保留[结果与输入身份](../compiler/validation/perf106-linux-2026-12-13.json)和[可复算的原始归档](../compiler/validation/perf106-replay-2026-12-13.json)。生产驱动、默认缓存、C 种子、运行时和常规 CI 均未改动。

## 小程序的三种构建

表中每格为 7 次的 P50 / P95，单位 ms。P95 按最近秩计算，在本组中就是最大值。所有正常构建均使用未插桩的固定点编译器，目标程序运行与输出核验在计时区间外。

| 样例 | 模式 | 空 Zig 缓存 | 预热后编辑 | Yavo 同源命中 |
| --- | --- | ---: | ---: | ---: |
| integer_recurrence | Debug | 12399.89 / 12724.14 | 93.50 / 94.18 | 29.61 / 29.75 |
| vec_transform | Debug | 12242.35 / 12426.52 | 95.37 / 96.34 | 29.85 / 29.93 |
| mutref_scatter | Debug | 12334.27 / 12408.42 | 95.72 / 96.20 | 29.98 / 30.22 |
| deque_ring | Debug | 12335.08 / 12399.06 | 98.87 / 99.99 | 29.87 / 29.92 |
| integer_recurrence | Release | 2709.31 / 2727.12 | 149.05 / 150.60 | 1.20 / 1.26 |
| vec_transform | Release | 2700.73 / 2714.14 | 158.20 / 163.79 | 1.23 / 1.28 |
| mutref_scatter | Release | 2695.95 / 2707.93 | 158.74 / 164.51 | 1.30 / 1.33 |
| deque_ring | Release | 2692.36 / 2712.59 | 161.34 / 165.14 | 1.20 / 1.23 |

- **空缓存**每次新建 Zig 全局和项目目录。**预热后编辑**每个样例、模式独立预热一次，随后复用对应的 Zig 目录。两者都设 `YAVO_NO_CACHE=1`，交替顺序，删除输出文件，用增加行号的注释模拟编辑。逐轮单独导出的 C 有 7 个不同摘要，同一轮的两种缓存条件使用相同源码，Release 二进制相同。工具下载、编译器自举、操作系统页缓存清理均不在此口径内。
- **同源命中**采用显式私有 `YAVO_CACHE_DIR`、`--emit-c` 和相同可执行文件路径。每组先验证一次 miss，再验证 7 次 hit。逐次核对键、文件身份、时间戳、SHA-256 和单独导出的 C。当前[驱动](../selfhost/driver.yv)命中时仍会读取并散列已有产物。Debug 文件有 4,235,080–4,251,720 字节，Release 经 `-O2 -s` 后为 12,464–13,584 字节，四例均在 250 KB 内。这里没有单独计量散列函数。

## 首编延迟能跨项目复用多少

[独立对照源码](https://github.com/msly/yavo/blob/ecba264ea2e1d1fb68852477f159f7278109dfda/benchmarks/small-c-v1/perf106/warm.py)在另一台机器上测试 `vec_transform`。每种模式做三对交替测量，每对一侧直接空缓存构建，另一侧先在不同工作目录用相同模式编译 `int main(void){return 0;}`，仅共享 Zig 全局缓存。项目缓存始终新建，禁用 Yavo 缓存。各列分别取中位数，合计按每对实际耗时相加后再取中位数。

| 模式 | 直接首编 | 空 C 预热 | 预热后的首次项目构建 | 预热加构建 |
| --- | ---: | ---: | ---: | ---: |
| Debug | 14.081 s | 13.842 s | 109.27 ms | 13.951 s |
| Release | 2.974 s | 2.965 s | 173.91 ms | 3.138 s |

预热把绝大部分等待转移到了空 C 构建。Debug 三对总耗时差有正有负，Release 三对总耗时都增加。空 C 生成的 Debug 全局缓存约 57.4 MB，其中可见 `libubsan_rt.a` 和 `libcompiler_rt.a`，各库耗时未拆分。12 次真实项目构建共通过 48 次输出核验，Release 三对二进制一致，Debug 三对的哈希不同。

对连续使用的开发机和 CI，优先验证同一平台、工具链与构建模式下持久复用 Zig 全局缓存。单次临时环境若在构建前同步预热，仍需支付冷启动成本。

## Release 时间花在哪里

[测量脚本](https://github.com/msly/yavo/blob/08a782f9b226680d67cd06d63c28ff6354a423e5/benchmarks/small-c-v1/perf106/measure.py)只在临时 C 种子中加入单调时钟探针。每次要求探针导出的 C 与正常编译器一致。函数体的语义检查和 C 生成交织执行，合并报告。各列独立取中位数，单位 ms。占比为逐次 Zig 子进程耗时与驱动总耗时之比的中位数。

| 样例 | 加载解析 | 注册 | 检查与生成 | C 收尾 | Zig 编译链接 | 其余 | Zig 占比 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| integer_recurrence | 0.062 | 0.008 | 0.127 | 0.016 | 135.429 | 0.880 | 99.20% |
| vec_transform | 0.074 | 0.008 | 0.171 | 0.017 | 145.828 | 0.816 | 99.27% |
| mutref_scatter | 0.088 | 0.010 | 0.183 | 0.019 | 146.819 | 0.821 | 99.24% |
| deque_ring | 0.074 | 0.010 | 0.155 | 0.019 | 149.709 | 0.815 | 99.30% |

探针带 `--emit-c`，与未插桩基线分属两台 runner，阶段数据只在本作业内计算占比。即使完全消除这四例的前端时间，也只节省约零点几毫秒。

### 运行时预编译头（PCH）

在小程序作业内直接调用 Zig 0.17.1，每对采用相同的 C、运行时头文件和 Release 参数。两种顺序交替，单独预热后每例保留 7 对。每次由测量程序检查 PCH 哈希，归档保留创建时的摘要及逐次调用参数。引用不存在的 PCH 时返回 1，未生成程序。

| 样例 | 直接编译 P50 / P95（ms） | 加载 PCH P50 / P95（ms） | 逐对节省中位数 | 二进制一致 |
| --- | ---: | ---: | ---: | ---: |
| integer_recurrence | 145.66 / 147.72 | 114.14 / 115.37 | 30.46 ms | 7/7 |
| vec_transform | 154.57 / 155.53 | 122.59 / 126.54 | 31.13 ms | 7/7 |
| mutref_scatter | 157.54 / 158.67 | 126.01 / 126.81 | 31.47 ms | 7/7 |
| deque_ring | 162.57 / 167.23 | 128.38 / 129.96 | 34.19 ms | 7/7 |

28 对全部加快，逐对节省中位数 31.30 ms。创建 1,631,796 字节的 PCH 用时 70.78 ms，按本组中位数估算，约 3 次使用就能抵消创建成本。实验只计后端，尚未计入生产驱动中校验、失效和并发写入的代价。当前驱动未启用 PCH。

## 编译器自编译

28 个 Yavo 源文件共 988,487 字节，种子 C 为 3,722,312 字节。固定 Zig 0.17.1 和 `-std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -O2 -s`。前端每次输出与种子逐字节一致。后端以逐轮唯一的尾注释改变 C 翻译单元，防止直接复用同一输入，每次仍生成与该机种子编译器 SHA-256 相同的 1,877,656 字节可执行文件。

| 未插桩命令 | 样本 | P50 | P95 | 峰值 RSS |
| --- | ---: | ---: | ---: | ---: |
| `emit-c main.yv` | 9 | 168.36 ms | 171.80 ms | 70.98 MiB |
| `zig cc` 编译链接 | 7 | 16.117 s | 16.302 s | 322.48 MiB |

另做的 7 次自编译探针显示，加载解析、注册、函数体检查与生成、C 收尾的 P50 分别为 42.57、8.57、98.73、2.25 ms。旧服务器的 12.221/13.948 秒来自[未隔离单次观测](batch54-performance-protocol.md)，编译器版本与机器均不同，无法据此估算本次回归幅度。

## 隔离与证据

每个 GitHub 托管作业独占一台 Ubuntu 24.04 虚拟机，4 个可用逻辑 CPU，进程亲和性固定。沿用 [C 计量程序](../tools/ci/perf_wait4.c)的单调时钟和 `wait4`，记录命令、原始输出、RSS、前后负载和 CPU 计数。每 50 ms 检查进程表，未观察到外来已识别构建，短进程或未知名称可能漏采。外部 CPU 估算告警均只出现在种子准备阶段。两个 CPU steal tick 均在预热记录。

| 作业 | CPU | 一分钟 loadavg 范围 | 计时记录含控制与预热 | 归档文件数 |
| --- | --- | ---: | ---: | ---: |
| [自编译与探针](https://github.com/msly/yavo/actions/runs/49003473696/job/150725445720) | Xeon 6975P-C | 1.095–1.423 | 63 | 422 |
| [小程序与 PCH](https://github.com/msly/yavo/actions/runs/49003473696/job/150725445980) | Xeon 6975P-C | 0.956–1.714 | 258 | 1,553 |
| [全局缓存对照](https://github.com/msly/yavo/actions/runs/49004024871/job/150727230233) | Xeon 6973P-C | 0.493–1.694 | 22 | 136 |

三份 ZIP 按 GitHub 声明的字节数和 SHA-256 校验，全部 2,111 个成员读取并验证 CRC。每个作业有 42 个输入与基准 Git blob 核对。现场 904 次程序输出与既有期望匹配，归档记录通过次数。离线复算读取记录，不重新运行应用。

本机准备期间检测到 Cargo 并发，整组弃用。[首次试跑](https://github.com/msly/yavo/actions/runs/49002924806)遗漏启用命中所需的 `--emit-c`，未产生预期的 miss 日志。[首次预热对照](https://github.com/msly/yavo/actions/runs/49003665189)在种子准备阶段超过 95 秒，重跑仅对该准备步骤放宽至 240 秒。两轮失败的计时均未计入结果。

### 离线复算

在包含 `44c4334` 的完整 Git 仓库根目录，用 Python 3.13 和 Git 执行。先审阅复算包的 `scripts` 字段。命令向 Git 对象库补入测量提交，不移动分支或覆盖工作树。成功时最后一行为 `OK 343 904`。另有八项反例，覆盖摘要、作业状态、输入缺失、外来构建、错误复用缓存、阶段计时、命中产物身份和 PCH 二进制差异。

```sh
python3 - <<'PY'
import base64, hashlib, json, pathlib, subprocess, sys, tempfile
P = pathlib.Path
root = P("compiler/validation")
receipt = json.loads((root / "perf106-linux-2026-12-13.json").read_bytes())
packed = P(receipt["replay"]["path"]).read_bytes()
assert hashlib.sha256(packed).hexdigest() == receipt["replay"]["sha256"]
pack = json.loads(packed)
assert __debug__ and pack["base"] == receipt["source"]
with tempfile.TemporaryDirectory() as tmp:
    d = P(tmp).resolve()
    for name, item in {**pack["scripts"], **pack["files"]}.items():
        path = (d / name).resolve()
        assert d in path.parents
        data = ("".join(item["lines"]).encode() if "lines" in item
                else base64.b64decode("".join(item["base64"]), validate=True))
        assert len(data) == item["bytes"] and hashlib.sha256(data).hexdigest() == item["sha256"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for op in ("verify", "unbundle"):
        subprocess.run(["git", "bundle", op, d / "measure.bundle"], check=True)
    for key in ("primary", "global_cache_control"):
        loc = d / str(receipt[key]["run_id"])
        subprocess.run([sys.executable, "-B", d / "audit.py", loc], check=True)
        assert json.loads((loc / "verified.json").read_bytes()) == receipt[key]
    subprocess.run([sys.executable, "-B", d / "negative.py"], check=True)
    tests = json.loads((d / "negative-results.json").read_bytes())
    assert len(tests) == 8 and all(t["rejected"] for t in tests)
    assert [t["mutation"] for t in tests] == [t["mutation"] for t in receipt["negative_tests"]]
    print("OK", receipt["records"], receipt["verified_program_outputs"])
PY
```
