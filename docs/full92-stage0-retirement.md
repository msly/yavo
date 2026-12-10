# 冻结 Rust 参考的退役顺序

阶段 B 第 33 批沿用实时 stage0 对照为 Full 建立基线。以下是决定 35 的迁移顺序。

| 顺序 | 实现变更 | 通过条件 |
| --- | --- | --- |
| 1. 原生 Full 使用冻结预期 | 将完整夹具、七个自举应用、独立应用、入门指南、标准错误及 SHA-256 向量接到自举编译器。让下游回执读取器接受经过完整校验的 frozen Full。独立 P0 检查改用自举前端导出 C，Linux 继续用外部 GCC 在生成的程序和编译器上实跑 ASan/UBSan。 | 三平台在没有 Rust 工具与预编译 stage0 的环境中，通过当期全部语义夹具并复现 C 与二进制固定点。应用保留自举阶段、两种构建模式、独立重建和原始输入输出。插桩保留释放后访问与有符号整数溢出负对照。 |
| 2. 实时差分改为手动触发 | 把共享夹具和原稿的双编译器比较、Rust 的阻塞分析器、两个已知 C 后端差异、Cargo 集成测试转入独立工作流。 | 同一提交的原生 Core 与 Full 均在三平台完成。独立差分能按请求从固定提交构建 Rust 参考，并报告源码、工具和结果身份。 |
| 3. 历史实现移出主线 | 归档 `compiler/src` 和 Rust 专用工程、测试。逐项迁移对 Yavo 行为仍有独占覆盖的用例，保留主线仍在读取的共享数据。 | 在没有 `compiler/src` 的完整检出执行 Core 和 Full。从历史提交独立重建并运行参考。共享的运行时头、工具链锁和冻结原稿保留稳定路径。 |

第 33 批 Full 基线的 881 项运行和 73 项 panic 用例逐件比对 stage1 两次导出以及 stage2 导出的 C，在夹具规定的目录和环境运行 Debug、Release 共 1,908 次。普通运行比对退出码及两路输出，panic 比对退出码、标准输出和错误类别。其余 1,268 项核对诊断及拒绝输出时的两种文件状态，即不创建新文件、保全已有文件。两代自举编译器的前端检查须一致。

标准错误和 SHA-256 专项各使用 stage0、stage1、stage2 三个前端，每个前端各生成 Debug 和 Release 产物。七个自举应用使用另一组对照。`test-summary` 用 stage1 对比 stage0，其余六个用 stage2 对比 stage0。其中 `csv-check` 和 `dep-index` 还单列带退出清理检查的 Release 产物。迁移后须保留这些应用的退出清理正负对照和独立 Release 重建。[自举应用入口](../selfhost/bootstrap.py) · [标准错误专项](../tools/ci/selfhost_errors.py) · [SHA-256 专项](../tools/ci/selfhost_digest.py)

## 第 34 批已迁移的检查

入门指南的 12 项冻结预期现在由原生 Core 和 Full 的 stage1、stage2 分别执行。第 33 批自举编译器只通过 11 项。在 `rhs_borrow` 中，赋值右侧先从 `text` 取得视图，下标表达式再尝试可变借用同一变量。第 34 批在计算下标时保留右侧的借用，等下标检查通过才把借用记入目标容器。首错由 `8:17 E0403` 改为参考实现的 `8:18 E0102`。修改已预留的容器仍报 `E0403`。[冻结指南用例](../tools/ci/agent-doc-cases.json) · [19 项回归](../selfhost/tests/rhs93)

三台原生 Core 在检出时省去 `compiler/src`，在验收前后检查该目录、Rust 工具及 stage0 二进制。构建目标、运行目标两份合同在原生作业继续逐项校验冻结清单和行为夹具。独立 Rust 参考作业和实时 Full 从清单指定的两次 Git 提交读取历史源码，校验三条 SHA-256 记录。第 33 批的两个合同在同样省去源码时均因文件缺失退出 1。[历史字节校验](../tools/ci/target_reference_inputs.py) · [构建目标合同](../selfhost/tests/buildtarget84/freeze.json) · [运行目标合同](../selfhost/tests/runtarget85/freeze.json)

## 第 35 批已迁移的完整语义夹具

`bootstrap.py --tier full-fixtures` 从 C 种子重建编译器，以仓库中的冻结预期判定全部 2,241 个用例。两代编译器核对同一输入；三个带源码前缀的用例另行验证拼接字节。验收同时绑定测试目录的 187 份非入口 Yavo 源文件，包括与用例同目录的被导入模块。

960 个可执行用例分别验证三份生成 C 的字节和两种构建模式的运行结果。1,281 个拒绝或暂不支持用例逐阶段复核诊断，并对新输出、已有输出分别执行一次导出，共 5,124 次。通用读取器复验命令日志、产物和完整清单后，才能向入门指南等下游交付 stage1、stage2。Linux、Windows 和 macOS 均通过 2,241/2,241 条及 14/14 项辅助检查。[三平台交付回执](../compiler/validation/fullfixtures94-delivery-2026-12-08.json) · [分层与复跑命令](validation-tiers.md)

## 第 36 批已迁移的七个自举应用

七个应用现在共用完整冻结语义验收过的编译器。stage1 构建 `test-summary`，stage2 构建其余六个应用。每个平台按清单复验适用场景的输入、退出码、两路输出、编译阶段和真实产物。三个命令行应用的 324 个场景额外绑定第 33 批实时 Full 的 stderr 哈希，每个哈希均由该平台的参考和候选产物共同验证。[应用验收命令](validation-tiers.md) · [历史 Full](../compiler/validation/full92-delivery-2026-12-07.json)

`csv-check`、`dep-index` 各保留两个独立 Release 构建以及使用退出清理检查的第三个场景产物。清理探针分别实测正常清理后的退出码 2 和故意遗漏清理后的退出码 102。常规 Debug、Release 和带清理检查的 Release 分别执行每个适用场景。[清理对照与重建复验](../selfhost/csv_frozen_application.py)

## 第 37 批已迁移的独立 test-summary 交付门

`tools/ci/test_summary.py --bootstrap-output` 仅接受完整冻结语义验收过的 stage1，并要求省去 Rust 源树和 stage0 二进制。三个独立 CLI 构建使用隔离的源码副本和四种空缓存/临时目录；Release A/B 的生成 C 和二进制逐字节相同。Debug、Release A 和额外退出清理产物逐例比较冻结 stdout、stderr 字节哈希、退出码及输入不变性。保留 exit 2/102 两项控制，额外复核每次真实命令和 tar 的成员清单、原名及内容字节。原显式 `--compiler` 路径保留作历史参考，不能替代正式的无 Rust 资格。三平台 Seed 作业执行此门，里程碑 Full 不再在 Native 作业重复运行旧独立门。三平台 [CI 48218273069](https://github.com/msly/yavo/actions/runs/48218273069) 全绿，各 213/213 次执行及独立构建和清理通过，三个 CLI 归档及绑定环境证明复核通过。[正式交付](../compiler/validation/fullsummary96-delivery-2026-12-09.json)。[阶段性回执](../compiler/validation/fullsummary96-preflight-2026-12-09.json)

## 第 38 批已迁移的 SHA-256 专项

`tools/ci/selfhost_digest.py` 默认要求完整 `full-fixtures` 回执、源树和 PATH 均无 Rust、实际 stage1/stage2 身份一致，拒绝普通 Core 或缺项的回执。46 个冻结向量及输入配方不变，独立 hashlib 重算并重建输入 fixture。两代编译器各生成 Debug/Release 产物，启用 YV_ALLOC_CHECK，共 184 次。复核 11 条实际命令的编译器、参数、环境、源码和两路输出、实际 C/二进制的身份以及私有缓存清理。环境证明绑定底层向量回执和正式回执，Seed 归档独立保留。历史 `--live-reference` 仍运行 stage0 加两个自举前端，共 276 次；标准错误门的共享实时生产者接口不变。Linux 直接向量和回执复核通过；随后三平台正式 CI 各 184/184，三个专项归档和环境证明复核通过。[正式交付](../compiler/validation/fulldigest97-delivery-2026-12-09.json)。[实现](../tools/ci/selfhost_digest.py) · [阶段性回执](../compiler/validation/fulldigest97-preflight-2026-12-09.json) · [CI](https://github.com/msly/yavo/actions/runs/48241280010)

## 第 39 批已迁移的标准错误专项

`tools/ci/selfhost_errors.py` 默认使用完整冻结语义验收的 stage1、stage2，拒绝不完整的 bootstrap 和无独立 GCC 插桩的 Linux 正式资格。48 个原始 I/O 场景冻结不变；Linux/macOS 原生四产物各 192 次，Windows 原 46 项和 4 项原生 UTF-16/管道补充共 200 次。Linux 独立 GCC 对两代生成的 C 各跑 48 项 ASan/UBSan（96 次），保留清洁、use-after-free 和有符号溢出控制、分配退出探针；不声称 LSan、TSan 或非 Linux 插桩。回执复核实际命令、stdin/stdout/stderr、输入和最终目录、编译器/产物/控制身份及 tar 文件名和字节，环境证明绑定复核结果。历史 `--live-reference` 保留旧三前端模式，显式 `--selfhost-preflight` 不具正式资格。Linux 本机 192/192 原生预验收通过；随后正式三平台原生合计 584/584，Linux 独立 GCC 插桩 96/96，三个归档及环境证明复核通过。[正式交付](../compiler/validation/fullerrors98-delivery-2026-12-09.json)。[实现](../tools/ci/selfhost_errors.py) · [阶段性回执](../compiler/validation/fullerrors98-preflight-2026-12-09.json) · [CI](https://github.com/msly/yavo/actions/runs/48250360898)

## 第 40 批 P0 独立插桩（专项通过，普通驱动回归待修复）

`tools/sanitizers/selfhost_p0.py` 在独立 Linux runner 上省去 Rust 源树，检查 Rust/stage0 缺席，从当前 C 种子和锁定 Zig 冷建 S0/S1/S2，重查实际 C/二进制固定点、模块副本、种子命令和工具链身份，再用 S2 导出 P0 全量 50 run/15 panic。旧 `export.pl` 和 `run.py sanitize` 仅保留历史 Rust 对照用途。独立 GCC runner 及其原有判据不变，复核 65 个输入、C、命令、输出、实际产物、能力探针和 P0 覆盖；原 p0.rs 作为历史冻结的执行协议数据，不编译 Rust。

P0 原生预跑暴露 index/slice 的 panic 源位置差异，三项类别和退出正确而列号偏右一列。仅将运行时位置指向接收者表达式起点，诊断 token 不变；原稿和冻结预期未修改。修正版 Zig 原生 65/65；新种子冷建、65 份导出和 3,105 个输入复核通过。622 份原稿分类不变；394 份接受项中 203 份 C 字节不变、191 份只有运行时位置参数变化。正式 Linux 独立 GCC 插桩已通过 65/65，原生 CI 在旧驱动 C 哈希合同处失败；第 41 批补齐精确的位置迁移并重新验收。[实施](../tools/sanitizers/selfhost_p0.py) · [阶段性回执](../compiler/validation/p0sanitize99-preflight-2026-12-09.json) · [CI](https://github.com/msly/yavo/actions/runs/48294163355)

## 剩余迁移

第 41 批修复历史 driver49 C 合同：保留原 POSIX/Windows C 字节及 SHA-256，只从原源码独立推导 3 处运行时位置参数变化。原 C 导出及真实程序输出要求保留。

第 41 批实现两份应用所需的显式本地同输出 memo。`YAVO_CACHE_DIR` 必须是调用方的私有现有目录；原样重建必须校验原二进制及 Windows Debug PDB，真实命中才跳过后端。持久 C 导出继续独占创建，三个阶段使用三个不同 C 路径。默认无缓存、显式目标和 run 的合同不变。保留实际 miss/hit/miss 轨迹、未替换二进制的文件身份、每阶段程序 help 输出及独立后端调用见证。[实现与边界](../selfhost/README.md) · [正式验收入口](../tools/ci/selfhost_cache.py)。

这个 memo 仅覆盖单机、私有缓存及稳定后端/SDK、单输出写入者，不包含旧 Rust 的可迁移二进制存储和 PCH。外部依赖改变应更新 `YAVO_CACHE_CONTEXT` 或禁用缓存。后续第42批迁移 CSV/依赖索引完整独立 CLI、双前端插桩和归档合同，正式整轮资格在第44批收齐。

### 第 42 批 data101：独立数据 CLI（正式整轮资格见第44批）

CSV 与依赖索引的完整独立 CLI、缓存合同、双前端 GCC 插桩和归档复核已迁入无 Rust 的 Seed full-applications。正式入口要求完整冻结语义回执，使用 stage2 构建 Debug 和两份独立 Release；原始139/113个冻结场景和历史 stderr 字节哈希不改动。Linux GCC 分别编译 stage1/stage2 生成的 C，比较同一场景的所有产物输出。保留旧显式 stage0 入口作为历史参考。本机预验收完成414/336次原生执行、各6次缓存构建及归档复核，当时未执行 GCC。为保留尚未结束的第41批 CI，本批先推独立分支；该历史预验收范围不改写。三平台独立数据 CLI 和 Linux 500次插桩随后在第44批 Source-free Full 整轮通过。[预验收记录](../compiler/validation/data101-preflight-2026-12-09.json) · [独立复核器](../tools/ci/csv_receipt.py) · [正式交付](../compiler/validation/full103-delivery-2026-12-10.json)

`compiler/tests` 中的 120 份 `.yv` 文件有 119 份属于冻结的 622 份原稿，另一份 `p0/errors_expression_loans.yv` 是 P0 借用诊断用例。`compiler/runtime/yavo_rt.h` 与 `compiler/toolchain.lock` 仍参与种子构建。归档按实际消费者逐项拆分。[原稿与额外对照](../compiler/validation/full92-delivery-2026-12-07.json)


### 第 43 批 system102：系统运行时及完整编译器插桩（修复后的正式资格见第44批）

系统专项默认使用完整冻结语义的 stage1、stage2，分别导出原有七个系统用例的 C，要求与完整语义回执内的 stage2 C 逐字节一致。保留直接 C 运行时探针、原有 102 项进程调用计数、三个 ASan/UBSan 能力对照及 14 项系统接口执行，不再读取 stage0。完整候选程序插桩和实际 stage2 编译器插桩同样改为默认拒绝实时 Rust 和普通 Core 回执。保留全部 960 个可执行夹具、lexer 单测、2,241 项编译器检查、960 项导出、8 项压力测试、186 项结构化诊断执行及自编译固定点。两项新增独立复核器与环境证明绑定命令、产物、输入输出、完整库存及归档 SHA-256。

本机使用锁定 Zig 执行直接运行时探针及两代编译器 14 项系统用例，15/15，七对 C 字节一致。GCC 不在本机 PATH，未执行外部 ASan/UBSan；本机证据标记 preliminary。第 43 批保留既有 batch 60 五批周期 Full 及 Rust 差分，不提前切换 Full 或移除 Rust 源码。累计第 42/43 批使用专用分支 CI，避免取消第 41 批最后一个 Windows 作业。系统/编译器插桩仅在 Full 或其专用合同发生变化时升级到完整冻结语义验收，普通无关 Core 不追加重门。[预验收记录](../compiler/validation/system102-preflight-2026-12-09.json)

第41批最终 CI 48300084453 已完成（11成功、3策略跳过），三平台同输出缓存、环境证明与归档上传均成功。第43批收尾时仅核对 Actions 作业、步骤及归档元数据；第44批另完成下述实下载复核。[当时的收尾记录](../compiler/validation/cache100-ci-2026-12-09.json)。第42/43批累计 [CI 48311435399](https://github.com/msly/yavo/actions/runs/48311435399) 的生产提交为 e8bb559，其失败及修正见下节。

### 第 44 批 full103：正式 Full 编排切换（三平台通过）

正式 Full 复用现有 source-free 完整语义作业，接入原 Native 的五组原稿、两个析构时点观察器、十二个普通 CLI 门、原稿扫描及指标记录。Core 在同一提交独立执行并保持选例资格；显式附加 Core 参数不会满足 Full。完整 Cargo Debug/Release、阻塞分析、stage0 文档对照和实时 Full 迁入独立 Rust reference，原测试范围、平台边界和原始证据仍保留。第 61 周期批显式声明 milestone，不能手动降级。

累计第 42/43 批 CI 48311435399 的三平台 Native、macOS/Windows Seed、独立 P0 通过，Linux Seed 在插桩重放步骤失败，Agent 准备门也失败，整轮不能记为通过。插桩诊断会复制编译器到带空格和 Unicode 的隔离路径；reader 修正为校验副本的真实身份和执行路径，并逐项重放 186 条诊断命令与冻结输出。Agent 准备门改为从原 94 项 SHA 重建隔离实验包，旧 `agent_docs.py` 从历史提交 073003d 的原始字节归档恢复；不刷新原清单、不启动受试者。

Rust 源码仍在主线。运行时并发 I/O、EINTR/部分写、arena 线程标识、跨目标产物与故障注入等 Cargo 独占行为仍需逐项清点迁移，不能因文件扩展名为 `.rs` 直接移除。

第 44 批另已实下载复核上一轮归档。第 41 批三个缓存 ZIP 与官方摘要匹配，重核 72 构建、72 smoke、96 后端控制及 246 份原始命令；历史 stat 数值和冷/命中 PDB 原字节未单独保存，范围如实限定。[缓存归档审计](../compiler/validation/cache100-archive-audit-2026-12-10.json)。第 42 批六个独立数据 CLI 包共重核 11,851 文件、2,896 原始命令、2,232 原生和 500 次 Linux 插桩，Windows PDB 与实际 stat 快照已核验；Linux 后续门失败不改变该数据专项的已执行结果，也不使整轮变绿。[数据 CLI 审计](../compiler/validation/data101-archive-audit-2026-12-10.json)。第 43 批两个插桩包重核 18,754 文件，186 条诊断按冻结 oracle 重新判定；实际错误确认为错误绑定原编译器路径，旧 reader 的失败回执保留。[插桩归档审计](../compiler/validation/system102-archive-audit-2026-12-10.json)。上述专项包未另含完整 bootstrap 原始载荷，审计仅核对其跨回执 SHA 绑定。

本机隔离容器已完成第44批修复后的外部GCC验收：2241/2241完整语义、14/14辅助检查；系统15/15及三控制、全生成程序961/961及三控制；实际编译器2241检查、960导出、8压力、186诊断和C固定点全部通过。两个tar独立重放及最终无Rust环境证明通过。该记录分别绑定bootstrap基线与三个修复工具的精确SHA，与正式CI身份分列。[完整本机证据](../compiler/validation/full103-local-sourcefree-2026-12-10.json)。

实施提交 `415faae` 的 [CI 48527428018](https://github.com/msly/yavo/actions/runs/48527428018) 已正式完成：13项成功，唯一跳过是未触发的隔离性能资格。三平台 Native Core、Source-free Full、Rust reference 各3/3通过；产品 Full 的完整语义、应用、12普通CLI、原稿、析构观察器及Linux插桩均不调用Rust参考。每个平台完整语义2241/2241、辅助14/14，前后环境检查均通过。官方37份归档元数据与实际下载的载荷审计范围在[交付索引](../compiler/validation/full103-delivery-2026-12-10.json)分别登记。

下一批按[具体覆盖清单](full103-reference-coverage.md)迁移运行时并发I/O、故障注入和Arena专门判据，随后补齐[原始目标工作负载矩阵](full103-target-coverage.md)及执行器协议。独立Rust参考保持自动运行，待必要覆盖逐项闭环后再手动化、归档Rust工程与源码。
