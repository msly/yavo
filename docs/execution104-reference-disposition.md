# execution104：执行器、标准库 I/O 与缓存历史测试分派

基准为 `82ed3252026e240abb584697727308b5bb95c954`。原文件字节、9 个 Yavo 字面量、分配故障头文件和原始断言记录在 `selfhost/tests/execution104/originals.json`；`freeze.json` 的固定 SHA-256 为 `bacee563791678d91557845444ad59ba5daa71e30fab25cc21375f53efc46d45`。补充缓存原片段、历史断言及当前 `buildemit83` 合同来源单列在 `tools/ci/execution104_cache.json`，不将候选编译器输出用作预期。

生产入口为 `tools/ci/execution_retirement.py --bootstrap-output ... --output ...`，回执入口为 `tools/ci/execution_retirement_receipt.py` 加 `--archive ...`。生产入口只接受当前完整 `full-fixtures / frozen-fixtures` 自举，检查运行前后无 Rust 环境、stage1/stage2 各自身份、输入未改动和两个前端生成 C 一致。归档前缀为 `execution-retirement`。早期使用旧资格二进制的开发预验收明确标记 `formal: false`。

## 当前矩阵

| 项目 | Linux / macOS | Windows |
| --- | --- | --- |
| 原始 Yavo 程序 | 9 份 × 两个前端生成 C，逐源比较 | 相同 9 份生成 C；原生字节 argv / SIGXCPU 不执行 |
| 通用执行、标准库及故障命令 | 112 | 89 |
| 补充缓存通用合同 | 24 × 两个前端 | 24 × 两个前端 |
| 总原始命令记录 | 160 | 137 |
| 双流捕获 | 原每流 2 MiB O/E；另加并发每流 1 MiB X/Y | 相同 |
| 进程隔离 | 独立 session 的原进程组 | 恢复主线程前已加入禁止 breakaway 的 Job |
| 父退出后子孙仍活 | 原 200 ms shell、原 500 ms child-ready 场景，另加两层持续写流子孙 | 两层持续写流子孙 |
| 平行独立进程 | 原组被终止后独立组继续成功完成 | 原 Job 被终止后独立 Job 继续成功完成 |

命令计数包括编译、导出、控制及程序运行，不能当成独立语言语义用例数。Windows 跳过 POSIX 原始字节 argv、SIGXCPU 和 shell 原进程组场景；保留真实 Windows Job 子孙清理、正常退出、超时、文件重定向及标准库输入输出。

## `conformance.rs`：逐项分派

| 原测试 | 当前处理和保留判据 |
| --- | --- |
| `timeout_metadata_accepts_numbers_and_strings_and_rejects_invalid_limits` | 历史 Rust 报告器 JSON 元数据解析，归档参考。产品 `verify` 参数边界仍由现行 verify 门验证；本门独立构建原循环源，再施加 100 ms 运行截止。 |
| `fixed_source_comparison_uses_lexical_strings_and_interpolations` | 历史报告器用于分类修复前后源文本的 token 签名；没有迁入产品编译路径，保留原测试作历史参考。 |
| `baseline_update_cannot_erase_a_regression` | 历史报告器的 baseline 更新事务，随报告器退役。现行门不更新 baseline：固定输入 SHA 失配直接失败，负控制覆盖改写冻结身份。 |
| `runtime_deadline_is_enforced_separately_from_the_build` | `deadline.yv` 为原字节。每个前端完成独立构建后单独执行，100 ms 超时、非成功退出、清理小于 3 秒；构建有独立 120 秒截止。 |
| `allowed_outcomes_reject_wrong_exits_extra_output_and_sanitizer_diagnostics` | 原 `allowed_outcomes` 报告协议归档。本门直接核对确定的退出码、原始 stdout/stderr、panic 类别，拒绝混入 sanitizer 诊断；负控制包含错误退出、重算哈希后添加输出、伪装成 panic 的 sanitizer 输出。 |
| `raw_argument_and_fault_metadata_are_validated_without_lossy_decoding` | 原 JSON 模式/hex/fault 元数据 schema 归档。仍有产品意义的原生参数和分配时点由下面两项实际进程探针承接；原生 argv 以额外 `argv_bytes` 完整记录。 |
| `fault_injection_starts_after_startup_and_can_select_a_later_allocation` | 原 `allocation.yv` 与 `fault_alloc.h` 字节不变。两前端各 Debug/Release，N=1 输出 `entered`，N=2 多输出 `first`，均 P-OOM；无故障和 N=3 正常输出到 `second`。N=1/2 保留原中文启动 argv，证明启动分配不消耗用户 main 后计数。 |
| `invalid_native_argument_stops_before_user_main` | POSIX 两前端各 Debug/Release，原源和 `66ff` argv 不变：非零退出、stdout 空、单行 `YAVO-STARTUP-UTF8`；另有同一二进制正常启动控制。 |

## `stdlib_io.rs`：原组合完整保留

四个程序均原字节导出并以 `-O0 -DYV_ALLOC_CHECK` 构建。没有以仅包含相似 API 名称的其他 fixture 代替原组合。

| 原测试 | 原输入与断言 |
| --- | --- |
| `read_all_and_utf8_errors` | 原词频文本输出 5 行计数；`ok\n ff \n` 以退出 1 返回 `Utf8(offset: 3)`。 |
| `read_line_strips_newlines_and_reports_bad_lines` | CRLF、含空格行、空行、无末尾换行共 4 行；第二输入在首行后报告 `Utf8(offset: 0)`，后续文本不被输出。 |
| `files_round_trip_and_errors` | 写入和读回 `out.txt`，检查文件原字节；不存在文件为 Io 错误，截断 UTF-8 文件报告偏移 3。 |
| `args_are_utf8_or_the_program_does_not_start` | 原 `one`、`two words`、`é` 参数与计数；POSIX 原 `ok`、`fe` 参数退出 2、main 不执行、启动 UTF-8 错误。 |

## `harness.rs`：协议迁移及真实生命周期边界

| 原测试/辅助入口 | 当前处理 |
| --- | --- |
| `subprocess_fixture` | Rust 测试可执行文件内的子模式改为固定的独立 `harness_probe.py`；`large/sleep/exit/input` 的字节和退出值均保留。该辅助入口不另计语言测试。 |
| `capture_drains_both_pipes_while_the_program_runs` | 当前执行器把两流写入普通文件，分别验收精确 `O × 2 MiB` 和 `E × 2 MiB`。不宣称仍使用旧并行 pipe drain 实现。 |
| `capture_has_a_deadline_and_preserves_unsuccessful_exit_status` | 原 100 ms、5 秒睡眠、清理小于 3 秒和退出 17 全部保留。 |
| `capture_stdio_preserves_redirected_output_and_file_input` | 实际文件 stdin；另一次执行显式重定向 stdout 到独立文件，普通 capture 为空、目标文件及 stderr 原字节正确。独立文件创建为 exclusive，不覆盖已有文件。 |
| `timeout_kills_descendants_even_after_the_parent_has_exited` | POSIX 保留原 shell 命令和 200 ms 截止；两平台再验父已退出、孙进程持续写入、整组/Job 到截止被终止、返回后双流 SHA 保持稳定。 |
| `verifier_rebuilds_checkout_sources_and_checks_success_for_both_arms` | 历史冷启动 `experiments/coldstart-2026-11-20/verify.sh` 的 Rust/Yavo 双臂实验协议；保留为手动历史参考，不属于当前 Full 消费链。 |
| `verifier_rejects_wrong_exit_streams_and_build_failures` | 同一历史实验报告器的负控制，原 Rust 测试完整归档；当前生产门的退出、原始流和构建失败各自逐条验收，不重复计算旧报告器测试。 |
| `verifier_timeout_is_a_failure_and_kills_the_program_tree` | 历史实验脚本的继续后续场景协议归档；生产执行器的实际子孙清理由当前原 shell 和跨平台两层子孙探针覆盖。 |

检索当前工作流和工具未找到调用该冷启动 `verify.sh` 的主线入口；实验 README 的引用为当时复核方法。它保留历史路径和实验语境，未改造成新的 Full 验收器。

POSIX 在清理完成前不 reap leader，因此其 PID 无法被分配给无关进程组。Linux 用 `waitid(WNOWAIT)` 观察退出；缺少该 Python API 的 macOS 用系统 `ps` 观察仍保留的 zombie，最后仍用 `wait4` 取 RSS。只终止原 session 的原进程组；主动建立其他 session/进程组的守护进程不在该合同内。

Windows 创建挂起子进程，加入设置 `KILL_ON_JOB_CLOSE`、未允许 breakaway 的 Job 后才恢复主线程。父退出不丢失 Job 的子孙所有权；终止后必须观察 `ActiveProcesses == 0` 才关闭捕获文件。分配 Job 前和恢复后发生异常都进入终止并等待路径。原生 Windows 中断测试分别注入这两个时点，不能由 Linux 模拟结果代替。

## `compiler/src/process.rs`：五个单元测试声明

本节单列编译器内部单测，不计入 `compiler/tests` 集成函数台账。原完整文件在 `82ed325` 的 SHA-256 为 `b03f4c08f1fa763faeeb20379fbb21bfb06416f6baa6782aba673e727c729164`；主线仅保存测试模块片段及原文件身份，完整生产实现仍由 Git 历史恢复。新增 Python/C 控制独立转写原测试的载荷、计数和截止，不把候选输出生成预期。

| 原声明 | 当前入口与固定断言 | 架构处置 |
| --- | --- | --- |
| `subprocess_fixture` | 原声明带 `#[test]`，没有 `#[ignore]`；缺少 `YAVO_PROCESS_FIXTURE` 时立即返回，供另外四项以 `--exact` 调用。当前子模式由归档内 `inputs/process-unit-fixture.py` 和产品输出 C helper 承担。 | 辅助声明，无独立验收断言；不重复计为第五个产品行为。 |
| `drains_both_pipes_and_hashes_the_complete_streams` | `harness-original-dual`：stdout 独立线程写入 `X × 1,048,576`，主线程写 stderr `Y × 1,048,576`，10 秒截止，退出 0、无超时、完整字节计数和全流 SHA；reader 从两份原文件重算。 | Rust libtest 前缀退役，当前前缀为空。仍测试并发写入与完整双流结果；捕获介质改为普通文件，不宣称复演旧 pipe drain。 |
| `caps_retained_output_without_stopping_reads_or_hashing` | 真正产品 `selfhost_verify.py` 的 `truncated-stderr`、`truncated-both`，两个自举前端分别执行。真实原生 C helper 每个活跃流写入 `4,194,304 + 65,536` 字节；双流模式以 pthread / Windows thread 并发写入。核对原始落盘流、4 MiB 预览、精确 `truncated`、总量、全流 SHA、程序退出 0、无超时、10 秒产品运行截止；截断前缀的 matches 必须为 null。原 stdout `4 MiB + 1,024` 用例仍保留。 | 产品 4 MiB 报告预览合同保留。旧流式读取器最多保留 4 MiB 内存的设计为历史架构；当前 `verify_io.capture` 读取完整文件后生成预览，不声明相同内存上限。 |
| `timeout_kills_a_running_process_and_returns_within_the_cleanup_bound` | `harness-deadline` 保留超时、非成功退出、完整调用耗时小于 3 秒三条断言。该既有场景使用 5 秒 sleep / 100 ms deadline，而原 unit fixture 为 30 秒 / 300 ms。 | 原 `ready` 文本没有被这项原测试断言；不额外计为已迁移输出断言。 |
| `timeout_kills_pipe_holding_descendants_after_the_parent_exits` | POSIX `harness-original-pipe-holder`：子进程完整写出 `child ready\n` 后才发布 PID marker，父观察 marker 后退出 0，子进程继续 sleep 30 秒；整个捕获调用从启动起有 500 ms 截止。同一次命令必须超时、父退出 0、stdout 原字节正确、有活子进程证据、组清理完成、全流 SHA 完整、调用耗时小于 3 秒；返回后再观察 150 ms，双流身份不变。 | 原测试仅限 Unix。当前普通文件的完整性以无活跃组成员和返回后稳定性证明；不把旧 pipe EOF / optional SHA 的内部类型当成现行接口。Windows Job 子孙场景继续独立验收。 |

产品超限控制的 helper C 原稿、实际编译 argv/退出/双流、helper 二进制身份、Yavo wrapper 原稿与 helper 参数、两个预期文件、真正 `verify` 命令及其落盘报告、生成 C、运行二进制和 `tests.stdout` / `tests.stderr` 全部保留。`capture_limit_evidence` 是可由归档 reader 重用的纯断言函数；它从原始流判定，不接受只有汇总成功标记的证据。

execution focused tests 对原 1 MiB 并发控制的错误全流 SHA、同 case 清理耗时达到 3 秒，以及产品报告伪造退出、超时、截断标志、总量、SHA、前缀匹配和不完整 raw stream 做反向控制。

## `build_cache.rs`：当前合同与退役机制分开登记

当前 cache100 是显式启用的私有本机、同一输出缓存；只有 `build --emit-c`、无显式 target 且输出仍在时可命中。下面的“历史”保留原测试及原期望，不迁移成较弱断言冒充通过。

| 原测试 | 当前分派 |
| --- | --- |
| `runtime_pch_header_is_immutable_across_concurrent_misses` | PCH 及并发 writer 机制退役，历史参考。 |
| `runtime_pch_header_recreation_invalidates_old_pch_before_readers` | PCH header/读者协调退役，历史参考。 |
| `runtime_pch_is_reused_across_code_edits_and_matches_direct_build` | PCH 命中与 PCH/direct parity 退役，历史参考。 |
| `runtime_pch_separates_target_mode_and_instrumentation` | PCH 键退役；当前同输出模式与插桩键、显式 target 旁路由本门 `cache-key-*` / `cache-cross-target-bypass` 另行验证。 |
| `corrupted_runtime_pch_is_rebuilt_before_use` | PCH 产物不存在于当前 cache100，历史参考。 |
| `runtime_pch_cache_has_bounded_lru_entries` | PCH LRU 退役，历史参考。 |
| `second_build_hits_and_produces_identical_binary` | 同输出 Miss→Hit 及保留文件身份由 cache100 两真实应用和后端调用见证覆盖。旧“换输出路径命中、恢复被改坏产物”合同退役；cache100 对这些状态执行 Miss 重建。 |
| `key_covers_code_mode_target_and_alloc_check` | 本门使用原 `one/two` 源，真实 Debug、Release、Release+ALLOC_CHECK、改源码键分别 Miss 且互异；显式 `aarch64-linux-musl` 依现行合同为旁路，保留跨编译产物且不执行。 |
| `moved_source_lines_rebuild_so_panic_locations_stay_true` | 原 panic 源与加注释源，保留同输出 Miss 和 stderr 中 `main.yv:2:`→`:3:` 的实际程序断言。 |
| `module_change_invalidates_entry_build` | 原 main/maths 字节，同输出 Miss→Hit→Miss；修改模块后原输出 `2\n`。 |
| `corrupted_entry_is_rebuilt_and_healed` | 旧共享可执行产物/checksum 布局退役；当前 cache100 的 `corrupt_output`、`corrupt_record`、恢复后 Hit 和删除产物后 Miss 是当前对应合同。 |
| `concurrent_builds_publish_one_consistent_entry` | 当前不支持同一输出的多进程并发写入；旧共享 entry 并发发布及 PCH 互斥为历史参考。 |
| `macho_cache_misses_and_pch_paths_produce_identical_signed_bytes` | 旧共享缓存独立输出和 PCH/direct 签名逐字节 parity 退役，不以新目标矩阵的 Mach-O 格式检查冒充该断言。当前目标产物与验证/可重现构建合同分别由对应门负责。 |
| `failed_backend_cleans_writer_storage_and_preserves_existing_output` | 私有临时目录清理、失败时 C export 保留由本门实际后端故障控制承接；**旧 binary 保留断言为冲突的历史合同**。现行 `buildemit83` 明确冻结启动失败删除旧 binary，已启动 linker 可留 partial；详见下节。 |
| `eviction_bounds_the_number_of_entries` | 旧共享 binary LRU/`YAVO_CACHE_MAX_ENTRIES` 已退役；当前同输出 memo 无该 LRU 承诺，历史参考。 |
| `bypass_paths_leave_no_cache` | 本门保留实际程序成功运行、关闭缓存不建立指定缓存目录、不可用缓存路径仍构建成功；旧回退警告文本归历史合同。 |
| `stack_overflow_is_a_panic_and_keeps_buffered_output` | 原源：P-STACK、退出 101、stdout 精确 `before\n`、stderr `:0:0: stack overflow`；两前端原生运行和 driver `run` 均检查。 |
| `run_reports_a_program_killed_by_a_signal` | 原 spin 源保留。先真实编译，再把 1 秒 CPU 限制仅施加到程序，观察 SIGXCPU；独立后端桥让 driver 执行同一已构建程序并保留 152。旧共享 build→run 缓存及旧诊断文本为历史；现行 driverjson81 冻结 128+N 与空 stderr。 |

### 已接受的输出发布边界

`selfhost/tests/buildemit83/cases.json` 的 `start_failure_removes_old_program` 指定 `expected: launch`、`effect: exported`、`program_effect: removed`；同目录 `CONTRACT.md` 明确后端已启动后允许留下 partial program。这两份文件的 `82ed325` 原 SHA 同时绑定到补充缓存 fixture，旧二进制保留原断言仍存为 `legacy_failed_backend`。

本批不改变 driver 发布语义，不做“launch 失败删、编译失败还原”的特例，不刷新已有冻结结果。故障控制记录真实输出存在性、旧字节是否保留、保留的 C export 和清理后 writer 目录。今后若引入事务式二进制/PDB 发布，应单独修订该已接受合同并验证成功、失败、Cache Hit 身份、Windows Debug PDB 配对及跨文件系统情况。

## 归档与负控制

每条命令保留 argv、cwd、显式环境、独立截止、退出/超时、stdout/stderr 原文件和 SHA；POSIX 非 UTF-8 argv 另保留精确十六进制数组。原始输入、分配包装 C、两个前端 C、普通与缓存每阶段二进制、Windows Debug PDB、文件 I/O 产物、后端/子进程 CPU 见证、进程树退出证据和输出稳定性观察均进入产物目录。

reader 重建固定命令顺序和期望，从文件重算所有身份并核对 `command.json`；不信任汇总 `passed`。归档重放再逐成员核对全文件清单和字节。focused tests 覆盖重算输出哈希后篡改 stdout、删除原始 command、伪造写失败预条件、替换只读 fixture、改变冻结 SHA、错误退出和 sanitizer 伪装。Linux 另有真实非 UTF-8 process comm 控制，避免 `/proc` 观察被截断的多字节进程名破坏。
