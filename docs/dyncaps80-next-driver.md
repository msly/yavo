# driverjson81 前置计划：原生 build/run 的结构化前端诊断

本计划已由阶段 B 第22批落实，最终结果见 [driverjson81 交付证据](../compiler/validation/driverjson81-delivery-2026-12-04.json)。下文保留实施前的入口状态、8项参考探针和原验收约定；当前 CLI 行为见 [selfhost README](../selfhost/README.md#native-buildrun-json-and-process-streams)。

本批状态与最终验证以 [dyncaps80 交付报告（2026-12-04）](../compiler/validation/dyncaps80-delivery-2026-12-04.json)为准。第 22 批 `driverjson81` 按 [2026-12-02 路线调整](../HANDOFF.md#36-路线调整先切换再扩充2026-12-02)，补齐日常 Rust-free 代理使用的原生 `build/run --json`；原稿覆盖率只作副产品，不以覆盖数字代替 CLI 验收。

## 已核实的入口与冻结行为

| 位置 | 当前机制与本批接点 |
|---|---|
| [driver.yv](../selfhost/driver.yv) `parse` | 明确以退出码 2 拒绝 `--json`、`--json-diagnostics`；已有 `argumentStart`、原生 Debug/Release、输出保护及统一清理 |
| [main.yv](../selfhost/main.yv) `command/compile/rootDiagnostic` | build/run 固定传 `jsonMode=false`；check JSON 已经沿相同前端保留词法、模块和 codegen 首错与 `SourceIdentity` |
| [support.yv](../selfhost/support.yv) | `successJson/reportJson` 输出 `yavo-diagnostics/p0`，标注 `frontend=selfhost`、`diagnostic_mode=first-error`，使用已捕获源快照 |
| 冻结 [main.rs](../compiler/src/main.rs) `compile_to_c/report/report_project` | 前端 JSON 写 stdout；成功后才进入 C 后端。`run` 随后继承程序流与退出码，程序输出不封装为诊断 JSON |

已用冻结 stage0（SHA-256 `f07a630f14ef9896a3c6c6195deb921a0b48293ac0ae1280b2ee7e106cab3c01`）和 channels79 最终 stage2 完成 8 项小探针；原始命令、流、退出码和源文件保存在 `compiler/target/dyncaps80-types/driverjson81-plan-probe/`，`results.json` SHA-256 为 `2511b3a4272b90cf29170cc0d200ec72698316300e0522bf4c9dc134dd6b588d`。

| 探针 | 实测结果 |
|---|---|
| stage0 `build --json` 成功 | 退出 0，stdout 为成功 JSON 加 LF，stderr 空 |
| stage0 `run --json-diagnostics`，程序退出 7 | stdout 为前端 JSON 加 LF、再接 `program-out\n`；stderr 为 `program-err\n`；退出 7 |
| stage0 前端类型错误，预置输出与后端调用标记 | 退出 1，错误 JSON；后端未调用，预置输出字节不变 |
| stage0 前端成功、受控后端退出 17 | stdout 仍有成功 JSON；后端 stdout/stderr 汇入 stderr，编译器退出 4 |
| stage0 `run ... -- ...` | 退出 2；冻结 Rust CLI 不支持该分隔符，不能据此删除 selfhost 既有参数透传 |
| 既有 selfhost `run ... -- --json "" "a&b"` | 三个程序参数原样到达，程序 stdout/stderr 与退出 7 透传 |
| 既有 selfhost build/run 的 JSON 标志 | 两项均退出 2、stdout 空；这是下一批明确晋升的入口 |

## 命令及流合同

接受 `build INPUT [-o OUTPUT] [--release] [--json | --json-diagnostics]` 与 `run INPUT [--release] [--json | --json-diagnostics] [-- ARGS...]`，标志可在输入路径前后，但必须位于 run 分隔符之前。沿 selfhost 严格解析规则只允许一个 JSON 模式标志；重复、两种拼写混用、未知选项及缺失参数保持退出 2。

`--` 后的全部字符串，包括 JSON 标志、空串、引号、反斜杠及 shell 字符，均属于程序参数；不扫描或解释这些参数。`-o` 的下一项仍是完整路径，`-o --json` 不能被误作诊断开关。既有 check/emit-c 的位置语法与 [diagnostics50 兼容补充](../selfhost/tests/diagnostics50/supplemental/CONTRACT.md)保持有效。

| 阶段 | stdout 与 stderr | 退出和副作用 |
|---|---|---|
| CLI 拒绝、根文件读取失败 | stdout 空，stderr 沿原文本 | 分别为 2、3；根文件未读为有效 UTF-8 时不捏造源哈希 |
| 前端首错 | stdout 恰为一个错误 JSON 加 LF，stderr 空 | 退出 1；不解析后端、不建临时目录、不改既有输出 |
| 前端通过，build 后续执行 | 先输出一个成功 JSON 加 LF；后端两路输出仍汇入 stderr | 成功 0；输出身份、后端启动和后端失败继续使用 driver49 的 2/3/4 |
| 前端通过，run 后续执行 | 成功 JSON 加 LF 后接程序原始 stdout；后端及程序 stderr 保留原始字节 | 程序普通退出码透传；POSIX 信号沿 `128+signal`；启动/清理失败沿既有优先级 |

成功 JSON 只表示前端通过；输出保护、后端或程序仍可能失败，驱动结果由最终退出码判定。验收解析 stdout 的首个完整诊断文档及其单个 LF，剩余部分按程序原始字节比较；不把 run 的整个 stdout 或 stderr 当成一个 JSON 文档，也不把后端/程序文本塞进前端 `diagnostics`。

JSON 字段、UTF-8 半开字节范围、Unicode 列、路径拼写、BFS 已加载前缀和首次错误顺序复用 [diagnostics50 合同](../selfhost/tests/diagnostics50/CONTRACT.md)。不新增 warnings、恢复多个错误、project hash、notes/fixes 或后端 JSON schema；诊断渲染不得重读源码。缺失/非法 UTF-8 模块仍按既有 E0010 和已读前缀处理。

## 实施拆分与必须保留的边界

1. `BuildOptions` 增加 JSON 模式字段，`parse` 接受两种拼写并检查重复；保留 `argumentStart` 和现有参数错误顺序。
2. main 的 build/run 路径把模式传给 `compile`，词法失败共用 `rootDiagnostic`；成功后只调用一次 `successJson(compiled.identities)`，再调用既有 `driver.execute`。解析、读源及前端诊断保持在任何后端副作用之前。
3. 不另建前端检查遍，不重复编译模块图，也不借助 Rust 子进程。`SourceIdentity` 和错误位置使用 check JSON 的同一份捕获数据；已有 `process.run` 在启动子进程前 flush，合同仍验证 JSON 前缀实际先于程序输出。
4. 保留所有可达源码与输出的同文件检查，包含根文件、模块、hardlink、symlink；非源码旧输出只在前端和身份检查通过后替换。输出保护返回 2 时允许已有前端成功 JSON，但不得触碰源码或创建后端临时文件。
5. 保留锁定 Zig、拒绝非空 `YAVO_CC`、无 shell 的 argv、临时邻居保护与已知文件清理。后端失败、程序非零退出及信号均到达清理；未知残留不递归删除，清理失败退出 4 仍覆盖先前状态。JSON 模式不增加缓存或承诺输出原子替换。

## 独立合同与验收

新增 `driverjson81` 独立合同，期望在实现执行前冻结：前端 schema/位置/哈希取现有独立 oracle 与源字节；流、argv、状态和清理取 driver49 原生探针。冻结 Rust 只校准共同行为，selfhost 的严格参数、读源退出码和首错模式以现有合同为准。

| 合同组 | 必测组合 |
|---|---|
| 解析与兼容 | 两种拼写、输入前后、Debug/Release、默认/显式输出；重复/混用、`-o --json`、`--` 后伪选项；无 JSON 调用流字节不变 |
| 前端与快照 | 成功多模块图；根词法/语法/类型/借用错误、模块读取/词法错误；Unicode/CRLF、受控改文件后仍使用快照；前端失败时后端调用计数为零 |
| 流与状态 | 成功 build；run stdout/stderr 同时非空、JSON 外形的程序输出、空/非 UTF-8 原始流、非零退出；受控后端两路输出、启动失败及非零；平台信号条件明确 |
| 文件与资源 | 源码别名保护、预置输出保全、临时邻居；后端/程序各退出路径清理与未知残留失败；程序 stdin 和参数逐字节透传 |

driver49 与 diagnostics50 中原来“build/run JSON 必拒绝”的条目须列出明确晋升清单，由新增合同接替；保留旧合同与旧预期的历史身份，不从新实现输出重生成预期，不连带放宽其余 CLI 拒绝项。check JSON、文本诊断及 emit-c 的历史兼容用例继续执行。

完成小合同后使用最终 stage1/stage2 运行原生驱动与诊断门；保留真实锁定 Zig 构建和受控后端探针的分别计数。按现行 [验证分层](validation-tiers.md)完成必要 Core、固定点、种子更新/current 及 Linux/macOS/Windows Seed/Native；仅在策略触发时升级 Full。Rust/runtime 不承担新实现。

## 后续排序

`--target`、build/check `--emit-c`、`fix`、`verify`、`allocations`、toolchain 安装/缓存命令及更广诊断 schema 分别留待后续，按代理实际阻塞和独立合同重排；本批不打包扩展全 CLI。完成后用小规模 Rust-free 代理任务观察构建失败定位与修复轮数，历史首稿、首编率和实验评分不因新增入口改写。
