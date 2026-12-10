# 第 44 批之后的 Rust 参考覆盖清单

第 44 批将产品 Full 的既有自举门集中到 Source-free Full。Rust reference 仍自动执行旧 Full 的 Cargo Debug/Release 和实时比较；这些作业的通过不能并入无 Rust 产品资格。主线源码退役前，还需从 Cargo 用例逐项确认行为已由产品门覆盖或已明确退出合同。

## 已分离的执行路径

| 路径 | 生产者及环境 | 完整性约束 |
| --- | --- | --- |
| Native Core | C 种子、锁定 Zig，源树/PATH/stage0 前后检查 | 当前策略选例、622 原稿分类、固定点和普通 CLI；Full 下的额外 Core 明确标记 core-only |
| Source-free Full | 同一份完整冻结 bootstrap 供应应用与 CLI；Linux 外部 GCC | 2,241 语义、1,920 Debug/Release 执行、5,124 拒绝导出保护、七应用、三个独立 CLI、12 普通 CLI、5 原稿组、2 析构时点观察、SHA-256/标准错误/缓存与归档 |
| 独立 P0 | 当前种子 S2 导出器、外部 GCC，无 Rust | 原 50 run/15 panic 与三项能力控制 |
| Rust reference | 当前提交构建历史 Rust 实现 | Linux 全 Cargo；macOS/Windows 原21套选择；Debug/Release、阻塞分析、实时完整自举及原稿校准；原始日志/产物全量归档 |
| 独立性能资格 | 历史生产提交和隔离 runner | 仅在策略显式触发；不属于无 Rust 产品资格 |

`full_routing_test.py` 展开三平台条件，并对 Rust 泄漏、静默漏门、归档缺失、过早环境证明和错误 Core 授权做负对照。完整语义清单不会自动替代析构输出时点、I/O 故障注入或真实跨目标产物检查。

## 源码退役前的行为映射工作

以下是必须逐项映射的候选范围，不能仅凭文件名或“有相近用例”判为已迁移。表中的重叠入口只说明存在相关验收，不声称已覆盖每个原判据。

| Rust 测试入口 | 原判据 | 当前相关自举门 | 后续工作 |
| --- | --- | --- | --- |
| `compiler/tests/runtime_io_concurrency.rs` | flush/fatal 输出锁与重入；并发 stdin 消费者、writer 记录不丢失 | 标准错误、线程/Channel 语义夹具 | 将直接 C 探针和完整 stdout 记录校验迁到 Python/C 驱动 |
| `compiler/tests/arena.rs` / `arena_runtime.c` | arena ID、generation、界限、跨线程唯一性；外来 ID 在两种模式 panic | arena 语义、P0/完整程序插桩 | 区分已冻结的语言用例与直接 C 多线程探针；保留运行时独占判据 |
| `compiler/tests/p0_regressions.rs` | 后端诊断可见；缓冲/直接 stdout、stderr 失败；EINTR、部分写、零写、`/dev/full` | 标准错误双前端四产物、P0 | 对照故障注入与精确退出/输出，不用普通成功 I/O 替代 |
| `compiler/tests/targets.rs` | 六目标真实格式/架构、host运行、集合/模块/arena 跨编译、默认输出/错误 | buildtarget84 / runtarget85 | [逐项映射已完成](full103-target-coverage.md)：格式与基础目标合同已覆盖；明确缺口为5个原始workload的跨目标/构建host矩阵、build＋target＋override组合；未知目标提示词是既有产品差异 |
| `compiler/tests/conformance.rs` | 运行超时、错误输出/退出、sanitizer诊断、raw argv、指定第N次分配故障、禁止baseline擦除回归 | verify88 / 完整诊断 / 原生参数用例 | 区分历史报告器内部逻辑与主线仍有意义的故障协议；可迁行为须独立证据 |
| `compiler/tests/build_cache.rs` | PCH、共享/可迁移缓存及并发发布；另含stack overflow缓冲输出、signal退出 | cache100 / 原生driver | PCH/共享/并发缓存已明确不属于cache100；一般panic与signal行为需单独映射 |
| `compiler/tests/harness.rs` 及辅助模块 | 双管道排空、截止时间、重定向、父进程退出后的子孙进程清理 | Python命令执行与超时协议 | 对照完整进程树与输出协议，不以一次timeout代替 |

## 下一步顺序

第44批同提交三平台 Core、Source-free Full 和保留参考作业已[正式通过](../compiler/validation/full103-delivery-2026-12-10.json)。后续迁移上表中仍有产品独占覆盖的运行时/进程/目标行为，逐项登记已覆盖、已迁移或明确退出合同的证据。实时差分改手动前，日常产品门应继续覆盖这些必要行为；最后归档 Rust 工程与源码，同时从固定历史提交验证参考可重建。

## 运行时与执行器的具体补迁判据

以下按 `415faae` 的实际源码对照，属于后续迁移范围，不计入第 44 批新增通过数。保留原始 C/Yavo 输入及历史断言；新增 Python 驱动读取这些固定输入，不从候选输出更新预期。

| 原测试及输入 | 须保留的判据 | 现有相关证据与差额 |
| --- | --- | --- |
| [runtime_io_concurrency.rs](../compiler/tests/runtime_io_concurrency.rs) 与 [C 探针](../compiler/tests/runtime_io_concurrency.c) | `panic`、`exit`、`input`、`nested-panic`、`nested-exit`、`nested-oom`、`input-oom`、`location` 共 8 种模式，Debug/Release 各执行；精确检查输出锁顺序、重入、退出码及 panic 源位置，共 16 次。 | 普通线程/标准错误场景不能替代这些直接 C 进入 fatal/flush 的路径；该探针当前仍由 Cargo 驱动。 |
| 同文件 `concurrent_stdin_consumers_and_writers_preserve_every_record` | 两种读取组合：4 个 `readLine` 消费者，及额外并发 `readAll`；各伴随 4 个 writer。输入包含 2,048 条 UTF-8/交错 CRLF 记录、70,000 字节长记录和空行，输出再加 800 条写记录；按完整记录多重集判定无丢失、重复或交错，并检查空 stderr/退出 0。 | 应迁为两代前端 × Debug/Release × 两种读取组合；输出顺序允许线程调度变化，内容与重数不放宽。 |
| [p0_regressions.rs](../compiler/tests/p0_regressions.rs) 的输出失败与 `controlled_write` | 只读 stdout 下的缓冲写、大块直接写和先 flush 再 stderr；stderr 单独失败及 stdout/stderr 双失败；Linux `/dev/full`；POSIX 首次 `EINTR` 后每次部分写成功，以及零写返回必须终止。 | [errors51 I/O 库存](../selfhost/tests/errors51/io-cases.json) 主要覆盖文件、环境、进程、stdin 与 UTF-8 错误；这些 stdout/fatal 写入故障仍须单列。保留平台条件与两种构建模式。 |
| [arena.rs](../compiler/tests/arena.rs) 的外来 Id 与 [arena_runtime.c](../compiler/tests/arena_runtime.c) | 外来 Id 的 `get`、`getCopy`、`getMut`、`remove`、`has` 五方法均须在 Debug/Release 精确 panic；直接 C 的 `concurrent`、`bounds`、`identity`、`capacity`、`generation` 五模式各跑两种构建模式。 | 当前 [panic_foreign_id.yv](../selfhost/tests/arenaid76/panic_foreign_id.yv) 使用 `has`；语言层 Arena 夹具保留，其他方法及直接 C 的跨线程身份、界限/代际耗尽不得据此判为已覆盖。 |
| [harness.rs](../compiler/tests/harness.rs) 与 [csv_support.execute](../tools/ci/csv_support.py) | 原判据含双流各 2 MiB、100 ms 截止、退出 17、重定向/文件 stdin，以及父进程退出后仍持有输出的子孙进程清理。 | 现有 Python 执行器使用普通文件捕获，并在父进程超时时清理进程组；这与原管道排空协议不同。迁移须分别验证实际文件捕获、截止时间、父退子存和产物最终稳定性，不能仅复制测试名称。 |

`harness.rs` 还含历史冷启动 `verify.sh` 的三项嵌套测试。这些验证器实验协议须与日常产品执行器分开登记，决定保留为历史参考还是迁入 Python；不将它们重复计作语言语义缺口。`p0_regressions` 的后端 stdout/stderr 诊断转发也需对照已有 driver/json 门逐项登记，不能仅因产品改为锁定 Zig 就删除原判据。
