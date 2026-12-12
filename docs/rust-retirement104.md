# retire104：剩余 Rust 依赖退役

## 交付状态

### 第 47 批 · 2026-12-12

[CI 48954863314](https://github.com/msly/yavo/actions/runs/48954863314) 在实现 [`f396270`](https://github.com/msly/yavo/commit/f3962708583a66804d3e05dc5028990016021472) 上首次运行 **10/10 成功**。三平台 Native Core、Source-free Full 和 Linux 独立插桩均已通过。每个平台的 Full 环境证明均确认构建前后无 Rust 编译工具、stage0 二进制和生产编译器 Rust 源码。[正式交付索引](../compiler/validation/retire104-delivery-2026-12-12.json)

| 验收项 | Linux x86-64 | macOS arm64 | Windows x86-64 |
| --- | ---: | ---: | ---: |
| 冻结用例 | 2241/2241 | 2241/2241 | 2241/2241 |
| 自举与身份检查 | 14/14 | 14/14 | 14/14 |
| 八个退役合同门的原始命令 | 3,039 | 2,927 | 2,869 |
| verify / fix / allocations 用例组 | 42 / 84 / 124 | 40 / 84 / 124 | 40 / 80 / 124 |
| csv-check / dep-index 原生执行 | 414 / 336 | 414 / 336 | 411 / 321 |
| 缓存构建 / 控制 | 24 / 32 | 24 / 32 | 24 / 32 |
| 平台交付记录 | [linux](../compiler/validation/retire104-ci-48954863314-linux-delivery-2026-12-12.json) | [macos](../compiler/validation/retire104-ci-48954863314-macos-delivery-2026-12-12.json) | [windows](../compiler/validation/retire104-ci-48954863314-windows-delivery-2026-12-12.json) |

[种子与长路径专项](../compiler/validation/cache105-ci-48954863314-longpath.json)逐平台核对了 C 和二进制固定点、实际编译器 SHA-256、19 个路径向量、12 次构建及 12 次运行。Windows 上缓存文件路径长 304 个 UTF-16 单位。Debug、Release 均依次出现冷建未命中、原样命中、损坏后未命中、恢复命中、修改依赖后未命中、再次命中。6 次命中均未派生后端进程，3 次 Debug 命中均保留了原 PDB 字节。原执行器验收也通过了独立重放。

[Linux 独立 P0](../compiler/validation/retire104-ci-48954863314-p0-2026-12-12.json)通过 50 个正常运行用例、15 个 panic 用例和 3 项插桩控制。[系统与自举编译器插桩](../compiler/validation/retire104-ci-48954863314-linux-sanitizers-2026-12-12.json)分别复核 54 和 3,410 条原始命令。

[全部归档](../compiler/validation/retire104-ci-48954863314-verification.json)共 40 份、7,343,802,127 字节，大小、官方 SHA-256、逐成员 CRC 均匹配。14 份 Full 与插桩主归档按各自合同独立复核，6 份种子和长路径归档逐项核对，15 份专项包与对应 Full 的环境及产物摘要交叉核对。另 5 份仅做 ZIP 完整性检查。原始回执中的摘要记录及外部工具取证范围保持不变。[审计源码](../compiler/validation/retire104-auditor-sources-48954863314-final.json)

从历史 Git 对象重建的 45 文件归档与原包逐字节一致。195 项历史声明均有[处置记录](retire104-coverage.md)，其中 45 项留在手动历史套件。生产链验收未触发该套件。

### 第 46 批 · cache105 修复与历史证据

[CI 48864977455](https://github.com/msly/yavo/actions/runs/48864977455) 已终止：8 成功、Windows Full 失败、macOS Full 因 runner 容量取消。三平台 Core 均通过，Linux Full 已复核；Windows 原生规格、语义、运行时、目标门通过后，执行器门在 stage1 模块缓存第二次构建失败。同 key 两次 Miss、两次 exit 0；实际归档中四个 259 UTF-16 单位的 memo 文件存在，261 单位的 module/cache 为空。原写入吞掉 OS 错误，不能声称已直接观测 Win32 错误码。[原始失败 ZIP 及命令证据、本机预验收](../compiler/validation/cache105-longpath-preflight-2026-12-12.json)。

仅调整 memo 文件的 Win32 访问路径：正常绝对 drive/UNC 路径达到传统 MAX_PATH 阈值时使用扩展长度路径，保留 v1 文件名、完整 SHA-256 key/stamp/内容、独占创建及链接拒绝。相对或有歧义的 DOS 路径保持原行为，不宣称整个构建链具备任意长路径支持。新增早期原生回归，置于重建 seed 之后、完整夹具之前；原执行器门和现有全部 Full 门禁保持。双前端本机各 19 项路径向量、12 次 304 单位长路径的 Debug/Release 缓存构建和对应运行通过，覆盖损坏记录重建、输出身份、依赖编辑与重新命中。C 种子及二进制固定点、普通 driver 自编译通过；622 份原稿差分为零，2241 项冻结前端检查与960份可执行C完全一致。以上为 Linux 本机预验收，原生结果见第 47 批。

第 45 批 `retire104` 的历史候选 `c974ef14ff24a54943549c8c2d363f2088f12ece` 已推送，[CI 48864977455](https://github.com/msly/yavo/actions/runs/48864977455) 的 [Linux Full](../compiler/validation/retire104-ci-48864977455-linux-delivery-2026-12-12.json)已完成正式复核，Windows Full 后续在执行器门失败，三平台资格尚未闭合。macOS Full job `150269160497` 于2026-12-12 04:41:49（北京时间）因GitHub hosted arm64容量不足取消，runner_id为0、steps为空；[完整官方原响应、HTTP来源及生成器](../compiler/validation/retire104-macos-capacity-48864977455.json)已保存，资格为false。该候选只修正下述Windows目标门原生见证参数；其[独立Linux P0实际归档](../compiler/validation/retire104-ci-48864977455-p0-2026-12-12.json)已完成65/65、3项能力控制、官方大小/SHA-256和全部CRC复核。该轮运行时，主线最后完整交付为 [full103](../compiler/validation/full103-delivery-2026-12-10.json)，`82ed325`。

该轮 Linux 资格绑定同一 `c974ef1` 和 bootstrap `67842e3f4a5cc62d092e06fca8ba5227fee38144223c28090b02e86079328355`：2,241/2,241 冻结夹具、14 项固定点和保护检查、8 个退役门及 3,039 份原始命令通过；原生 CLI 的 verify 42、fix 84、allocations 124 项均通过。CSV 414 次普通/276 次插桩、依赖索引 336 次普通/224 次插桩，以及 12 次应用缓存构建均与完整 Full 归档绑定。六份实际 ZIP 共 2,337,496,683 字节，官方大小、SHA-256 和全部 CRC 已复核；[原 Arena 20 项](../compiler/validation/retire104-ci-48864977455-linux-original-arena20-2026-12-12.json)、[系统54/自举3,410份插桩原始命令](../compiler/validation/retire104-ci-48864977455-linux-sanitizers-2026-12-12.json)及独立 P0 均保留各自完整报告。[审计来源包](../compiler/validation/retire104-auditor-sources-48864977455-final.json)包含27份源码、27份清单及本次实际完成的插桩读取器；补入前初版原字节保留。该结论限 Linux 平台，该轮未取得三平台资格。

上一候选 `b9e1c47` 的 [CI 48858056844](https://github.com/msly/yavo/actions/runs/48858056844) 因本次实际源码修正而被现有push并发策略取代，官方终态为 **6成功、4取消**。Windows Full的运行时和目标门四个Validate/Replay步骤均skipped，两个always Package步骤success；打包成功不构成执行或验收通过。[完整官方终态](../compiler/validation/retire104-ci-superseded-48858056844.json)及[原读取器对两个部分归档的拒绝](../compiler/validation/retire104-local-observers-terminal-48858056844.json)均保留。其[独立Linux P0专项](../compiler/validation/retire104-ci-48858056844-p0-2026-12-12.json)的65/65、3项能力控制和实际ZIP复核已完成。macOS Full于2026-12-11 19:41:13 UTC因官方确认的hosted arm64容量不足取消，未分配runner、未执行步骤。[官方原响应与取消记录](../compiler/validation/retire104-macos-capacity-48858056844.json)。

上一候选 [CI 48822245011](https://github.com/msly/yavo/actions/runs/48822245011) 绑定 `8abef8d`，最终 **8 成功、1 失败、1 取消**。三平台 Native Core 通过，[Linux Full 及六份实际归档](../compiler/validation/retire104-ci-48822245011-linux-delivery-2026-12-12.json)已复核；Windows Full 的规格和语义门通过，运行时证据文件被 Windows 文本写入转换为 CRLF，严格读取器拒绝；macOS Full 同样在分配 runner 前因容量不足取消。后续 `b9e1c47` 只将该生成证据改为显式 UTF-8 字节写入，原读取器保持；当前候选保留此修正。[真实失败与修正控制](../compiler/validation/retire104-windows-runtime-crlf-48822245011.json)。

上一批 `main` 的补验收 [48545024610](https://github.com/msly/yavo/actions/runs/48545024610) 已完成：13 项成功、隔离性能作业按策略跳过。此结果属于 `82ed325`，不替代本批资格。

本批失败和被替代的尝试继续保留：[48567432234](https://github.com/msly/yavo/actions/runs/48567432234) 在 Linux 错误调用 Windows 专用控制处失败；[48568099069](https://github.com/msly/yavo/actions/runs/48568099069) 的 Windows 通用执行器控制失败，当时未上传该 unittest 原始 stderr。随后修复两处 Python 文本换行，并把完整控制输出纳入始终上传的归档。[48569977950](https://github.com/msly/yavo/actions/runs/48569977950) 的独立 P0 专项 65/65 和三控制通过，实际 ZIP 已复核；整轮未完成时另在代码复核中发现模块 C 探针的 Windows CRT 换行问题，由本次修订取代，不计整轮通过。探针改为 Windows 二进制 stdout，原 LF oracle 不变，旧助手和 manifest 的 SHA 均保留。

`48574033651` 的 Linux/macOS Full、三平台 Core 和独立 P0 通过；实际下载 Windows ZIP 后确认 `foreign-get/stage1/debug/foreign` 产生原 `5:13` / `P-ARENA-ID`，但文件名使用反斜杠。原 `arena.rs:282` 明确将文件名转为正斜杠；新 runtime producer 同样以正斜杠拼写传入原绝对源路径，reader 检查完整实际 argv。原源、panic 位置和 stderr oracle 均不变，旧 153 字节失败 stderr 固定为负控。Windows 后五门和最终环境证明未执行，已完成的 2241 夹具及数据 CLI 只能分别登记为组件证据。[路径合同及原失败身份](RUNTIME_RETIREMENT_104.md#windows-source-path-spelling)。

`48600838002` 的失败 Core ZIP 已完整下载并核对官方 SHA-256、760,961,485 字节及 42,097 个文件 CRC。实际错误为 `snapshot exact saved file inventory`：两个 Debug helper 旁各有 2,928,640 字节的 `snapshot.pdb`，producer 已保存，reader 漏列。修正只增加准确路径对应的 PDB，校验完整字节/哈希和既有 MSF7 头，继续要求完整集合精确相等。原载荷经新 reader 重放通过，72 份实际文件、双前端 8 条命令和 10 次文件观察未变；16 项实际载荷篡改控制全部拒绝。22 项快照控制和 10 项 Full 绑定控制通过。编译器、运行时、种子及原 oracle 不变，原 CI 仍失败，新三平台原生资格待完成。[完整原证据与派生复验](../compiler/validation/retire104-snapshot-pdb-reader-fix-2026-12-11.json)。

本批原始内联测试发现 Map 借用值、返回可变引用后的下标目标、Tuple 参数槽引用和诊断分类缺口；最终代码复核另发现显式解引用 `(*borrow(&xs))[0]` 漏求值返回引用调用。最小修复已通过全部 2,241 份冻结检查及原失败程序，未改变原夹具预期；重新制种后再运行完整冻结语义、原稿、应用和独立产品门。中间候选、失败回执与停止的 Full 尝试均保留，不升级为正式资格。

### 本机完整执行

隔离 Linux 环境中的公共 Full 入口通过 2,241/2,241 冻结语义、14 项自举检查及七应用 1,122 次执行。随后 52 步既有 CLI、独立产品和 Linux 插桩流程全部 exit 0；八个新增合同门的 producer、package 和纯 reader 全部通过，共 3,027 条当前正式命令。最终环境证明绑定同一 Full 回执 `54088ace…`、全部独立产品、插桩和八门归档；Rust 工具与 stage0 查找结果为空，Rust 编译器源码树不存在。

八包独立读审共 445,941,587 字节、14,841 文件；模块包保留两次先前尝试的 348 条命令，未计入当前 3,027 条。Windows 模块助手的交叉链接和 PE 头检查通过，Windows 实际运行由 CI 验收。本机共享负载下没有补做性能结论。

[完整本机回执](../compiler/validation/retire104-local-full-2026-12-10.json) · [逐门合同计数](../compiler/validation/retire104-local-contracts-2026-12-10.json) · [八包独立审计](../compiler/validation/retire104-local-archives-2026-12-10.json) · [最终环境证明](../compiler/validation/retire104-local-environment-2026-12-10.json)。

### 内部声明补充验收

完整清点补入15个源内声明，旧180个集成记录及原身份保留。真实编辑助手8断言经双前端/双模式执行32次；语义门扩至481条命令，执行器门扩至160条命令，本机 verify 42/42、fix 84/84通过。新增双流超限与快照原始证据已由独立读取器重放，并绑定同一 Full 与新的最终环境证明。Windows 路径适配涉及输入身份的 runtime、semantic、P0 三门已重新执行、打包和复核，本机当前八门共3039条命令；最终组合三步全部 exit 0。[逐声明范围及本机身份](retire104-internal-contracts.md)。5783 的 Linux/macOS CI 八门分别复核3039/2927条命令；Windows PDB reader 修正后的三平台验收见第 47 批，原 902 版本的记录保持不变。

### Windows 冷后端与作业预算补充

实际失败发生在 `stage1-T-D1-debug-build`：前端检查及7,217字节C导出成功，原生二进制尚未生成，程序运行尚未开始。独立空Zig缓存下该后端调用在120.016秒超时，退出124；两路输出为空，Win32 Job清理后活动子进程为0。原T-D1、manifest、baseline及Rust run-pass判据保持原字节。[原始诊断与定向控制](../compiler/validation/retire104-windows-build-budget-48619979362.json)。

| 修正范围 | 当前预算与保持的判据 |
| --- | --- |
| Windows 原生后端构建 | 规格、执行器、运行时、普通P0、语义五门统一最低300秒；目标、文件系统、模块门既有300秒保持 |
| 规格 `verify` 的父命令 | Windows外层聚合预算300秒；产品内部 `build_timeout_ms=120000` 及运行期限原样校验 |
| Windows Core 作业 | 90→180分钟；官方注释确认旧作业超时，原取消结果保留 |
| Windows Full 作业 | 240→360分钟，覆盖全部原门禁及归档；第 47 批在此预算内通过 |
| macOS Core | 官方报告hosted arm64容量不足；保留现有平台、分层与并发策略 |

117项合同控制为116通过、1项真Win32 Job因Linux主机跳过；读取器改为显式使用回执平台后，直接相关62项全部通过。实际旧超时的原始command.json固定为负控；派生预算300、伪造退出0或隐藏超时仍被完成性/进程树检查拒绝。CI原有路由控制24/24通过，18种平台/层级组合确认启用步骤不变。[作业预算及官方取消注释](../compiler/validation/retire104-ci-budgets-2026-12-11.json)。

Windows两应用实际归档已复核CSV411、依赖索引321次原生执行、778条命令和12次缓存构建；Debug PDB及Miss→Hit→Miss通过。但该失败Full缺最终环境证明，完整读取器仍拒绝，单独记录为 [组件证据](../compiler/validation/retire104-windows-data-component-48619979362.json)，`formal:false`，不赋予Windows Full资格。编译器、运行时、C种子、冻结语料与oracle未改动；种子一致性检查通过。

### Windows 运行时生成证据换行修正

`8abef8d` 的 Windows 运行时生产器完成74次原生执行、48次构建和22次C导出；后续归档重放失败。实际 `records-expected.json` 为178,773字节，原读取器独立推导的UTF-8输入为178,772字节；2,850条JSON值相同，仅末尾LF被 `Path.write_text` 转为CRLF。原件SHA为 `577f33bad3da91fd56797a8846d8faa65a4ebce73faaa31fa0079d932861994d`，原预期SHA为 `409d26f2ef86c1b07ccb44dd75ce61d3282007a1d374409e2a64fa9707828fa3`；两者完整字节与原128,220,082字节官方ZIP均保留。

修正只将该生产器写入改为 `write_bytes(...encode("utf-8"))`，读取器、冻结输入、oracle、编译器、运行时和种子均保持。21/21定向控制通过：原生产器在模拟CRLF主机上确实失败，修后LF/CRLF主机均保持原预期字节；真实旧CRLF原件即使重算文件身份仍被原读取器拒绝。八个退役门及其直接生成助手的限定同类扫描没有发现第二处受影响的独立字节证据。诊断中的错误文本来自对真实归档成员的确定性断言，未声称已下载GitHub原始stderr。[完整原件、差异与控制日志](../compiler/validation/retire104-windows-runtime-crlf-48822245011.json)。

另用原读取器的纯判据核对同一失败 Windows 包中的145条原始命令（22次导出、48次构建、74次执行和1次Zig版本查询）：实际参数、stdin、输出字节、后端预算和进程树完成性均符合原合同。这是绕过初始复制输入检查之后的限定诊断，未改原包、未重新运行 Windows 程序、未出具完整读取器或 Full 资格；原CRLF文件仍被初始严格检查拒绝。[原字节后续判据诊断](../compiler/validation/retire104-windows-runtime-suffix-48822245011.json)。

该轮 `8abef8d` 的 Linux 资格包含2,241份冻结语义、14项自举检查、八门3,039条实际命令、verify/fix/allocations分别42/84/124项、两应用原生414/336次与双前端插桩276/224次；两应用12次缓存构建通过。独立P0仍为50正常+15 panic及3项能力控制。Windows两应用的411/321次原生执行、12次缓存构建及Debug PDB另按组件范围复核；因Full未完成，缺最终环境证明，不能升级成Windows Full或整轮资格。macOS Full没有当前运行产物，未沿用旧head资格。

### Windows 目标门原生见证修正

`target_retirement.py` 的 `backend-probe-build` 使用原 `driver49/native_probe.c`；该源的Windows分支定义 `wmain`，producer与reader同时遗漏 `-municode`。本机Linux使用锁定Zig 0.17.1、同一原C字节及专用缓存执行三次Windows x86-64交叉链接：

| 命令差异 | 实际结果 |
| --- | --- |
| 原参数 | exit 1，`undefined symbol: WinMain`，无PE产物 |
| 仅补 `-municode` | exit 0，PE 222,720 B，额外PDB 1,175,552 B；该额外文件不在原严格证据集合中 |
| 补 `-municode -s` | exit 0，仅生成75,776 B的PE32+ x86-64程序，双流为空 |

最终采用既有 `selfhost_buildtarget.py` 对同一原生见证的Unicode入口及strip方式，只在Windows host增加这两个参数，并同步reader的精确argv。30个Release目标构建、原C、10份冻结源、输出oracle、45条命令清单及完整文件集合检查保持；真实应用的Debug PDB检查不受影响。既有目标门控制16通过，6项需要实际完整矩阵回执的控制未在该局部检查中执行。交叉链接没有运行Windows程序，正式原生验收由后续CI及原包复核完成。[原命令、完整双流、三份产物与修正记录](../compiler/validation/retire104-windows-target-witness-2026-12-12.json)。

## 默认链路

```sh
python3 tools/seed/seed.py install-zig
python3 tools/seed/seed.py build --require-current --with-apps --output build/seed
python3 selfhost/bootstrap.py --tier core
python3 selfhost/bootstrap.py --tier full
```

`--tier full` 从已提交 C 种子构建完整冻结语义，再执行七个自举应用和两个纯回执读取器。每次重试使用独立目录，保留前次命令流。CI Source-free Full 继续串接普通 CLI、所有独立产品合同、平台检查、Linux GCC 插桩和打包/重放；环境最终证明绑定每一份完成的资格回执和归档。`--seed-compiler` 不能用于正式 Full。

新 `fs.isSymlink` 返回末级目录项是否为符号链接；Windows 只把 `IO_REPARSE_TAG_SYMLINK` 判为链接，junction 和其它 reparse tag 不混同。模块加载在读取目标前拒绝符号链接别名；目录、FIFO、父级路径含链接及缺失路径保留各自的原行为。[精确接口与平台边界](modulelinks104.md)。

## 独立合同门

| 入口 / 归档前缀 | 冻结原合同与判定 |
| --- | --- |
| `semantic_retirement.py` / `semantic-retirement` | 36 个历史测试、167 份原输入；borrow provenance、泛型实例、下标赋值、mutref 和 Arena 语义；双前端检查、普通 Debug/Release 构建、分配检测及真实输出 |
| `spec_retirement.py` / `spec-retirement` | 原 `yavo-tests/MANIFEST.json` 的完整 129 项；错误码/行号、运行/故障注入、修复候选与报告；124 原通过基线、2 superseded 及能力限制分别记录 |
| `runtime_retirement.py` / `runtime-retirement` | 并发 I/O、输出故障、EINTR/partial write/zero write、五种外来 Arena Id panic 精确位置和独立 Arena C 运行时；Linux 82/macOS 78/Windows 74 原生执行，Linux 41 个 ASan/UBSan 执行及三项控制 |
| `p0_native.py` / `p0-native` | 原113源的226次诊断检查；50正常+15panic × 两代前端 × Debug/Release = 260普通驱动构建/运行，130份独立C、实际后端调用见证、6项分配检测能力控制 |
| `execution_retirement.py` / `execution-retirement` | 原 stdin/argv、栈边界、启动分配故障、信号、双流、父进程先退出的进程树、私有缓存合同及独立后端见证 |
| `filesystem_retirement.py` / `filesystem-retirement` | 原独占创建、文件别名、环境变量、临时目录竞争、原始 argv 和并发进程顺序；实际文件观察复制为可纯重放的证据 |
| `target_retirement.py` / `target-retirement` | 五个原程序、六种平台目标的真实 Release 构建、宿主实际运行、编译器正向调用与目标拒绝控制 |
| `selfhost_modulelinks.py` / `selfhost-modulelinks` | 文件链接原语与模块别名拒绝；导入文件 P-ASSERT 的精确 `2:5`；另14个原模块测试/27组工程/63份源文件，普通双前端/双模式运行、可见性、UTF-8 span、分配来源 |

这些门均要求同一次完整 `full-fixtures` 的 stage1/stage2；显式开发选项只产生 `formal:false` 或 `formal_acceptance:false` 回执。实际命令、退出、原始双流、stdin、C、二进制、工具和源码身份均保存。纯读取器检查完整清单、输入未变化、逐文件 SHA-256 和压缩包完整成员；最终环境证明验证 producer、reader、归档相互绑定。

既有完整语义 2,241 项、七应用、test-summary/CSV/dep-index 独立 CLI、缓存、SHA-256、标准错误、普通驱动/诊断/fix/verify/allocations、系统/自举插桩和独立 P0 ASan/UBSan 均继续运行。129 规格项目、2,241 自举夹具和原 Rust 测试函数是不同计数单位，不合并为一个“测试数”。

[逐原函数覆盖台账](retire104-coverage.md)区分原断言迁移、现行合同替代和手动历史工具。完整原清点为195个声明：180个集成声明、15个内部声明。Linux 默认登记194个，另1个无条件忽略；194个内有1个无独立断言的子进程夹具。当前映射为96项原合同实现、24项具体判据实现、14项保持判据的重实现、15项显式合同处置、45项手动历史检查和1项辅助夹具，未映射项为0。这是覆盖关系清点，正式执行资格另记。

`retirement_contract.py` 核对27份原文件身份（22个集成文件、4个源内测试模块、1个辅助文件），保留全部18个生产模块的原始扫描结果，并以从原 Git 字节独立导出的195项标识哈希检查遗漏。4份主线数据只含原测试模块片段；完整生产源码没有随补清点回流。任何未完成断言、缺失消费者、丢失合同处置或统计与逐项记录不符都会阻断 CI。该门验证覆盖关系；正式执行仍由对应原生门和归档读取器证明。

## 已接受的合同差异

### 原稿差分与生成 C

最终种子对 622 份原稿的接受/拒绝分类全部不变。394 份接受稿全部生成 C：361 份原始字节相同，4 份只调整 27 个 Arena panic 位置参数，29 份只增加 43 个未被引用的 RefMut 类型别名。位置预期仅由旧 C 与原源位置推导；类型别名必须在完整新 C 中只出现一次，其右侧类型来自旧 C 声明、固定 C 基础类型或新旧运行时中相同的声明。移除这些无引用的新声明后，394 份均逐字节等于旧 C 加独立位置修正。原 C、新 C、原源与各自哈希全部保留，没有用候选输出更新冻结期望；3 项保持性篡改控制均被拒绝。

4 份拒绝稿的诊断从 `U0001` 恢复为原注释要求的 `E0102`，位置不变：`errors_box.yv` 与 `T-A3f` 的三个原副本。普通驱动 `driver49` 的实际旧/新 C 导出仍逐字节相同。[差分审查回执与独立推导脚本](../compiler/validation/retire104-corpus/final-review.json) SHA-256 为 `86a4c4415d8767f0782da0e4654bb52ee4aecf5a5232c07d2af66cdabb576da6`。

### 历史实现与现行合同

| 历史行为 | 现行合同与原证据保留 |
| --- | --- |
| Rust 共享运行缓存、PCH、LRU、并发发布及删除产物恢复 | `cache100` 明确选择默认关闭、显式私有本机缓存；保留命中文件身份和跳过后端的实际控制，旧机制保留在历史工作流 |
| 后端失败时总是保留旧程序 | `buildemit83` 既定合同：启动失败删除旧程序；启动后的链接器可能留下部分产物；已完成的 C 导出和私有目录清理继续验证 |
| 子进程信号附带旧 Rust 文本 | `driverjson81` 使用现行 `128+signal` 退出合同；原始 OS 信号和当前驱动退出分别验收 |
| 两个 blockers 原稿同时列 E0001 与 E0013 | 已接受的首错诊断合同只报告首个 E0001；仅这两份原稿有明确的逐项处置，旧双诊断断言仍存于冻结原文 |
| P0 113源的 Rust 全量错误/警告、旧位置与当前首错诊断 | 原 Rust 向量完整保留。71份现行完整向量与原 Rust 向量相同，42份有逐源处置：19份仅首错投影、22份既有 Full103 诊断差异、1份 `errors_box`。112份当前诊断原始字节与上批合格 Full103 相同，唯一 `errors_box` 从 U0001 恢复为原 E0102@22:23；其原警告仍保留在原向量中。40份多错误源是交叉维度，不与上述三类相加。[逐源合同](P0_NATIVE_104.md) |
| 未实例化泛型中的标准库引用被旧 Rust 误判未使用 | `fix89` 按源语法引用保留 import；继续验证没有误删和后续真实实例化，旧 W0003 前置条件单列 |
| T-V1 / T-GF2 自动拆分 | 原两阶段 receiver 决定已经 supersede；原文件、固定预期和理由保留 |

[缓存与执行器历史处置](execution104-reference-disposition.md) · [fix 差异](fix104-dispositions.md) · [语义原断言](SEMANTIC_RETIREMENT_104.md) · [运行时与普通 P0](RUNTIME_RETIREMENT_104.md)。

## 归档与手动参照

| 记录 | 身份 |
| --- | --- |
| 原始提交 | `82ed3252026e240abb584697727308b5bb95c954` |
| 已推送注释标签 | `archive/rust-stage0-final` |
| 退休路径清单 | [rust-archive.json](../tools/ci/rust-archive.json)，45 文件：18 编译器模块、23 集成测试文件、Cargo 两文件及两份旧驱动 |
| 确定性源码包 | `rust-stage0-final.tar.gz`，302,981 字节，SHA-256 `c934f0a18933c6212f2b4a19250bb03aad9bab4391d3631ce70bc5d5dff1bcab` |
| 原清单 SHA-256 | `aded0f3030198ca51406a40ab5a486cfb42ce2d141470edd9d82bcc5bbe77bb1` |

`rust_archive.py` 从 Git 原对象或独立历史检出逐字节核对这些文件，再重建确定性归档。所有原 `.yv`、C 运行时、工具链锁和历史验证记录继续留在主线。冻结 Rust 测试的原文可以作为只读协议数据保存；不会由生产路径编译或执行。实验和基准中的 Rust 参照程序继续保留，属于历史比较资料。

```sh
# 重新生成并核对原归档；当前代码不会生成或调用 Rust 编译器。
python3 tools/ci/rust_archive.py --output build/rust-archive-verification.json --archive build/rust-stage0-final.tar.gz
# 如确实需要实时历史参照，在单独检出中使用其原工具链。
git worktree add --detach ../yavo-rust-reference 82ed3252026e240abb584697727308b5bb95c954
```

[手动工作流](../.github/workflows/rust-reference.yml)只有 `workflow_dispatch`，固定检出上述提交并重建原编译器，在历史目录运行原完整/原生 Cargo 套件、subset 和原实验协议，再显式调用当前自举脚本的 `--live-reference --stage0 historical/...`。push、pull request、定期 Core/Full 和版本 tag 均不会启用它。首次实际手动工作流资格与当前生产 CI 资格分别记录。
