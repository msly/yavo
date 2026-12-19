# 自举验收分层（第 52 批起）

当前执行策略更新于 2026-12-19；[本轮测试维护记录](ci-maintenance-2026-12-19.md)说明实际耗时、同次自举去重与依赖选择修复。下文注明批号的数字保留其历史口径。

## 日常开发：先走离线快检

在仓库根目录执行，需 Git 历史和 Python 3.11+ 标准库；不安装工具链，不触发、取消或等待 CI。

```sh
python3 tools/ci/dev.py
# 可选：用已信任的本机二进制检查所选用例，输出机器可读结果。
python3 tools/ci/dev.py --compiler build/seed/yavo --json
# 比对本次拟推送的基线；也可用 --requested full 预览完整门，不启动它。
python3 tools/ci/dev.py --base origin/main
# 资源有限或需复现串行路径时，指定单个任务（可选 1、2、3）。
python3 tools/ci/dev.py --jobs 1
```

Linux 宿主没有 Python，但已安装 Docker、Git 且有本地镜像 `python:3.11-bookworm` 时，可用 `sh tools/ci/dev-docker.sh`。它禁用网络、不拉镜像，以当前 UID 只读挂载工作树和 Git 公共目录。可用 `YAVO_DEV_COMPILER=build/seed/yavo sh tools/ci/dev-docker.sh --json` 指定已有的、可信任的 Linux 编译器；路径相对仓库根目录。只在受信任的项目和镜像下使用。

快检默认从策略基线比较提交、索引、工作树和未忽略的新文件，保留改名两端；指定 `--base` 后，同一个基线同时用于变更路由和 Core 选例。CI 的 PR 使用目标分支基线，push 使用推送前提交；无事件基线时使用策略文件中的回退基线。用 Git 原有路径规则估算额外专项，保留语义骨架，并沿普通模块和标准库导入关系纳入受影响用例。无法解析基线、检查命令失败或种子不再匹配都会非零退出。改编译器后遇到种子过期，按种子更新流程另行重建，快检不会写入种子。

Linux 默认并发运行最多 3 个独立检查脚本，其他系统默认串行。报告按原顺序列出已通过的检查，遇到失败返回该顺序下首个错误；已并发启动的其他检查可能仍需结束。每项超时仍为 45 秒。`--jobs` 不改变 Git 路由、选例和编译器调用顺序。

默认检查差异、变更 Python 语法、种子哈希、夹具清单、选例、路由与环境控制。加 `--compiler` 仅用指定二进制执行 `check`，按现有诊断规则比对；SHA-256 只标识本次用到的文件，**不证明二进制来自当前工作树**。不构建、不运行样例，也不证明固定点或跨平台通过。`ci_qualified` 恒为 false；`required_evidence` 表示快检未提供的正式验收项，不查询远端状态，不能据此跳过原有 CI。普通文档过滤、事件基线与发布标签以实际工作流为准。

阶段 B 第 45 批起，三平台 Native Core 与 Source-free Full 都从已提交的 C 种子和锁定 Zig 构建；Rust 编译器源码、Cargo 文件和旧 Rust 驱动已从生产检出移除。默认 `--tier full` 执行完整冻结语义和七个应用；CI 另接独立 CLI、129 规格包、原始集成合同、运行时/执行器/文件系统/目标/分配与插桩归档。Rust 全 Cargo 与实时差分只在独立 `rust-reference.yml` 的 `workflow_dispatch` 中执行，使用固定历史提交。每个正式门绑定同次 Full 的两代编译器、实际输入、命令、流和产物；开发预验收单独标记。[本批资格状态](rust-retirement104.md) · [验证策略](../tools/ci/validation-policy.json)。

| 层级 | 触发 | 必跑项目 | 不计作本层通过的项目 |
| --- | --- | --- | --- |
| Core | 每批、本机及 Linux/Windows/macOS 原生 CI | C 种子构建 stage1→2→3，两代 C 与二进制固定点，lexer，核心及新增、变更用例，stage1 和 stage2 各跑入门指南 12 项，622 份原稿的冻结分类，输入完整性，自编译耗时、RSS 及产物大小 | 六产物应用矩阵、独立 sanitizer、全量 Rust、归档成员审计 |
| full-fixtures | 三平台 Seed 作业在里程碑 Full、手动选择或完整语义验收代码变更时加跑 | 无 Rust 的完整语义清单、两代拒绝导出保护、原始命令与产物复验、两代入门指南、SHA-256 四产物、标准错误四产物及 Linux 专项插桩 | 应用矩阵、其他独立插桩、实时 Rust 差分 |
| full-applications | 三平台 Seed 作业在里程碑 Full、手动选择或自举应用验收输入和代码变更时加跑 | 完整冻结语义清单、七个应用；test-summary / CSV / 依赖索引完整独立 CLI、隔离重建、退出清理、缓存与归档；Linux 数据 CLI 双前端 GCC 插桩 | P0、系统/全编译器插桩、实时差分 |
| Full | 每周一 04:17（Asia/Shanghai）；历史批次计数逢五；版本 tag；手动 `tier=full`；策略中 `milestone=true` | 无 Rust 的完整语义与固定点、七个应用和三个独立 CLI、两代自举前端/构建模式、SHA-256/标准错误、原稿与析构观察器、完整诊断/驱动门、独立 GCC 插桩与归档；同提交 Core 单独运行 | Linux 之外不声称 ASan/UBSan；Rust reference 仅手动触发，使用单独固定历史检出，不计入产品 Full |

手动 `core` 不能覆盖定期运行、批次周期、tag 或 milestone 的 Full 要求。所有权模型、析构/借用、ABI、运行时或 C 后端的大改在合入前将 `milestone` 置为 true。普通语法扩展不自动升级。`baseline_commit` 是无事件基线时的回退值，普通 PR/push 不再从固定旧提交累计选例。`batch` 保留旧阶段的周期计数；定期 Full 不依赖它继续手动增长。Full 失败时修复后重跑，或记录尚未解决的阻塞。

阶段 B 第 50 批曾将策略计数推进到 63，以 [主线 #139](https://github.com/msly/yavo/actions/runs/49095765809) 已通过的 `fc5f7d8` 为选例基线。当前仍保留三平台 Seed 和 Native Core，修改验收入口按路径加跑专项；额外增加独立的每周 Full，避免固定批次计数长期不动时缺少周期覆盖。

Core 的 `verify` 和 `fix` 显式使用 `--coalesce-identical-producers`：同次合格自举的 stage1/stage2 在原路径上的字节完全相同才执行一次；不同则仍执行两次。新 `/2` 回执分别记录实际执行者、全部原始来源和等价映射，运行前后重验。没有把未执行的角色记作一次新执行。Full 保持原 `/1` 双角色执行与原始证据复验，拒绝精简回执；其他 CLI 门本批不去重。

`bootstrap.py` 默认 Core。`core_cases.py` 保留明确的语义骨架，并从 Git 基线比较 manifest、夹具和模块源码，把新增或改变预期的用例自动加入；未入选项目记为“不在本层”，不伪装通过。Full 使用全清单，保留既有重型入口。固定点的字节比较和最小来源标识成本很低，Core 仍保留；延后的是专门的 SHA256 场景矩阵与逐归档成员审计。

```sh
python3 tools/seed/seed.py install-zig
python3 selfhost/bootstrap.py --tier core
python3 tools/ci/agent_docs.py --bootstrap-output compiler/target/ci/selfhost
python3 tools/ci/subset_core.py --bootstrap-output compiler/target/ci/selfhost
python3 tools/ci/selfhost_metrics.py --bootstrap-output compiler/target/ci/selfhost
# 有 Rust 参考编译器时可复核相同 Core 用例；Windows 在路径末加 .exe。
python3 selfhost/bootstrap.py --tier core --live-reference --stage0 historical/compiler/target/release/yavo --output compiler/target/ci/live-core
python3 tools/ci/subset_core.py --bootstrap-output compiler/target/ci/live-core
# 完整无 Rust 语义加七应用及原始回执复核。
python3 selfhost/bootstrap.py --tier full
# 独立语义入口；后续专项沿用同一 bootstrap 回执。
python3 selfhost/bootstrap.py --tier full-fixtures
python3 tools/ci/full_fixture_receipt.py --bootstrap-output compiler/target/ci/selfhost
# 历史实时 Full 只在独立参考环境执行，明确指定 Rust 产物。
python3 selfhost/bootstrap.py --tier full --live-reference --stage0 historical/compiler/target/release/yavo --output compiler/target/ci/live-full
```

Full 作业执行完整应用矩阵、独立 sanitizer 和打包。阶段 B 按决定 33 记录交付、覆盖变化、失败及修正。原始回执由 CI 归档，`compiler/validation/` 中的交付索引绑定运行编号、平台结果和归档哈希。旧阶段的 [SH-3 台账](../compiler/validation/sh3-progress.json) 可用于历史复核。

`bootstrap.py --tier full` 没有隐式 stage0 路径；显式历史比较必须同时给出 `--live-reference --stage0 PATH`。CI 的 Source-free Full 使用 `full-fixtures` 串接全部专项；完整命令和归档路径见 `.github/workflows/ci.yml`。Source-free Full 与历史参考 Full 当前预算均为 240 分钟，Core 为 90 分钟。Full 每处理 25 条夹具保存中间回执，失败和阶段边界立即保存；每次重试使用独立 attempt 目录，原始命令不会被下一次覆盖。


第 40 批保留独立 Linux P0 ASan/UBSan 作业，改用当前 C 种子、锁定 Zig 的 S2 导出器；Full、显式 P0 资格或 P0 门/夹具相关变更触发该作业，普通批次策略不变。源树隔离检出中执行 `python3 tools/sanitizers/selfhost_p0.py`，无 GCC 时 `--export-only` 只产生预验收。原 50 run/15 panic、stdin DEVNULL、compiler 目录 cwd、独立 GCC 三项能力控制及精确 panic 位置保留。原始 P0 合同和插桩 runner 不变。CI 48294163355 独立 Linux 专项 65/65，归档已复核；同轮普通原生驱动失败，不构成整体绿灯。

## 阶段 B 第 35 批的完整语义夹具

`full-fixtures` 用已提交的 C 种子和锁定 Zig 跑 `selfhost/tests/cases.json` 的整个清单。在锁定 Zig 已安装的检出中执行：

```sh
python3 selfhost/bootstrap.py --tier full-fixtures --output compiler/target/ci/full-fixtures
python3 tools/ci/full_fixture_receipt.py --bootstrap-output compiler/target/ci/full-fixtures
python3 tools/ci/agent_docs.py --bootstrap-output compiler/target/ci/full-fixtures
```

第 35 批的 887 项正常运行、73 项 panic 共生成 2,880 份 C。每项比较 stage1 的两次导出和 stage2 的导出，用逐字节一致的 C 构建 Debug、Release 各运行一次。1,281 个拒绝或暂不支持用例在两代编译器上分别检查首个诊断、禁止新建输出和保全已有文件。回执读取器核对清单身份和完整性，并从原始命令、两路输出、生成文件、可执行文件及剩余哨兵重新判定结果。完整验收才写出 `full-fixtures-verification.json` 的通过状态。[回执读取器](../tools/ci/full_fixture_receipt.py)

CI 在三台 Seed runner 上检查全部退役源码路径确实不存在，并在测试前后检查 Rust 工具与 stage0 二进制。里程碑 Full、手动选择 `full-fixtures`，或 PR / push 修改完整语义测试入口、回执读取器及相关 CI 配置时运行本档。普通功能批沿用 Core 的选例规则。手动 `full-fixtures` 同时运行日常 Native Core。周期、tag 或里程碑要求生产 Full；历史实时 Rust Full 只在独立工作流手动运行。[CI 条件](../tools/ci/validation_plan.py)

Linux 可向 `python3 tools/ci/selfhost_sanitize.py --bootstrap-output compiler/target/ci/full-fixtures` 提供同一回执，用外部 GCC 对候选程序和实际 stage2 编译器运行 ASan/UBSan。第40批 P0 独立插桩、第39批标准错误均已完成专项资格。第42批 CSV 与依赖索引独立交付及双前端 GCC 插桩，在第44批同提交三平台 Source-free Full 中正式通过。[自举插桩入口](../tools/ci/selfhost_sanitize.py) · [完整交付](../compiler/validation/full103-delivery-2026-12-10.json)


第 38 批将 SHA-256 专项放入同一三平台 Seed 作业。可在源树隔离检出中执行：

```sh
python3 tools/ci/selfhost_digest.py --bootstrap-output compiler/target/ci/full-fixtures
```

默认仅接受完整冻结语义回执，保留 stage1/stage2、Debug/Release、YV_ALLOC_CHECK 及 46 个独立 hashlib 向量（184 次）。实际命令、输出和产物均复核，环境回执绑定两层 SHA-256 资格回执。显式 `--live-reference` 保留原三前端 276 次对照。三平台正式 CI 各 184/184，三个专项归档和环境证明已复核。[正式交付](../compiler/validation/fulldigest97-delivery-2026-12-09.json)。


第 39 批将标准错误专项迁入同一 source-free Seed 作业：

```sh
python3 tools/ci/selfhost_errors.py --bootstrap-output compiler/target/ci/full-fixtures --sanitizers required
python3 tools/ci/package_test_summary.py --input compiler/target/ci/selfhost-errors --output compiler/target/ci/selfhost-errors.tar.gz --prefix selfhost-errors
python3 tools/ci/selfhost_errors_receipt.py --bootstrap-output compiler/target/ci/full-fixtures
```

Linux 正式验收强制独立 GCC 插桩；macOS/Windows 使用 `--sanitizers off`。两代编译器 Debug/Release 原生矩阵分别为 Linux/macOS 192 次、Windows 200 次（含16次 Windows 补充），Linux 再执行96次 ASan/UBSan。复核原始命令、输入输出、产物和归档，绑定到无 Rust 环境证明。保留显式 `--live-reference`，三平台正式原生 584/584、Linux 插桩 96/96，三个专项归档和环境证明已复核。[正式交付](../compiler/validation/fullerrors98-delivery-2026-12-09.json)。


阶段 B 第 41 批把本地同输出缓存合同接入三平台 source-free full-applications：
`python3 tools/ci/selfhost_cache.py --bootstrap-output compiler/target/ci/full-fixtures`。
两代编译器分别对 csv-check、dep-index 的 Debug/Release 运行冷建、原样重建和注释编辑，共 24 次调用；另各执行 16 项独立后端见证及文件保护控制。
持久 C 路径分别独占创建，原样重建要求二进制字节和文件身份保持，真实程序输出必须符合原冻结 help 合同。
本档的 memo 不含 PCH 或跨路径二进制恢复。第41批三平台缓存与 Windows Debug PDB 正式资格已通过；第44批追加实下载[历史缓存归档核验](../compiler/validation/cache100-archive-audit-2026-12-10.json)。CSV/dep-index 完整独立交付在第44批三平台 Source-free Full 正式通过；第42/43批旧累计 CI 的失败记录另行保留。

## 阶段 B 第 36 批的七个自举应用

使用上节 `full-fixtures` 的输出执行下面两条命令。应用入口复验完整语义回执及真实编译器。普通 Core 的选例回执无法用于这项验收。

```sh
python3 tools/ci/full_applications.py --bootstrap-output compiler/target/ci/full-fixtures --output compiler/target/ci/full-applications
python3 tools/ci/full_application_receipt.py --bootstrap-output compiler/target/ci/full-fixtures --application-output compiler/target/ci/full-applications
```

`test-summary` 由 stage1 生成，单位转换、文本差异、滑动中位数、原子账本、CSV 校验和依赖索引由 stage2 生成。各应用按冻结场景在 Debug 和 Release 下比较输入、退出码、两路输出与文件状态。CSV 和依赖索引各自从两份源文件副本、两个空缓存重建 Release，比较 C 和可执行文件的字节，并以额外的退出清理产物实跑所有适用场景。三个命令行应用还逐例核对上次实时 Full 留下的完整 stderr 哈希。[应用入口](../tools/ci/full_applications.py) · [独立复核](../tools/ci/full_application_receipt.py)

第 37 批将独立 test-summary 正式 CLI 验收接入同一 Seed 作业：

```sh
python3 tools/ci/test_summary.py --bootstrap-output compiler/target/ci/full-fixtures
python3 tools/ci/package_test_summary.py
python3 tools/ci/test_summary_receipt.py --bootstrap-output compiler/target/ci/full-fixtures
```

需在无 Rust 工具和 `compiler/src` 的检出执行。默认读取 `compiler/target/ci/selfhost`；上述命令示例沿用本节的独立输出路径。三个正式 CLI 构建分别建立源码副本和四个空目录；两次 Release 逐字节一致，Debug、Release A 及独立退出清理产物执行全部适用场景。归档校验逐成员比对原始字节，包括 POSIX 的控制字符文件名。环境回执绑定上游 bootstrap、CLI 回执、归档和复核证明。显式 `--compiler` 保留旧参考路径。三平台正式资格已通过，三个独立归档及环境证明已复核。[交付回执](../compiler/validation/fullsummary96-delivery-2026-12-09.json)。[实现](../tools/ci/test_summary.py) · [独立复核](../tools/ci/test_summary_receipt.py)

CI 的 `full-applications` 选项同时运行所需的完整语义验收。变更选择器覆盖应用验收绑定的源码、运行时、工具链锁、原题规格和评分样例。推送或 PR 只改动已绑定的 Markdown 规格时也会触发。七个应用的证据单独归档，验收后的环境记录绑定语义回执、应用回执及双方复核结果的 SHA-256。里程碑 Full 继续运行实时对照。[CI 条件](../tools/ci/validation_plan.py)

## 资源口径

性能结论使用独立CI runner的测量，或已证明无其他负载且记录loadavg的本机测量。共享服务器未隔离的P50/RSS/后端时间只能作为诊断记录，排除出有效趋势；C/ELF大小及身份继续有效。第52/53批原始时间数据不改写，趋势索引将其移入unqualified_historical_measurement。本次配对复测与当前第54批观测分列；CI测量作业成功表示协议有效完成，≤200ms等目标是否达标另列。

`selfhost_metrics.py` 对同一固定源码运行一次预热、五次真正 stage2 `emit-c`，逐次记录 wall time 和 OS wait4 RSS，输出 P50/P95、峰值、C 大小与 compiler 大小；另测一次后端构建。前端、后端分别报告，不用前端时间冒充完整构建时间。Windows 无 wait4 时 RSS 留 null 并写原因。已有 OS/Zig 缓存不清空，明确标记非冷构建；编译器固定点使用的分配计数设置保持不变。

小程序 P50≤200 ms、Linux strip 后≤250 KB、运行时相对 C 几何平均≤1.5 继续由 `docs/plan.md` 定义。自编译指标与小程序门槛分列；PCH、冷/热缓存、Debug/Release 必须分别建表。

## 第52批执行耗时

同一仓库前后两次实际原生作业耗时如下，包含工具链准备、缓存与网络；用于观察验收负担，不是编译器性能对照。

| 平台 | 第51批 Full | 第52批 Core |
| --- | ---: | ---: |
| Linux x86_64 | 20分41秒 | 3分1秒 |
| Windows x86_64 | 81分30秒 | 8分36秒 |
| macOS arm64 | 20分31秒 | 3分48秒 |

原始job/step时间及精确提交见[第52批索引](../compiler/validation/batch52-direction-2026-11-28.json)。本批没有下载或逐成员审计ZIP；完整门在约定周期执行。

第53批修正RSS启动器污染：Full回执在单独短命进程读取，测量进程只接收路径与身份，避免JSON展开的历史高水位进入编译器子进程统计。使用直接编译器wait4，仍保留Python启动下限；Windows无wait4仍null。[该历史复测](../compiler/validation/batch53-metrics-correction-2026-11-28.json)证明了启动器污染及其修正，未证明宿主负载隔离，不再用作性能趋势基线。

第53批第三次CI的Windows全部执行、打包和上传步骤成功，总90分19秒导致90分钟job超时取消；完整上传归档已独立审计。自dca2d52起，Full原生job预算为120分钟，Core仍90分钟；触发规则和必跑范围保持本表定义。取消记录与修正后CI分别保留在本批索引。

该轮Windows前五项为bootstrap 37分58秒、csv-check 9分25秒、dep-index 9分22秒、Rust Debug/Release 6分29秒、test-summary 5分24秒，合计68分38秒，占90分19秒的76%。bootstrap与原生应用门确有同源stage0参考构建，但后者使用隔离源码快照、相对入口、空缓存并禁用PCH，当前不满足直接共享条件。后续先分析三项应用的参考构建契约能否统一；保留双前端、双模式、独立Release重建、exit-shim及缓存状态的区别。逐step时间尚未拆分构建与用例执行，不据此估计可节省分钟数。

## 阶段 B 第 33 批的原生作业用时

| 平台 | 修订后 Full（含 Rust 参考） | 恢复后的日常 Core（冻结预期） |
| --- | ---: | ---: |
| Linux x86-64 | 35 分 52 秒 | 17 分 08 秒 |
| macOS arm64 | 42 分 34 秒 | 11 分 56 秒 |
| Windows x86-64 | 153 分 55 秒 | 46 分 15 秒 |

用时取各原生作业的开始和结束时间，含工具链准备、测试、打包与上传。普通 Core 的独立 Rust 差分在其他 runner 上并行执行。[Full](https://github.com/msly/yavo/actions/runs/47757786664) · [Core](https://github.com/msly/yavo/actions/runs/47779505987)


## 阶段 B 第 42 批独立数据 CLI

正式执行以通过完整冻结语义验收的 bootstrap 输出目录为输入。Linux 使用 `--sanitizers required`；Windows/macOS 使用 `--sanitizers off`。分别运行 `tools/ci/csv_check.py`、`tools/ci/dep_check.py`，均传入 `--bootstrap-output`。随后以 `tools/ci/package_test_summary.py --input <output> --output <archive> --prefix csv-check|dep-index` 打包，执行 `tools/ci/csv_receipt.py --application <slug> --bootstrap-output <bootstrap> --output <output> --archive <archive>` 独立复核，最后将两份 `--data-cli <slug> <output> <archive>` 传入环境证明。各平台正式原生执行预期为 Linux/macOS 各 750、Windows 732；Linux 双前端 GCC 插桩预期 500 次。显式 `--selfhost-preflight STAGE1 STAGE2` 不构成正式资格。旧 `--compiler` 仅作为历史参考。

## 阶段 B 第 43 批独立系统与完整编译器插桩

Linux 在 source-free Seed full-fixtures 作业中执行 `tools/ci/system_sanitize.py --bootstrap-output compiler/target/ci/selfhost` 和 `tools/ci/selfhost_sanitize.py --bootstrap-output compiler/target/ci/selfhost`。分别打包 system-sanitize、selfhost-sanitizers 后运行对应 `*_receipt.py`，环境证明须接收两份 `--sanitizer-evidence GATE OUTPUT ARCHIVE`。默认拒绝实时 stage0；显式 `--live-reference` 保留历史调用，不具无 Rust 资格。Full 周期及系统/全量插桩输入改动触发重门，普通无关 Core 不触发。第44批 Linux 正式 GCC 资格通过：系统15项及三控制，生成程序961项及三控制，实际编译器2241检查、960导出、8压力、186诊断及C固定点；生产回执、两个归档的独立重放和最终环境证明全部成功。[正式归档核验](../compiler/validation/full103-linux-sanitizer-archive-2026-12-10.json)。

## 阶段 B 第 44 批：完整产品验收与历史参考分离

`seed` 作业在 Full 时显示为 Source-free Full，保留一份完整冻结 bootstrap，再执行原 Native 的 22 个补充步骤。五组历史原稿、两项 `live_blocks_at_output` 析构时点观察及全部十二个普通 CLI 门均保留；没有新增第三次完整语义自举。Native Core 独立运行，诊断入口只在显式 `--allow-core --core-alongside-full` 下接受 Full 策略下的附加 Core 回执，其资格始终是 Core，默认防降级检查保留。正式 Full 从不使用这两个开关。

Rust reference 在 Full 时保留旧 Native 的 Debug/Release Cargo、阻塞分析器、stage0 入门指南、显式 stage0 的完整自举及原稿校准，并上传原始命令/产物。Rust 环境变量限定在参考和历史性能作业。主线仍保留 Rust 源码；独立参考尚未改为手动触发。

第42/43批累计 CI 48311435399 保留失败结论：Linux Seed 的插桩证据重放与 Agent 实验准备未通过。第44批修复编译器副本路径绑定及冻结实验包的历史检查器来源，新增独立诊断重放和编排负对照。实施提交 `415faae` 的 [CI 48527428018](https://github.com/msly/yavo/actions/runs/48527428018) 已完成：13项成功，唯一跳过为策略未要求的隔离性能资格；三平台 Core、Source-free Full、Rust reference 各3/3通过。[正式交付与证据边界](../compiler/validation/full103-delivery-2026-12-10.json)。
