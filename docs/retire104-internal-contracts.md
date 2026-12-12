# 第 45 批：原 Rust 源内测试的接口处置与产品谓词

原 `82ed3252026e240abb584697727308b5bb95c954` 的 **18 个 `compiler/src/*.rs` 模块**另有 **15 个 `#[test]` 声明**，分布在 4 个模块；14 个模块没有此类声明。15 项中，14 项是断言测试，`process::subprocess_fixture` 是注册为测试的子进程夹具。它们与 `compiler/tests` 的 180 个集成声明分别清点，不能用后者替代前者。[完整扫描与声明清单](../tools/ci/rust-retirement-originals/source-units/manifest.json)保留全部 18 个源文件的 Git blob、SHA-256、字节数和逐文件 ID 数组，包括 14 个零项。

本页逐项区分私有接口退役与当前产品谓词。本机补验收使用 Full `54088ace…`。[三平台正式验收](../compiler/validation/retire104-delivery-2026-12-12.json)使用 `f396270`，各平台的编辑助手、快照、双流输出、分配与语义检查绑定各自的 Full 回执和最终环境证明。旧版 `90219f9` 的记录仅覆盖当时实际执行的项目。

## 原始字节与主线边界

主线只保存原 `#[cfg(test)] mod tests { ... }` **测试模块片段**，含其测试 helper；不保存 Rust 编译器生产实现。完整原文件可以从上述 Git 提交和已有历史归档恢复，本机复核副本只在 `build/retire104/source-unit-original-full/`。四份测试片段均按原字节保存为只读数据，不参加 Rust 编译或执行。

| 原文件 | 主线测试片段 | 原文件字节区间，半开 | 片段字节数 | 片段 SHA-256 |
|---|---|---:|---:|---|
| `compiler/src/allocations.rs` | [allocations.tests.txt](../tools/ci/rust-retirement-originals/source-units/allocations.tests.txt) | `46965..47380` | 415 | `0ac55aff644aebdcfc03f519375c26100f42e9817169e0eb9443193a8199280e` |
| `compiler/src/closure_free.rs` | [closure_free.tests.txt](../tools/ci/rust-retirement-originals/source-units/closure_free.tests.txt) | `8612..11250` | 2,638 | `bcdffa1aebc2ae2bc2665b699114b60104e2f612342b686e66763def7d9b9392` |
| `compiler/src/fix.rs` | [fix.tests.txt](../tools/ci/rust-retirement-originals/source-units/fix.tests.txt) | `12821..16646` | 3,825 | `cffc45e57ada59e8c4a1fe3a41f68127099634efa3ef73ddd2395bf34b40b4b8` |
| `compiler/src/process.rs` | [process.tests.txt](../tools/ci/rust-retirement-originals/source-units/process.tests.txt) | `7906..12494` | 4,588 | `a159443d2a9bb10b804b848c53089ce0417b9766e62c66e907c436adffc0e420` |

声明的行号按原文件 `fn` 行计；`body_start/body_end`、`declaration_start/declaration_end` 均为原完整文件的 UTF-8 字节偏移。声明哈希覆盖首个连续函数属性行的缩进至配对闭括号，包含 `#[cfg(unix)]` 等前置属性，不含末尾换行。读取片段时减去 `test_excerpt.start` 即可定位原声明。15 个 ID 按字典序以 LF 连接、无末尾 LF，SHA-256 为 `4034f08f5221d99dc2a89895e6003ecd4347982507b4b12f7fa83ffab0404ca6`。

## `closure_free`：历史私有分析接口

原 helper `captures(body)` 先将 body 放入 `fn main() { let f = (a, b) => BODY }`，只执行词法分析和语法分析，再要求第一个语句为 `Let`、其初始化表达式为 `Closure`。它调用旧 `free_variables(params, body)`，断言每个返回项满足 `source[span.start..span.end] == name`，最后比较名称数组。测试没有进行类型检查，也没有冻结数值形式的 span 起止坐标。

5 个测试包含 7 个 body、20 个预期名称对应的 span 子串检查。原名称数组约束词法绑定、去重和首次出现顺序；这些都是旧内部分析返回值的约束。当前编译器没有公开这个 Rust 内部 API，正式消费者检查已冻结 callback 的运行输出或诊断。处置为**历史内部接口参考**：保留全部原 body、预期数组、helper 和声明身份，不将相关语言用例登记为这 5 项私有 API 测试已原样迁移。

| 原 test ID | 已冻结的相关产品用例 | 当前消费者实际约束 | 原私有谓词的处置 |
|---|---|---|---|
| `closure_free::local_shadow_does_not_capture_outer_resource` | `threads78_run_heap_local_shadow`；`collections73_run_heap_scalar_block` | Heap callback 内的局部变量有效；外层 String 在 heap 使用后仍可输出 | 原空 free-name 数组及第二个 body 的 `[offset, bias]` 去重、顺序保留为历史参考 |
| `closure_free::initializer_reads_outer_binding_before_local_exists` | `threads78_reject_heap_capture_in_initializer`；`threads78_reject_heap_capture_before_shadow` | 捕获旧名字后在 callback 内重新声明，同属冻结 `E0011` 拒绝 | 未将这些拒绝等同于原 `[x, seed]`、tuple 初始化绑定顺序或块退出后的 `[hidden]` |
| `closure_free::nested_closures_propagate_only_lexically_free_names` | `closures63_run_sort_nested` | 外层 callback 使用 `extra`，内部 sort callback 可执行 | 该内部 callback 自身不捕获自由变量，不能替代“仅在 inner 使用的 outer 向外传播”及精确排除 token/local/a/inner |
| `closure_free::branch_loop_pattern_and_handler_bindings_have_limited_scope` | `closures63_run_sort_loops`；`threads78_run_sort_callback_scope`；`threads78_run_heap_callback_scope` | callback 外循环/if-let 变量可用，callback 内现有 scope/spawn 行为受冻结输出约束 | 原 callback 内 if-let 的 else/token、双 for-in 绑定、range、match、catch、with 九名称数组保留为历史参考 |
| `closure_free::only_value_references_are_captures` | `closures63_run_sort_block`；`collections73_run_heap_owned_capture` | callback 中字段访问、局部值及拥有捕获的现有行为受输出约束 | 未据此宣称原五名称数组或 Container/int/field/generic/value/inner/result/text 排除集已逐项检查 |

### 当前保守 callback 边界

[冻结语义清单](../selfhost/tests/cases.json)同时保留接受与拒绝边界。`threads78_run_heap_local_shadow` 的完整输出是 `1\n2\n3\nouter owner\n`；`threads78_reject_heap_capture_in_initializer`、`threads78_reject_heap_capture_before_shadow` 固定诊断类别为 `E0011`。这两个拒绝用例的当前原始输出分别出现 `5:13`、`6:13`，但清单没有 `diagnostic_at`，不能把观察到的列号改写成已有冻结断言。

`closures63_reject_stored_closure` 保留通用 stored closure 的 `U0001` 边界；`closures63_unsupported_closure_rebind` 保留原稿及当前 `U0001`，并明确旧 Rust 接受而当前 callback 子集仍拒绝的既有分派。没有为迁移私有名称数组扩大闭包语义，也没有改变冻结 2241 的任何原稿、类别或预期。

上述相关 case 已在本机正式 Full `54088acecde88846f52442ff6ee6d628dce2fdf03bd0251ad85ab8e2ef4d88f5` 中检查：两前端检查、生成 C 一致性，以及适用用例的 Debug/Release 运行均有原始证据。Full 纯 reader 回执 SHA 为 `d0c03d282fa05ddd8cbb3fa24a7430f391a103fcab1430674669ad22767213fd`。[本机交付索引](../compiler/validation/retire104-local-full-2026-12-10.json)给出这条链的身份；逐 case/原始流的只读复核记录在本机 `build/retire104/source-unit-capture-allocation-audit.json`，SHA `65e235e0b1326768832e84894c46758e292abe16ac866183fd4d150f96737161`。该记录对 `90219f9` 三个冻结输入根的 2774 份 YV 做了完整原 body/包装程序字节搜索，7 个原 body 均无相同输入映射。

原 7 个 body、7 个名称数组及共享 parser/AST/span helper 的完整字节见 [closure_free 测试片段](../tools/ci/rust-retirement-originals/source-units/closure_free.tests.txt)。清单保留每个原函数的绝对字节区间与声明 SHA；上述比较表给出各自的处置，不从候选输出生成新预期。

## `allocations`：保留已知分配与未知证据的两个维度

原 `allocations::known_allocation_keeps_unknown_evidence` 有四个断言：`MAY ∨ UNKNOWN` 的状态仍为 `may_alloc`，未知证据位仍为真；`NONE ∨ UNKNOWN` 的状态为 `unknown`；`NONE ∨ NONE` 的状态为 `no_alloc`。这不是将三个状态排成单一大小关系，而是分别合并“存在已知分配”和“存在未知证据”。原直接 Rust 构造调用已经随私有实现退出主线；以下当前产品消费者保留其四个可观察谓词。

[现有 allocation 消费者](../tools/ci/selfhost_allocations.py)的 `effect` 校验状态与 `has_unknown` 的一致性，`join` 对两个事实分别做布尔 OR，`report_graph` 对每个 operation 的 parameters/callee、函数汇总及调用边独立重算。`query` 对 `calls/mixed`、`calls/dispatch`、`calls/pure` 固定状态与 unknown 位；[原始查询冻结清单](../tools/ci/allocations104.json)另外保存 10 份原源和 17 次查询的输入、subject 与原断言。

| 原断言 | 当前固定消费者 | 保存的原查询/节点 | 原始结果 |
|---|---|---|---|
| `MAY.join(UNKNOWN).status() == "may_alloc"` | `calls/mixed`；原 `allocation-04/demo` 与 `allocation-10/push` | format 的 parameters=`unknown`、callee=`may_alloc`；Heap.push 汇总 | `may_alloc` |
| `combined.unknown == true` | `calls/mixed`、`containers/heapPush`；`allocation-10/push` 显式冻结 `has_unknown=true` | 原 format 混合调用及保存比较器的 Heap.push | `has_unknown=true` |
| `NONE.join(UNKNOWN).status() == "unknown"` | `calls/dispatch`；原 `allocation-03/demo` | Inspect.inspect 的 parameters=`no_alloc`、callee=`unknown` | `unknown` / `has_unknown=true` |
| `NONE.join(NONE).status() == "no_alloc"` | `calls/pure`；原 `allocation-01/demo` | return 的 parameters 与 callee 均为 `no_alloc` | `no_alloc` / `has_unknown=false` |

原 format 证据的实参顺序是 `UNKNOWN` 后与 `MAY` 合并，和旧构造表达式的书写顺序相反；两个事实的 OR 合并均满足交换律。这里登记的是当前产品谓词保持，不登记为原 Rust 类型构造表达式重新执行。

本机正式 `selfhost-allocations/receipt.json` 的 SHA 为 `2ca24c25c43dde6cfbd2a11df528c74358690f19f3945a59ac640d2b37466eea`，绑定上述 Full `54088ace…`。stage1、stage2 的原稿查询证据分别为 `124592ad7b29df68765c18fd777a93b0da26ef2a740a85556d989ba309777afc`、`360d4daa894e58900c97f33dbe62984738c1b74e12f53863a2398a478b40fbcf`，各含 10 源、17 查询。每次保存 source before/after、完整 command、stdout/stderr，并由纯 reader 校验；四个相关 stdout 在两阶段逐字节相同：

| 保存的查询 | stdout SHA-256 |
|---|---|
| `allocation-01/demo` | `0da9e7f0bab3edd65ec1d4a3cbca727127f3486024d63d7f1700087ae0c21044` |
| `allocation-03/demo` | `3decd5c3335d615ef8c0ef886ad7ed8e0eeec221d2bb5bfef89657360266a305` |
| `allocation-04/demo` | `8d820e0f970e069c23694d93facc3084518a64c0a58b77c08fe8762c80c194da` |
| `allocation-10/push` | `51ca83619a98bb9a7b7b6ef4792cbb68a7cb5d3f2aa7471f30624dd8cc94fdb1` |

本次只读复核还在这 8 份已有 JSON 上调用固定 `90219f9` 的 `effect/join/report_graph` 消费者，逐个参数、被调者、汇总及源码位置全部通过。没有重新运行编译器、产品或 Rust 测试；普通 suite 的临时查询流并未被补造，持久证据来自以上原稿查询目录。

## `fix`：真实编辑助手与安全发布

原 `fix.rs` 四个声明共有 19 条显式断言。当前直接调用真实 `selfhost/fix_edits.yv`，没有复制一个与产品脱节的编辑算法；辅助模块从同一合格 Full 的实际源码取出并核对 SHA。

| 原声明 | 原断言 | 当前消费者与处置 |
| --- | ---: | --- |
| `edits_use_original_utf8_offsets_and_reject_ambiguous_ranges` | 8 | 原 UTF-8 byte offsets、相同编辑去重、越界/反向/重叠/同起点冲突；双前端 × Debug/Release，32 次实际断言执行 |
| `candidate_checks_do_not_pollute_original_compilation_type_tables` | 2 | Rust `TypedProgram` 同对象重生成 C 与 TLS 检查接口退役，原两断言留在手动历史套件；当前 `__fix-check` 独立进程维持产品检查隔离 |
| `replacement_rejects_a_stale_snapshot_and_cleans_its_temporary_file` | 3 | 真实旧快照拒绝、`new` 原字节不变、完整目录集合不变；原私有错误字符串 `source changed` 改为当前 `Io` API，文字谓词单独处置 |
| `replacement_preserves_permissions_and_refuses_links_and_read_only_sources` | 6 | POSIX 原 0640 权限及目录完整性、symlink/hardlink 拒绝、原 0444 只读拒绝、`new` 原字节保全；保留原 `cfg(unix)` 条件 |

[真实 helper 向量](../tools/ci/semantic104/fix-unit104.json)与 [Yavo harness](../tools/ci/semantic104/source_units/fix-edits.yv)进入原 `semantic-retirement` producer、归档和纯 reader。原 36 测试/167 输入与先前 place 回归保持各自计数；新增 `source_units` 是 1 原测试、8 断言、4 原生执行、32 次断言求值。完整补充语义门为 481 条命令，归档 SHA `ca974483ae101e00f96ef9571ac84b3f288690cc0faa56bb251d7b1849ae405e`。

[快照证据消费者](../tools/ci/selfhost_fix_snapshot_evidence.py)保存每个原操作的实际命令、两路原始输出、操作前后文件字节、mode 和完整目录集合。Linux 双前端共 24 条命令、28 份状态观察、160 份文件；16 次原断言完整重放，2 次原错误文字谓词有明确处置。原 fix89 并发检查继续执行，其原有临时输出没有被重新登记为这批持久证据。完整 `selfhost-fix` 保持 84/84 casegroups。

## `process`：完整输出与有界清理

[精确处置表](execution104-reference-disposition.md)保存原五声明到当前消费者的关系：4 个断言测试加 1 个无独立断言的注册夹具。

| 原谓词 | 补充实际消费者 |
| --- | --- |
| 双流完整读取 | stdout 线程同时写 1 MiB `X`，主线程写 1 MiB `Y` 到 stderr；退出、超时状态、完整字节数与 SHA 都重判 |
| 双流超限后的预览与全量哈希 | 真实 `verify` 经 native helper 输出 4 MiB +65,536 字节；分别检查 stderr-only 和双流，4 MiB 预览、truncated、完整字节数/哈希、程序 exit 0 与无 timeout |
| 运行中进程截止与清理 | 实际 timeout、非成功退出、完整捕获返回小于 3 秒 |
| 父进程先退出，后代持有输出 | 同一 POSIX case 同时满足 parent exit 0、child-ready、后代原本存活、timed_out、完整双流哈希、整体小于 3 秒及清理后输出稳定；本机实际 0.512936410 秒 |

当前执行器使用文件捕获；原 Rust 管道缓冲机制与 libtest 文本前缀没有伪装成当前产品接口。`verify` 限制的是保留预览，读取完整捕获文件时的内存使用不等同于旧管道缓冲实现。原 stderr-only/双流 payload 和当前 C helper 源、真实产品 C/二进制、报告、命令与全量原始流均保留。

补充 `execution-retirement` 为 160 条正式命令，归档 SHA `8a8650b60c6ac2cde89844447efa2f950ad98bb8650739acd95ee00a69202ec6`；补充 `verify` 为 42/42 casegroups，新增 4 场景由独立 reader 逐字节重放。Windows 专有 helper 分支的实际交叉链接通过；原生 Windows 运行由补充 CI 验收。

## 最终证据绑定

[独立补充读取器](../tools/ci/internal_unit_receipt.py)在 CI 最终 Full 环境证明之后运行：验证两份 CLI 来自同一完整冻结 Full、两个真实 producer 的路径及二进制身份，并重放新捕获与快照证据。即使 stage1/stage2 二进制 SHA 相同，也不能互换其角色路径；读取的 stdout/stderr/report 必须是实际产品目录中的同一文件，不能换成内容相同的期望文件。

本机补充读取器回执 SHA 为 `c102bd888497241c9232b75ff69dbe63dd4ad0346cff548dccc82d881df051e6`，绑定最终环境 SHA `972443461b22638ae8efa779649edaa9e9065603926ceb92aa3c7c4d5632f5c2`。最终环境沿用已合格的完整 Full 和未变化的六门，显式绑定新的 `semantic-retirement-fix104` 与 `execution-retirement-process104` 原路径/归档；旧默认目录和全部旧回执原样保留。新增根级组合回执 SHA `830d707ff0eefa7b5c33ba445c845b8057fc716b2f94176028111510b17f1acf`。这组本机证据不替代补充提交的三平台 CI。

Windows 输入路径拼写修复后，因工具输入身份变化，在同一 Full 下重新执行 `runtime-retirement-path104`、`semantic-retirement-path104`、`p0-native-path104`，三门 producer/package/reader 全部 exit 0。最终组合选取这三份新证据、已有 `execution-retirement-process104` 与其余四门；新的环境 SHA 为 `ea264f143a17c70bed04e756fbd84d973d08af96daf20e3b9e63d8104d281c13`，补充纯读取器 SHA 为 `f6f908e20f498494babb47f55af93e709d4b25609d3f43451be5b1886e5b7ce7`，组合回执 SHA 为 `8c7a28a40ad54776580f33a1d7353b58a87d2debf35d936c28c80b103b1e8b3f`。八门当前共 3,039 条命令；上述旧组合、旧环境及旧补充读取器原始文件另存保留。
