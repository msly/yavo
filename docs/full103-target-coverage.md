# 第 44 批目标构建覆盖映射

按 `415faae` 的源码和冻结判据核对，[targets.rs](../compiler/tests/targets.rs) 的六目标格式、CPU、Linux 静态链接和基本 host 执行已有自举验收；剩余主要是原始复杂工作负载的真实交叉编译矩阵，以及 `build --target` 与后端 override 的直接组合。以下结论来自源码映射，不是新增编译结果。

## 六个 Rust test 的对应关系

| Rust test | 当前冻结验收 | 判定 |
| --- | --- | --- |
| [every_target_produces_the_right_binary_format](../compiler/tests/targets.rs#L102) | [buildtarget84/cases.json](../selfhost/tests/buildtarget84/cases.json) 的六个 `product_<target>` 行真实构建并读取实际二进制头；[执行入口](../tools/ci/selfhost_buildtarget.py#L243)还比较独立 C 导出与持久 C 字节 | 通用格式与静态链接合同已覆盖且加强；原 `run_arith.yv`、全部 Release 组合和每个 host 构建全部六目标的矩阵尚不等价 |
| [host_runnable_target_runs_correctly](../compiler/tests/targets.rs#L126) | [runtarget85/cases.json](../selfhost/tests/runtarget85/cases.json) 的六个 `target_<target>` 行，在每个 host 上恰有一个真实 `run --target`，其他五个退出 2；真实行要求 JSON、`42\n`、空 stderr 和退出 0。`release_opaque_exit7`、`debug_text_streams` 另覆盖真实两文件程序的 Release/Debug、stdin、参数、状态和 stderr | host 选择与执行机制已覆盖；原算术 workload 尚未在显式 host target 下逐项保留 |
| [collections_and_mutable_returns_compile_for_all_targets](../compiler/tests/targets.rs#L139) | buildtarget84 唯一产品源为四文件 `success_bfs_diamond`，没有 Deque/Heap、拥有捕获比较器或可变返回 | 真缺口：原 `run_collection_returns.yv` 的六目标构建与 host 执行 |
| [modules_compile_for_all_targets](../compiler/tests/targets.rs#L144) | BFS 已覆盖模块发现和共享依赖；没有原 `modules/basic` 的 interface 实现、泛型约束/方法、跨模块借用返回，也没有 `modules/arena` 的 Arena、Id、sink 与 spawn/join | 部分覆盖：两个原始模块 workload 的六目标构建与 host 执行仍缺 |
| [arena_identity_and_graphs_compile_for_all_targets](../compiler/tests/targets.rs#L173) | BFS 不含 Arena；原 `run_arena.yv` 的递归图、Id 集合键、代际失效、增长/移动和跨线程身份行为不在目标产品行中 | 真缺口：原 Arena workload 的六目标构建与 host 执行 |
| [target_errors_and_default_output_name](../compiler/tests/targets.rs#L197) | 未知目标、foreign target、非空 YAVO_CC 拒绝及 Windows 默认名均有相关冻结行；具体组合与诊断文本见下表 | 大部分覆盖；补一条 build＋显式 target＋override，并登记既有诊断差异 |

六个真实产品 ID 为 `product_x86_64_linux_musl`、`product_aarch64_linux_musl`、`product_x86_64_windows_gnu`、`product_aarch64_windows_gnu`、`product_x86_64_macos`、`product_aarch64_macos`。[产品源](../selfhost/tests/diagnostics50/fixtures/success_bfs_diamond/main.yv)经 left/right 调用 shared 的整数函数，结果为 `42\n`；它能证明模块链接和基本目标构建，不能替代复杂 runtime workload。

## 格式判据与实际矩阵

旧 [format_of](../compiler/tests/targets.rs#L44) 主要检查 magic 与机器字段，Linux 静态链接通过全文件不含 `ld-linux`/`ld-musl` 判断。当前 [executable_header](../tools/ci/selfhost_buildtarget.py#L44) 读取真实产物并要求：

| 产物 | 当前判据 |
| --- | --- |
| ELF | ELF64、小端、版本、可执行类型、非零入口、有界的 program headers、存在 PT_LOAD、没有 PT_INTERP；PT_DYNAMIC 中不得有 DT_NEEDED |
| PE | 有界 DOS/PE 头、非零 section 数、可执行标志、非 DLL、PE32+ optional header、匹配机器字段 |
| Mach-O | 64 位 magic、匹配 CPU、MH_EXECUTE、有界且完整的 load commands、LC_MAIN 或 LC_UNIXTHREAD |
| 检查器控制 | [header_controls](../tools/ci/selfhost_buildtarget.py#L100) 对每种格式检查错误 CPU、错误 OS、非 executable 和截断头负控制 |

[selected](../tools/ci/selfhost_buildtarget.py#L140) 只在 **Linux x86_64 stage2** 构建全部六目标；stage1 及 macOS/Windows 两阶段只构建本机目标。旧 Rust 测试在每个 runner 上均遍历六目标。当前 `product_x86_64_windows_gnu` 为 Debug 并验证 PDB，其余五种产品为 Release；旧原始 workload 矩阵全部使用 Release。

[实际执行判断](../tools/ci/selfhost_buildtarget.py#L307)同时匹配 OS 和 CPU。三平台各自已有真实 host 执行；Linux aarch64、Windows aarch64、macOS x86_64 仍是结构检查。后续可复用现有头解析器、负控制、目标词汇和 foreign-target 选择，不必重建这些测试。

## 错误与默认输出

| 旧判据 | 当前对应 | 退役处理 |
| --- | --- | --- |
| `build --target riscv64-linux` 退出 2，stderr 含 `supported targets` | buildtarget84 `usage_unknown`、`usage_partial` 等要求先于源读取/后端退出 2；[当前判据](../tools/ci/selfhost_buildtarget.py#L253)检查 `unknown target: …\nusage:` 前缀，run 还有 `unknown_name` 等 | 拒绝行为已覆盖；原提示词未保留。[当前实现](../selfhost/driver.yv#L134)返回 `unknown target: …`，普通 usage 不列 `supported targets`。记录为既有产品诊断差异，不能标为原文本合同相同 |
| 已知 foreign OS 的 `run --target` 退出 2 | runtarget85 每平台五个 foreign `target_*`，以及 `foreign_missing_root_invalid_cc`、`foreign_arch_missing_root`，同时验证 same-OS/other-CPU、缺失源与非法后端的优先级 | 已等价覆盖并加强 |
| `YAVO_CC=cc build --target x86_64-linux-musl` 退出 3 | [driver49](../selfhost/tests/driver49/cases.json) 的 `reject_nonempty_cc_override` 和 [driverjson81](../selfhost/tests/driverjson81/cases.json) 的 `reject_nonempty_cc` 覆盖 build；runtarget85 `matching_cc_override` 覆盖带目标的 run。[共享 backend](../selfhost/driver.yv#L180)无条件拒绝非空 override | 实现更严格，但旧 build＋显式 target 组合没有直接冻结行。最小补该组合，要求退出 3、无后端调用、无产物 |
| Windows target 无 `-o` 生成 `<stem>.exe` | 两个真实 Windows `product_*` 验证 `main.exe`；`argv_x86_64_windows_gnu`、`argv_aarch64_windows_gnu` 验证 `multi.part.yv → multi.exe`；`argv_explicit_output` 验证显式输出保持字面值 | 命名合同已覆盖；原算术 workload 的目标行可顺带保留精确默认名，不再建立重复命名套件 |

buildtarget84 的旧 `usage_run` 已由 [legacy-promotion.json](../selfhost/tests/runtarget85/legacy-promotion.json)绑定旧 case、manifest 与 freeze 哈希后显式迁移；[promote_run_boundary](../tools/ci/selfhost_buildtarget.py#L154)按 host 判断为 missing-source read 或 foreign-target usage。不能把旧 manifest 中的原拒绝文字当作当前功能边界。

## 后续最小 workload 集合

保留以下 **5 个原始入口、共 10 份 Yavo 源文件**，固定源身份与原输出；不改写历史源或替换为简化程序。

| 原始入口 | 源文件数 | 关键行为 / 原 stdout |
| --- | ---: | --- |
| [run_arith.yv](../compiler/tests/p0/run_arith.yv) | 1 | 原 8 行算术输出：优先级、负数除余、位运算、u8 环绕、i8 边界、u64 最大值、布尔组合 |
| [run_collection_returns.yv](../compiler/tests/p0/run_collection_returns.yv) | 1 | Deque/Heap、拥有比较上下文、可变返回、扩容/回绕、拥有临时值清理；`collection returns ok\n` |
| [modules/basic/main.yv](../compiler/tests/modules/basic/main.yv)，含 algorithms/contracts/models/util | 5 | interface、泛型与跨模块借用；`Ada 10 8\n` |
| [modules/arena/main.yv](../compiler/tests/modules/arena/main.yv)，含 graph | 2 | 跨模块 Arena 图、删除后 Id 失效、sink 与线程转移；`B\n1 1\n` |
| [run_arena.yv](../compiler/tests/p0/run_arena.yv) | 1 | 递归 Person 图、Id 的 Map/Set/排序、代际失效、300 元素增长/迁移、跨线程唯一性、`Id[Rc[int]]` 传递；`arena ok\n` |

逐项保留旧三个 runner 的 workload 范围，需要 **5 入口 × 6 目标 × 3 构建 host = 90 次真实 Release 构建**。每次经自举 `build --target`，检查原始输入身份、格式/CPU及 Linux 静态链接。旧 Rust 断言直接执行的是集合、两个模块与 Arena 的 **12 个 host 匹配 Release 产物**，另有 **3 条 `run_arith.yv run --target <host>`** 和 **3 条 `YAVO_CC=cc + build --target`**。执行检查退出码、原 stdout 和适用的空 stderr；默认名、目标解析、格式负控制和 foreign-target 门继续复用，不重复计入新矩阵。

新驱动若统一执行全部五种 workload 的 host Release 产物，将得到 **15 次 Release 产物执行**；其中新增的 3 次算术 Release 执行属于补强，不是原测试已经存在的数量。

若改为 Linux 集中交叉编译、其他 host 仅本机构建，将减少真实跨构建 host 组合；这需要明确登记覆盖范围变化，不能称为旧矩阵的等价迁移。语言 Full 中存在相近集合/Arena/模块夹具，也不能代替这些 workload 与目标 ABI、链接及平台 backend 的组合。
