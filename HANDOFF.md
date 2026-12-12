# Yavo 交接文档（2026-12-13，阶段 B 第 49 批）

**仅 Linux 和 macOS 的 Native Core 启用 Zig 跨机器缓存。** 五台执行机共 30 对构建、260 项输出、5 次损坏恢复通过。计入恢复步骤后，顺序编译一个小程序的 Release 和 Debug，Linux 估计净省 11.0–17.6 秒、macOS 13.6 秒。两台原生目标相同的 Windows 机器表现相反，其中一台 Release 三轮均变慢，P50 增加 40.65 秒。Windows 保留作业内冷启动。新目标仍需首次制备。常规 CI 仅在 Native Core 的四个步骤使用该目录，只有推送到 `main` 时能发布新快照。合入前核对[候选 CI](https://github.com/msly/yavo/actions/runs/49011334288)，合入后另核查生产命中及完整作业耗时。

[试验、使用和复算说明](docs/zig107-runtime.md) · [结果与计时](compiler/validation/zig107-runtime-2026-12-13.json) · [离线复算包](compiler/validation/zig107-replay-2026-12-13.json)

## 第 48 批 · Linux 编译基线（2026-12-13）

**去 Rust 后的 Linux 编译基线已复核。** 固定主线 `44c4334`，四个小程序预热 Zig 后编辑再编译，Debug P50 93.50–98.87 ms，Release 149.05–161.34 ms，56 次均低于 200 ms。空 Zig 缓存时 8 组 P50 均超标。单独的空 C 预热实验证实，首次构建的大部分开销能跨项目复用。优先验证开发机与 CI 上 Zig 全局缓存的持久复用。生产驱动及常规 CI 保持原样。

[第 48 批测量与复算方法](docs/perf106-linux.md) · [原始记录汇总](compiler/validation/perf106-linux-2026-12-13.json) · [离线复算包](compiler/validation/perf106-replay-2026-12-13.json)

## 第 47 批 · 三平台去 Rust 验收（2026-12-12）

**生产构建和自动验收已完成去 Rust 迁移。** [实现 `f396270` 的 CI](https://github.com/msly/yavo/actions/runs/48954863314) 首次运行 10/10 成功，Linux x86-64、macOS arm64、Windows x86-64 各通过 Native Core 和 Source-free Full。每个平台的 2,241 项冻结用例、14 项自举与身份检查、8 个退役合同门全部通过。Windows 304 个 UTF-16 单位的缓存路径通过真实命中、损坏恢复、模块修改和 Debug PDB 校验。

[交付索引](compiler/validation/retire104-delivery-2026-12-12.json) · [三平台验收与历史失败](docs/rust-retirement104.md) · [全部 40 份归档的复核范围](compiler/validation/retire104-ci-48954863314-verification.json) · [种子和长路径回执](compiler/validation/cache105-ci-48954863314-longpath.json)

45 份旧编译器和测试工程文件保存在历史标签 `archive/rust-stage0-final`（`82ed325`）。[195 项历史声明](docs/retire104-coverage.md)已全部分类，含 45 项手动历史检查。Rust 差分只由[手动工作流](.github/workflows/rust-reference.yml)触发，本批未运行。

日常构建：`python3 tools/seed/seed.py build --require-current --with-apps --output build/seed`。完整语义和七应用：`python3 selfhost/bootstrap.py --tier full`。这些生产入口已不需要 Cargo；下文早期章节的 Cargo、旧缓存默认值、stage0 主入口及旧待办均为对应批次的历史记录。

## 历史状态记录（原始批次证据）

第 41 批 `cache100` 实现 `aa4bf68` 已推送：[CI 48300084453](https://github.com/msly/yavo/actions/runs/48300084453) 待完成。本机最终固定点编译器：CSV 与 dep-index 的 Debug/Release 各冷建 miss、同输出重建 hit、注释修改 miss，共 12/12 次真实构建，逐次 help 输出通过；16/16 后端调用见证控制通过，真实命中跳过后端，损坏和删除输出、修改输入/记录/后端、禁用等重建，原 C 输出和源别名保护保留。缓存默认关闭，显式私有目录启用，限本机稳定后端/SDK和单输出写入者，不等价于可迁移二进制存储或 PCH。第 40 批普通驱动历史 C 哈希遗漏亦修复：从原始源位置和历史 C 字节独立推导三处参数变化，原哈希保留，本机旧修正版普通驱动 57/57；其余旧修正版 driveremit 55/55、buildemit 50/50、buildtarget 39/39。最终新编译器 622 原稿差分零变化。新种子 C 与二进制固定点通过，冷 C 种子正式资格及三平台 24 构建/32 控制各平台尚待 CI；最后全绿基线保持 `a7ec8ac`。[预验收回执](compiler/validation/cache100-preflight-2026-12-09.json)。下一批先核对 CI，再迁移两份独立应用完整 CLI、双前端插桩及归档，不以本批缓存门替代整个交付。

第 40 批补充：[独立 Linux P0 专项](compiler/validation/p0sanitize99-specialty-2026-12-09.json) 正式 50 run/15 panic、三项能力控制及下载归档审计通过；普通 Native 三平台在旧 C 哈希处失败，原运行不计全绿。

第 40 批 `p0sanitize99` 已推送实现 `fd9ff09`。P0 独立 Linux 作业改用当前 C 种子冷启动、固定点 S2 导出 50 个 run/15 个 panic，保留独立 GCC ASan/UBSan、原始位置/字节/退出合同和三项能力控制。本机预检发现三处 panic 使用括号位置而非接收者表达式起点，修正运行时生成位置并重新制种，原 65 个 P0 夹具和预期均未改动；Zig 原生 65/65，622 原稿前端结果不变，394 接受项中 203 份 C 字节一致、191 份只改下标/切片位置。无 Rust 冷种子固定点及全部 65 份导出、3,105 个仓库输入复核通过（外层远程命令中断，另行复核真实产物）。本机无独立 GCC；正式 [CI 48294163355](https://github.com/msly/yavo/actions/runs/48294163355) 独立 Linux 专项已通过，普通原生作业失败，见上方补充。[阶段性回执](compiler/validation/p0sanitize99-preflight-2026-12-09.json)。


第 39 批 `fullerrors98` 正式三平台资格闭合：实现 `bbcbcda`，[CI 48250360898](https://github.com/msly/yavo/actions/runs/48250360898) 10 成功/4 策略跳过。Linux/macOS/Windows 原生 I/O 分别 192/192、192/192、200/200；Linux ASan/UBSan 96/96；Windows 五项原生控制通过。三个专项归档及环境证明复核通过。[交付回执](compiler/validation/fullerrors98-delivery-2026-12-09.json)。本机无 GCC 预验收的范围不变。

第 38 批 `fulldigest97` 三平台正式资格闭合：实现 `e95456b`，[CI 48241280010](https://github.com/msly/yavo/actions/runs/48241280010) 10 成功/4 策略跳过，各 2,241 条冻结语义、46 个向量在两个自举前端的 Debug/Release 四产物上共 184 次执行通过。三个专项归档和环境证明均已复核。[交付回执](compiler/validation/fulldigest97-delivery-2026-12-09.json)。历史实时三前端模式保留；Linux 直接预验收 276/276。

第 37 批 `fullsummary96` 三平台正式资格闭合：实现 `e1f1a67`，[CI 48218273069](https://github.com/msly/yavo/actions/runs/48218273069) 10 成功/4 策略跳过，各 2,241 条冻结语义、213 次独立应用执行、3 次正式 CLI 构建、2 项退出清理控制通过；三个独立应用归档及其环境证明已复核。[交付回执](compiler/validation/fullsummary96-delivery-2026-12-09.json)。本机预验收和被中断的完整 bootstrap 仍按原记录保留，不计作正式资格。

七个自举应用已在三平台用冻结预期验收。Linux 与 macOS 各运行 1,122 次，Windows 运行 1,104 次。完整语义夹具和这七个应用都能从 C 种子、锁定 Zig 起步。里程碑 Full 的独立应用及专项仍使用 stage0。[本批回执](compiler/validation/fullapps95-delivery-2026-12-08.json) · [stage0 退役顺序](docs/full92-stage0-retirement.md)

**2026-12-02 路线调整（先读第36节）：** 目标是摆脱 Rust 依赖。不再等 selfhost 追平 stage0 全部语义才接替（原 SH-3），改为：C 种子 + 锁定 Zig 即可构建编译器（`python3 tools/seed/seed.py build`，见 selfhost/seed/README.md），Rust stage0 冻结为对照裁判，之后在 Yavo 里扩充语言。“比 Rust 便宜”不再是目标。下面第1、10节及 docs/sh3-roadmap.md 中的 SH-3 计划、批次编号和覆盖率目标仅作历史记录；决定见 docs/decisions.md 第十一节。

最近的交付记录在第 73 节。完整冻结语义清单见第 72 节。里程碑 Full 的实时基线见第 70 节，无 Rust 的 Core 见第 69 节，路线决定见第 36 节。种子的构建与更新方法见 [seed/README.md](selfhost/seed/README.md)。

## 1. 一句话状态

**第58批本机与Linux/Windows/macOS Core均123/123、辅助13/13及C/二进制固定点通过。** 泛型函数、结构、显式类型实参与纯类型推断共用不可变环境和完整实参实例缓存；Copy/Eq/Ord约束、Result环境化、借用来源与循环重放复用共同机制。35项新合同、2项原字节unsupported升级。原稿覆盖**175→181/394（45.94%，+6）**，独立模块图**88→90/224（+2）**；622原稿字节、stage0接受集合不变，已接受原稿无回退。[58验证索引](compiler/validation/batch58-delivery-2026-11-30.json)、[机制与边界](docs/batch58-generics.md)。

最终stage2直接分类1344/1344，另3项组装分类通过（2项Core运行、1项仅stage0/1/2 check，运行留Full）；校准518/0/3。两个独立原稿Debug/Release4产物、拥有Optional循环清理1例4产物通过。stage0修复晚实例化按值环、Copy/drop属性顺序及未完成类型上的约束误收：6项Rust/26项profile控制通过，原113项P0诊断逐码逐位置一致。误收的负例只做check。[stage0证据](compiler/validation/batch58-stage0-generics-2026-11-30.json)。

stage2 C **1,763,837 B**、二进制**870,664 B**，较57批分别+7.22%/+4.87%。C增量118,818 B中源函数定义占114,216 B；ELF增量40,464 B中.text占38,240 B，helper数66→66、严格重复整函数0。共享服务器时间/RSS不作性能结论，各平台CI观察与独立配对基线分开记录。[尺寸分解](compiler/validation/batch58-size-analysis-2026-11-30.json)。

**SH-3工作包：完整验收1/8、剩余7；覆盖51/52批125→53/54批135→55批152→56批165→57批175→58批181/394。** SH3-03已按第52批原约定stage0范围完成：7项标准、51条合同和112个历史运行产品已映射，55 Full及56–58三平台Core资格链全部闭合。SH3-01/02的拥有模式载荷隐式别名、临时投影和Optional/unit边界仍开放，原53–55/54–57窗口及未达成的58估计均保留，当前目标59；原65–66总窗口保留并标进度风险。[台账](compiler/validation/sh3-progress.json)、[验收映射](compiler/validation/batch58-sh3-closure-2026-11-30.json)。

stage0仍有已记录的精度边界：同类型同时可从inline字段与Box堆字段到达时，`of x`不能表达投影路径，转交调用保守报E0303；安全程序的历史旧接受/新拒绝证据保留，不能将固定原稿零回退扩大为全部程序无退步。[57来源审查](compiler/validation/batch57-stage0-provenance-2026-11-30.json)。方法、接口与相应Send/Sync依赖尚未交付；下一批先修复重复扫描成本，再收口共同拥有模式/临时投影机制，后续能力按完整已知阻塞集合排程，不按首错数承诺覆盖。

第55批Full及第56、57批三平台Core已闭合：[56原生证据](compiler/validation/batch56-native-core-2026-11-30.json)、[57原生证据](compiler/validation/batch57-native-core-2026-11-30.json)。第58批[原生索引](compiler/validation/batch58-native-core-2026-11-30.json)绑定`0b9f79caed8c574420b5c7a54b6a3639fb0c842a`：[CI](https://github.com/msly/yavo/actions/runs/46427586203)最终success，4成功/4策略跳过。实际执行为Linux/Windows attempt1、macOS attempt2；API最新attempt3沿用这些结果，不重复计算执行次数。

第58批首次macOS容量取消及重跑HTTP403作为历史保留，用户重跑后已解决。旧partial索引通过精确Git对象保存，当前三平台回执、性能观察、closure、delivery和台账身份同步；本次只回填资格与进度文档。

第57批三平台自编译emit-c前端样本均明显高于56；每次声明扫描全程序表达式池的新增复杂度已定位。59优先做保持借用规则的索引修复和独立runner成对复测，与小程序≤200ms完整编译目标分开。[回归分析](compiler/validation/batch58-frontend-regression-2026-11-30.json)、[59完整阻塞排程](compiler/validation/batch59-selection-2026-11-30.json)。

Tuple沿用实施前范围：推断单元素表达式支持，显式单元素类型E0020、Unit元素E0001。已有位置解构的C8借用描述与原型整体消费行为仍有文档/规范冲突，已单列；本批没有更改该语义或oracle。

### 第55批Full与平台缺口状态

第55批已按N=5完成Full：[最终CI](https://github.com/msly/yavo/actions/runs/46408092382)绑定`f457b85c5b36ab035fcac982fd6365943df19758`，7作业成功、独立配对性能按策略跳过。三平台各1245/1245用例、20/20检查及C/二进制固定点通过；六份归档逐成员/SHA审计通过。[Full证据](compiler/validation/batch55-full-archives-2026-11-30.json)、[失败修正及前三cancelled/第四failure真实历史](compiler/validation/batch55-delivery-2026-11-30.json)。

macOS/Windows的Rust门为扩展后的20个所选套件，不能宣称与Linux全部Rust回归等价；每模式Linux179通过/1忽略、macOS157/2、Windows147/2，均0失败。Windows五项原生控制、新增UTF-16/管道错误4例×6产物和原46例×6共300次执行均通过；RSS父子隔离控制及5次前端PeakWorkingSetSize采样有效。原48例清单与两个POSIX不适用原因保留。workflow全局PYTHONUTF8=1、显式UTF-8及ANSI负控制保留。

第55批producer的Linux外部P0 ASan+UBSan覆盖50run/15panic、0排除，1正/2负控制均通过。第54批独立性能资格保留为历史；各平台CI观察按runner和负载口径单列，不合并跨主机因果趋势。[性能协议](docs/batch54-performance-protocol.md)。普通批使用Core，下一常规Full为60。用户已暂停API配置及成本实验，不等待key、不发起付费调用；相对Rust交付成本优势尚无provider计量结果。

## 2. 仓库与环境

- 仓库：`/data1/workspace/github/workspace/yavo`（通过 mcp-3 访问，工作区根是 `/data1/workspace/github`）；远端 [msly/yavo](https://github.com/msly/yavo)，发布与 CI 已获用户授权。
- Agent 计量工具的服务器 Python：`/home/appops/.yavo/python/cpython-3.13.18-20261110/python/bin/python3`。项目专用安装，未改系统包或全局 PATH；使用该绝对路径运行 `tools/agent_eval/` 和第六轮脚本。SSL、HTTPS、Perl 与服务器离线检查已通过，见 [运行时回执](compiler/validation/agent-eval-runtime-2026-11-22.json)。
- 构建前必须设置（否则找不到 cargo 或链接失败）：

```sh
export PATH="$HOME/.cargo/bin:$PATH"
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=$HOME/.yavo/bin/rust-linker
cd /data1/workspace/github/workspace/yavo/compiler
```

- C 工具链：固定版本 zig 0.17.1，在 `~/.yavo/toolchains/zig-x86_64-linux-0.17.1/zig`（`toolchain.lock` 有各平台哈希）。
- 这台机器**没有** python3、gcc、clang、valgrind，Python 验证器需在独立环境运行。固定 Zig 的 UBSan 与 TSan 已用故意出错的探针验证；ASan 插桩缺少可链接运行时，ASan+UBSan 组合仍不支持。`tools/sanitizers/export.pl` 在服务器导出绑定源码哈希的 C，`tools/sanitizers/run.py` 在独立 Linux/GCC 14.2 环境执行 ASan+UBSan；它不替换生产工具链，也不改变自动 conformance 的 unsupported 分类。
- 长任务用 mcp-3 `exec_command` 后台运行并写入独立日志和 `.exit` 文件（`(cmd > log 2>&1; echo $? > x.exit) > /dev/null 2>&1 &`）；再用短命令读取。完整测试套件单条命令即可跑完（见第 1 节），不必分批。
- 构建缓存默认在 `~/.cache/yavo`（`YAVO_CACHE_DIR` 可改，`YAVO_NO_CACHE=1` 关闭，`YAVO_CACHE_TRACE=1` 打印命中/未命中与键）。测量编译延迟时注意区分命中与未命中。
- 提交身份沿用已有提交：`git -c user.name="Yavo Development" -c user.email="yavo-dev@localhost" commit ...`。
- 用户用中文交流；用户请我“帮你定”的事项我直接决定并在回复里写明理由。

## 3. 构建与测试

```sh
cargo build --locked --offline --release
cargo test --locked --offline              # debug，全部测试
cargo test --locked --offline --release    # release，全部测试
cargo test --locked --offline --test conformance -- --nocapture   # 打印规范一致性统计
YAVO_UPDATE_BASELINE=1 cargo test --locked --offline --test conformance   # 有进展后刷新基线
```

| 测试 | 内容 |
| --- | --- |
| `tests/p0.rs` | `tests/p0/*.yv`：`run_*` 比对输出，`panic_*` 比对 panic 类别，`errors_*` 比对错误码和行列；debug、release 各跑一遍 |
| `tests/p0_regressions.rs` | 7 个系统级回归（C 编译器诊断透传、写失败、EINTR 等） |
| `tests/conformance.rs` | 读 `yavo-tests/MANIFEST.json`，校验源码哈希，归为通过/判错/不支持/未运行；**只在基线里的测试退化时失败**（棘轮）；规范文件出现 `E0020` 一律算判错；带 `fixture_hex` 的用例在独立目录里写好夹具再运行 |
| `tests/alloc_check.rs` | 用 `YAVO_ALLOC_CHECK=1` 跑全部 `run_*.yv`：运行时统计堆块，泄漏或多释放就以 102 退出 |
| `tests/targets.rs` | 6 个交叉编译目标的文件头格式与架构、Linux 静态链接、本机可运行目标的输出、错误路径 |
| `tests/stdlib_io.rs` | 需要标准输入、命令行参数或临时目录的程序（`io`、`fs`、`os.args`），带堆块检查构建 |
| `tests/fix.rs` | 源码字节、名字捕获、析构次序、条件执行、泛型导入、候选影响、JSON 和幂等；冻结 fix 用例由 conformance 执行 |
| `tests/verify.rs` | 分配三态、未知效应保留、隐式析构、工件与输入哈希、真实执行、超时、跨平台限制、工具链覆盖拒绝、输出截断、Sanitizer 负例能力门 |
| `tests/collections.rs`、`src/closure_free.rs` | 保存比较器与析构的分配未知、绑定感知捕获的 5 个解析器回归；运行/拒绝 fixture 在 p0 目录 |
| `tests/generic_instances.rs` | 6个集成测试：早/晚按值环、互递归聚合属性、Copy约束、合成SendError、sink与深层clone/drop；不执行误收负例 |
| `tests/mutref_returns.rs` | 6 个集成测试：返回来源、索引/字段、转交/重绑定、12 类拒绝、Guard 边界、准确求值顺序、候选修复 |
| `tests/arena.rs`、`tests/arena_runtime.c` | 6 个集成测试：身份/代际、所有权与借用、计数耗尽、8×4096 个线程身份、外来 Id 精确 panic、Guard 权限及分配效果 |
| `tests/modules.rs` | 17 个集成测试：导出与逐文件导入、循环、同名类型、真实文件位置、项目快照/verify/allocations、Arena 与模块/线程组合 |
| `tests/build_cache.rs` | 14 个集成测试：原有的内容缓存、错误路径、并发、回退和 LRU；新增 PCH 跨源码变更复用/二进制一致、目标/模式/插桩隔离、损坏自愈、PCH 独立 LRU，6 路并发增查 PCH 临时文件清理 |
| `tools/sanitizers/` | 独立源码导出与 ASan+UBSan 执行；能力负例先通过，再检查精确输出、退出状态、源码/工具链/工件哈希 |
| `benchmarks/small-c-v1/` | 固定四项 C 对照、独立正确性参考、两次预热与七次计时；编译延迟与源码路径缓存诊断单独记录 |

常用命令：`yavo check f.yv [--json] [--emit-c f.c]`、`yavo fix f.yv [--dry-run] [--json]`、`yavo run f.yv [--release] [--target T]`、`yavo build f.yv -o out [--release] [--target T] [--emit-c f.c]`。
新增：`yavo allocations 函数名 --file f.yv --json`、`yavo verify f.yv [--target T] [--sanitize] [--reproducible] --json`；全部选项见 `compiler/README.md`。
入口文件可通过 `use` 加载整个可达模块图；模块函数查询使用 `yavo allocations util/maths.double --file main.yv --json`。多文件 `fix` 当前明确报 `U0001` 且不写入。长套件可以分组执行，但必须逐组保留结果，不能把驱动超时描述为一次完整通过。

## 4. 已完成（摘要）

完整提交表（P0 到第十一批，每个提交的内容与当时的一致性通过数）已移到 `history/handoff-batches-2026-11-19-to-21.md`；`git log --oneline` 是最终依据。最近的提交：

| 提交 | 内容 |
| --- | --- |
| `b3c27a6` | 元素上的修改方法、下标赋值求值与借用顺序、诊断提示（第十五批） |
| `6716b47` | 第四轮同题实验与成本、T10 边界失败归档 |
| `1af1f69` | 下标赋值、两阶段接收者、String/str 比较、字段默认值、P-STACK |
| `20b84a6` `7cc377c` `642e8be` | 速查卡与编译器对齐；第三轮冷启动实验（第十三批） |
| `a9fbefc` | 后端内容寻址构建缓存；`yavo run` 报告信号（第 18 节） |
| `68024e2` `0a69e75` `bec0ed1` `12531c3` | Arena/Id、源文件模块、Arena 跨模块与线程组合回归 |
| `cd1e7ed` `78ee9d5` `2b994fb` | 独立 ASan/UBSan 工作流；小规模 C 性能对照 |

## 5. 架构速览

流水线：`project.rs` 从入口加载/快照模块图，各文件经 `lexer.rs` → `parser.rs`（AST 在 `ast.rs`）独立解析，再链接到 `check.rs`（类型、所有权、借用，产出 HIR）→ `codegen.rs`（生成一个 C17 翻译单元）→ zig cc。

- `types.rs`：`Ty` 是小的 `Copy` 枚举；结构体和枚举共用一张聚合表（`register_struct`/`register_enum`，`finish_agg` 按依赖顺序算出能否复制、是否要析构），`Vec[T]`、`[]T`、`&T`、`?T`、`T ! E` 等通过线程局部表登记（`vec_of`、`slice_of`、`ref_of`、`opt_of`、`res_of`）。`is_copy()` 决定移动还是复制，`carries_borrow()` 决定是否需要跟踪来源。
- 移动：检查器把被移动的局部变量改写成 `HExprKind::Move`；生成代码时转移后把源**清零**。运行时容器析构接受移走后的零状态；用户 `Drop` 类型另有 `yv_live` 防止重复执行用户析构。零状态可安全清理不表示每种类型都拥有可构造的 Default，例如 Arena 没有 Default。
- 析构：代码生成维护作用域栈，作用域结束和 `return`/`break`/`continue` 前逆序释放；只被借用的临时值（`f().len()`）在语句末释放。
- 移动检查：`FnCx::moved` 按控制流合并（`if` 两支取并集，提前离开的分支不算），循环体再检查一遍。
- 借用：每个局部变量有 `loans`（指向哪些变量，或临时值）。`Pre` 预扫描给语句编号并记录名字的使用位置和所在循环，`live_after` 据此判断视图是否还会被用到。循环里的使用会延长到循环结束。
- 运行时 `runtime/yavo_rt.h`：输出缓冲、panic、整数检查、`yv_string`/`yv_vec`、视图函数、`YV_ALLOC_CHECK` 计数。 新增 `yv_out`（打印和 `format` 共用的输出目标）、文本查询、稳定归并排序、标准输入缓冲、文件读写（含 Windows 的 UTF-16 路径）、启动时的参数转换。
- 枚举是 `{ tag; union { v0, v1, ... } u; }`，结果是 `{ ok; val; err; }`；清理路径接受移走后的零状态。`match` 统一走 `HPat` 模式树：检查器做可用性（usefulness）分析判断穷尽和不可达分支，代码生成成 `if`/`else if` 链；匹配拥有的临时值时，绑定拿走对应部分，其余部分在分支开头析构。只含 `some(x)`/`none`/`_` 的 `match` 仍走原来的 `match_opt`。
- 表达式里的语句块（`catch` 块、`match` 分支块）用 `Gen::outer` 保存外层语句的临时值，跳转时一并释放；`try` 提前返回时，正在构造的结构体字段、向量元素、`sink` 实参通过 `hold`/`release` 记在临时值里，一并释放（V3、V6）。
- 方法：解析器把方法改名为 `Type.m` 放进 `Program::fns`（`FnDecl::owner`），接收者是名为 `self` 的第一个参数；检查器 `method_call` 先查用户方法（`user_method`、`method_on_place`），统一走 `call_fn`。`inout self` 的接收者是 `HExprKind::InoutPlace(HPlace)`（可带字段路径）。C 函数名把 `.` 换成 `__`。
- `Drop`：`types.rs` 的聚合表有 `user_drop`；带 `Drop` 的类型 C 结构里多一个 `uint8_t yv_live`，字面量置 1，析构帮助函数先看标志、清零、调用 `yv_fn_T__drop`，再析构字段。`FnCx::in_drop` 用于 `E0803`。
- 元组：`Ty::Tuple(id)`（`tuple_of`/`tuple_elems`），C 里是成员 `f0`、`f1`…的结构；元素访问复用 `HExprKind::Field`（基类型是元组时下标就是元素号），所以移动、借用来源等规则和字段一致。
- 闭包：`lift_closure` 用新的 `FnCx` 把闭包体检查成独立 `HFn`（名字 `closure.N`，追加在用户函数之后，下标 `n_fns + k`）；捕获由 `closure_free::free_variables` 按词法绑定收集，借用回调的捕获作为前置 `Param`（`FnCx::captures` 记录，用于错误信息），Heap 保存比较器则生成拥有环境。`HProgram::tramps` 记录每个 `sortBy`/`Ord` 排序的适配函数。外层 `Pre` 只记录闭包里的名字使用，不给闭包体的语句编号。
- 比较协议：`Checker::protocols`（按聚合 id 记 `cmp`/`eq` 函数），`protocol_compare` 生成 `Call` 加 `HExprKind::TagTest`；无载荷枚举用 `HExprKind::SameTag`。
- `Box[T]`：`Ty::Box(id)`（`box_of`/`box_inner`），C 里是 `T *`（结构体类内容用 struct 标签写，所以 `?Box[Node]` 能出现在 `Node` 里），NULL 即被移走。
  位置路径里的 `BOX_STEP`（`usize::MAX`）表示“进入盒子”，`field_path` 统一处理字段链；读取用 `HExprKind::Unbox`（像字段一样不能移出）。
  `&Box[T]` 的 C 类型是 `T * const *`（`ref_of` 对指针类型把 `const` 放后面）。
- 可写 `if let`：`match_opt` 对可写根（`var`、`inout` 参数）且载荷不可复制时，绑定类型为 `RefMut`、种类 `BindMut`；独占检查沿用 `&inout` 的规则。
  `inout_arg` 接受字段路径（`InoutPlace`）和 `&inout` 变量（转交其目标）。
- 接口：`Ty::Dyn(id)` 就是 `Box[I]`（`register_iface`），C 里 `{ void *data; const void *vt; }`；每个接口一个 `yv_vt_I`（drop、clone、各方法槽），
  每个 `struct T: I` 生成适配函数 `yv_vtm_K_J` 和 `yv_vt_K`（`HProgram::ifaces`/`impls`）。接口方法的签名放在 `Checker::dyn_sigs`，编号从 `DYN_BASE` 起；
  `call_fn` 遇到这类编号产出 `HExprKind::DynCall`。`Box[T]` 到 `Box[I]` 的转换在 `coerce`/`to_dyn`（`HExprKind::ToDyn`）。
- 泛型（单态化）：`Checker::subst` 是当前的类型参数替换，`resolve_ty` 先查它。实例的函数下标排在 lifted 函数里（闭包现在也登记一个 `Sig`，
  保证“签名编号 = 函数下标”）；`instantiate_fn` 先占位再把函数体放进 `pending`，`check()` 在用户函数之后逐个检查。
  泛型结构体在 `instantiate_struct` 里登记（先登记再解析字段，支持递归），`collect_structs` 之后产生的实例在最外层展开完成后，共用依赖顺序闭合布局、Copy/drop属性和待验约束；`late_structs`按依赖顺序保存，包含合成枚举。
  泛型结构体的方法在第一次调用时按实例化（`user_method` → `inst_of`）。实例的 C 名由 `types::c_safe` 生成（`Stack[String]` → `yv_s_Stack_String_`）。
  推断用不产生诊断的 `peek_ty` + `unify`，看不出类型的实参就要求写类型参数。
- 浮点：`Ty::Float(FloatTy)`；`HExprKind::Float`、`ToFloat`、`FloatToInt`、`Math`；`Method2::TotalCmp`/`ParseFloat`。运行时新增 `yv_out_f64/f32`、
  `yv_f64_total_cmp`、`yv_str_parse_float`、`yv_f2i_*`，并引入 `<math.h>`、`<stdio.h>`。
- 切片：`ExprKind::SliceRange` → `HExprKind::SliceRange`；借用来源规则见 `loans_of`；运行时 `yv_vec_slice`/`yv_str_slice`。
- 解引用（第四批）：`*p` 是 `UnOp::Deref`，检查器读时降为 `HExprKind::Deref`；赋值目标 `*p`（可再接字段）在 `StmtKind::Assign` 里识别，
  路径开头插入 `DEREF_STEP`（`usize::MAX - 1`），代码生成的 `walk` 跳过它、`place_root` 走 `(*p)`。
  期望 `&inout T` 的 `&place` 由 `borrow_mut` 降为 `InoutPlace`（类型 `RefMut`），`loans_of` 对 `InoutPlace` 记根变量及其已有借用（再借用因此能挡住原引用）。
  第十批把 `local_ty` 扩展到顶层返回类型；`LetTemp` 先保存复杂可变接收者，避免重复求值，`mutable_address` 支持字段与 Vec 元素地址，来源保留实际拥有者及 Guard。`String.fromUtf8` 是 `HExprKind::FromUtf8`，`Utf8Error` 在 `LIBRARY_ENUMS` 之后登记为库结构体。
- 并发（第六批）：`types.rs` 的 `Ty::Sync(id)` + `SyncKind`；`ptr_inner`/`ptr_read_only` 让 `unbox`、`field_path`、`mutable_place` 穿过 `Rc`/`Arc`/`Guard`
  （`BOX_STEP` 复用；`Rc`/`Arc` 写入报 `E0101`）。`LocalState` 新增 `guard`（`with` 绑定，`store_loans` 据此报 `E0703`）和 `pinned`（scope 的隐藏局部，
  `check_not_borrowed` 视为活到 scope 结束）。`FnCx::thread_scopes` 是当前嵌套的 scope。接口能力用 `dyn_with_caps`/`dyn_base`/`dyn_caps`（别名 id 共享 C 类型和虚表，
  检查器里按 `dyn_base` 查表）。代码生成：`Gen::spawns` 收集参数结构和 `yv_run_N`，在函数体之前插入；`yv_jrec_K` 在辅助函数之后定义。
- Arena：`Ty::Arena`/`Ty::Id` 共用元素类型登记；C 侧 `yv_arena` 持有槽位向量、free list 和进程内唯一 identity，`yv_id` 是 identity/slot/generation 三个整数。`ArenaRead`/`ArenaWrite` 保留存储与 payload 来源，生成按元素类型区分的槽位及析构帮助函数；身份由原子 CAS 分配，溢出不回绕。
- 模块：入口目录固定导入根，文件独立解析后解析名字与可见性；AST/HIR 的文件表把内部偏移映射回原始文件。诊断与运行时 panic 共用不可变源码映射，验证报告保存完整源图和项目内容哈希；当前仍生成一个 C 文件，未引入分离编译或包依赖管理。

## 6. 约定

- 错误码：规范错误 `E0xxx`（见 `yavo-tests/ERRORS.md`，前端码 `E0010`–`E0018`、`E0020` 已登记）；**合法但未实现的写法一律报 `U0001`，绝不能报 `E0020`**；警告 `W0001`。
- `tests/p0/errors_*.yv` 开头是 `// expect-error: CODE 行:列`。头部每多一行，正文行号整体加一；做法是先写无头文件，用 `yavo check` 取位置，再按头部行数加偏移生成头部。
  现在用 `tools/expect_header.sh compiler/tests/p0/errors_x.yv` 自动完成（去掉旧头部、重跑 `yavo check`、按头部行数加偏移写回）；它记录的是编译器当前的输出，生成后要逐条核对。
- 解析阶段的 `U0001`（parser 报的）会让整个文件不再进入检查器，所以它们只能和别的解析期 `U0001` 放在一起（`errors_unsupported.yv`），不能和检查器的错误混在一个测试文件里。
- 一个特性做完：补实际运行/拒绝回归；每批跑本机与三平台核心固定点、核心/变更用例及原语料扫描。完整Rust、六产物、sanitizer、专项SHA256/ZIP审计每5批或里程碑运行，见 docs/validation-tiers.md；更新验证索引、SH-3剩余项和一屏内交接摘要，沿用已授权远端/CI流程。
- 已解锁的旧写法可能让旧测试失效（例如某行不再报 `U0001`），改测试时保持行列不变，换成仍然成立的用例。
- `tools/expect_header.sh` 默认用 **debug** 版 `yavo`；只构建了 release 时要写 `YAVO=$PWD/target/release/yavo bash ../tools/expect_header.sh ...`，否则会拿旧二进制的输出生成头部。
- 历史批次曾在 `yavo-tests/ERRORS.md` 登记前端通用错误（如 `E0019`）；当前该测试包已冻结，新工作优先复用既有码，不回写历史快照或冻结输入来适配实现。

## 7. 已知限制与保守之处

- 借用检查按语句粒度和语句顺序：`if` 里修改、只在 `else` 里用视图也会报错；`E0305` 不看存储目标之后是否还被使用。第七批已修复 sink 视图容器跨线程的来源漏检，并补组合回归；此前“不会漏报”的表述没有依据。
- 可选值：对可写位置的 `if let`，**不可复制**载荷的绑定可写（`&inout`）；**可复制**载荷仍按值复制，给绑定赋值报 `U0001`。可写绑定还在使用时，原变量的任何使用都报 `E0102`（保守）。
  对 `&inout` 绑定的字段再做 `if let`（`if let l = n.left`）得到只读绑定。`a ?? b` 把 `a` 整体消费。`?? return/break/continue` 只允许作为整个 `let` 初值或赋值右侧。
- `&inout T`：局部变量可写类型并用 `&place` 构造，`*p` 读写；顶层返回携带 `of`，支持可变 Vec 元素。显式 `&inout` 参数、嵌套类型注解和任意下标位置的 `inout` 实参仍未开放（参数用 `inout`）；普通拥有字段保存借用本来违反逃逸规则。
  经 `*p` 存入带借用的值 `U0001`。借用按语句粒度，所以 `println("${q.len()} ${s}")`（`q` 指向 `s`）会多报 `E0102`，要拆成两句。
- `Map`/`Set`：键支持整数、`bool`、`str`、`String`、`Id[T]`，元组键仍未实现；`update` 的值类型限可复制且不带借用。
- Arena：返回 `&inout Arena[str] of a` 的函数只给出来源上界，经该 descriptor 的 remove/getCopy 可能继续借用整个 Arena，因此提前丢弃容器会被 `E0102` 保守拒绝；直接本地 remove/getCopy 能只保留外部 payload 来源。准确放宽需区分存储与 payload 来源，不能按来源类型直接删除 loans。
- 用户模块：已支持根目录相对路径、顶层 `pub`、逐文件作用域、循环导入和跨文件位置；公开类型的成员沿用既有可见性。尚无包依赖与程序锁文件、独立字段/方法隐私规则、分离编译；symlink 模块明确不支持，多文件 `fix` 报 `U0001` 且不写入。
- 标准库导入：已实现成员有 `os.exit`、`os.args`、`io.readAll`/`readLine`、`fs.readText`/`writeText`/`writeNewText`、`math.sqrt/pow/floor/ceil/round/pi/e`，其余报 `U0001`；每个源文件须自行导入。`os.exit` 不运行析构。
- 枚举和结果：不支持字面量模式（`.Num(0)`、`1 =>`）、模式里的命名字段、`if let` 带模式、带载荷枚举的比较、泛型枚举、结构体里的结果字段。
- `Box`：没有 `.clone()`（写 `Box(b.clone())`）、不能打印或比较。
- 接口：已支持 `+ Send`/`+ Sync`；接口作泛型约束只做检查（单态化后直接调用具体方法），没有接口继承、`Self`、默认方法；`struct S[T]: I` 报 `U0001`。
- 泛型：**单态化，函数体只在实例化时检查**——从没被调用的泛型函数完全不检查，同一错误可能在每个实例报一次；结构体字面量要写类型参数（结构体自己的方法里除外）；
  没有泛型枚举、方法自己的类型参数、`Stack[int].make()` 这类在实例上的静态调用。
- 浮点：`%` 和位运算不支持；`1 + 1.5`（两个字面量）报类型不符；浮点打印与解析已由 Windows/macOS 原生 P0 fixtures 执行验证（依赖各自 libc 的 `snprintf`/`strtod`）。
- 切片：没有 `x[a..]`、`x[..b]`；v1 本来就没有可变切片。
- 闭包：支持 `sortBy`/`update` 的不逃逸借用回调和 `Heap.by` 保存的拥有比较器；一般闭包值、用户高阶参数和闭包字段仍未实现。Heap 的 clone 与隐藏捕获跨线程能力暂报 U0001；Deque 未提供索引、切片或迭代接口。
- 元组：不能给元素赋值、不能比较、不能整体打印、不能做 `Map` 键、没有元组模式。
- 格式说明只支持浮点的 `:.N`；`String` 与 `str` 已可直接比较（K1 修订）。
- `Set`：没有集合运算（并、交）、没有 `Set` 字面量里的元素（`[1, 2]` 不能直接当 `Set`）。
- 堆块检查发现不了释放后使用；项目服务器的固定 Zig 仍缺少 ASan 运行时。独立 ASan+UBSan 工作流已建立，当前源码运行结果与第七批的 TSan 历史证据见 `history/handoff-batches-2026-11-19-to-21.md`（原第 12、17 节）。原生 CI 新增 Windows x86-64/macOS arm64 选定套件；Linux aarch64、Windows aarch64、macOS x86-64 仍只有交叉编译与文件格式证据。
- **栈溢出（V14）**：P-STACK 依赖信号备用栈（Linux/macOS）或向量化异常（Windows，已执行原生 P0 panic fixture）。故障地址判定用线程栈顶与最大长度（主线程取 `RLIMIT_STACK`）；含用户 `Drop` 或接口值的深层 `Box` 结构仍递归析构，极深时会以 P-STACK 结束。
- 并发：`spawn` 只接受具名函数调用，可变借用（包括泛型元组中嵌套的 `&inout`）暂报 `U0001`；`Join` 不能写出类型名或移动（`U0001`）。规范已定义 inout 线程参数与公开 Join，属于实现缺口。
  容器递归克隆遇到不可克隆资源现已在检查期拒绝；用户 `Drop` 类型的自动逐字段克隆报 `U0001`，须显式构建资源或逐元素调用用户方法。
  当前接口集合的克隆检查遍历本编译单元所有具体实现；未来分离编译需要显式传递该保证。`&b` 不会把 `Rc[T]` 转成 `&T`（规范只对字段、方法、下标投影）。
- 共享的 Claude 文档仍是 v0.4；以仓库 `docs/` 为准。

## 8. 一致性测试里的卡点

当前 **124 通过、0 判错、3 不支持、0 未运行、2 被后续决定取代**。P1 为 81 通过、2 superseded；P2 为 20 通过、1 不支持；P3 为 23 通过、2 不支持。完整阶段承诺仍需 history 中“完整 v1 目标”清单的功能与证据。

| 卡点 | 测试与状态 |
| --- | --- |
| 锁定 Zig 缺少可链接 ASan 运行时；ASan+UBSan 能力探针失败 | T-GR9、T-P3、T-R2：unsupported |
| TSan | 有负例数据竞争检测证明；要求该配置的场景实际单独运行，不能替代 ASan |

第十批解锁 T-O5、T-V3、T-GR8 和 T-S3；第十一批新增 Arena/模块实现回归，冻结 129 项统计保持不变。运行器已接入 run-allowed、run-exit、故障注入和 sanitizer 分开构建；缺少平台或插桩能力会保留明确状态。

## 9. 计划表

| 序号 | 任务 | 状态 |
| --- | --- | --- |
| 1–10 | 可选值、Map、导入、枚举与结果、方法/Drop/接口/Box、`*p`/`&inout T`、浮点、切片、泛型 | 已完成（第一至第四批） |
| 11 | `yavo fix` | 已实现保守修复与候选补丁；V2 修订后 `v.push(v.len())` 本身合法；多文件 fix 仍报 U0001 |
| 12 | P3 并发 | 已实现主要路径；公开 Join / spawn inout 仍缺 |
| 13 | `yavo verify` | 已实现；审计未实现，总体 `not_verified` |
| 14–15 | Arena/Id；多文件源模块 | 已实现；包依赖与程序锁文件待做 |
| 已落地 | 自举固定点 | `67794d9`：引导子集编译自身，stage2.c = stage3.c，335/335 例，stage2 与 stage1 全用例一致（history 原第 11 节） |
| 已落地 | Result 与真实词法传播 | 第二十九批：372 个自举用例，用户 Result/try 与拥有型 Diagnostic；真实 lexer 正常返回清理门（history 原第 13 节） |
| 已落地 | Copy Optional 与原地退栈 | 第三十批：439 个自举用例、14 处 pop 替换五个 helper；run 45345384747 六项成功并完成三平台归档审计（history 原第 14 节） |
| 已落地 | for 与真实遍历 | 第三十一批：490 例，range/Copy Vec for，四处真实迁移（第 11 节） |
| 已落地 | 插值与 format | 第三十二批：547 例，四处真实迁移，修复 Rust 输出片段借用缺陷（第 12 节） |
| 冷启动实验 | 五轮 | 第五轮两语言各 24/24 首编、公开、隐藏及结构通过；受控操作/时间比 1.0455/1.2051，token 缺失；4 会话、12 题（第 22 节） |
| 已落地 | 三平台 CI | `073003d` 的 run 45002067581 六项全通过：Linux 全量、Windows/macOS 选定原生套件、独立 ASan+UBSan，以及两项实验检查（第 23 节） |
| 已落地 | 第五项 CI | `0bad3d2` 的 run 44996118634 通过，核验 1,344 条判定、96 个源码阶段、16 项结构审查和冻结题包 |
| 已落地 | 第六项 CI | `073003d` 通过 33 项执行器、25 项 lab/audit/freeze、11 项裁判/汇总场景，以及 94 个准备文件和 112 个独立 oracle 输入；真实启动仍 blocked |
| 准备完成，资格 blocked | 第六轮文档对照 | 短卡/索引、逐请求计量执行器、8 题与 112 个输入已准备；0 受试会话，须先获得真实 usage 资格 |

批次与用户约定的历史（“可用”三批、第四到第六批）见 `history/handoff-batches-2026-11-19-to-21.md`。

## 10. 下一个会话的第一步

1. 核对Git与第53批最终CI，先读第1、32、33节、[验证索引](compiler/validation/batch53-delivery-2026-11-28.json)、[能力规划](docs/subset-planning.md)和[SH-3剩余项](docs/sh3-roadmap.md)。语义提交cc81bca、警告/RSS修正1242a2c、Windows编码修正8710c54、Full预算修正dca2d52；第51批状态保留在第31节与history/handoff-batch51-summary.md。
2. **先修stage0 Match结果借用来源传播。** 以patterns53/CONTRACT.md中的三份原稿及借用来源审查为回归，补局部/拥有临时值逃逸与参数来源标注检查；selfhost已有保守拒绝不放松。
3. 下一步推进含拥有型的完整元组及组合载荷，实施前按最终blocker索引确认范围。当前已建模全阻塞集合的候选：泛型/接口/方法及泛型构造14路径/8模块图，完整元组与组合9/5，仅Copy元组Vec为6/2；各入口仍有未建模语义unknown，以上均非已证实覆盖增量。保留原622路径及源码字节，用最终stage2复扫核销收益。
4. 标准Error专用match已并入唯一matchValue及共同Pattern/variant矩阵，保留名义类型与ABI适配；Utf8Error仍为struct。后续模式能力在共同实现扩展，不能恢复两套。第52批hex修复及原稿恢复、历史freeze/amendment继续保留。
5. 第54批默认Core；仅实际布局/所有权里程碑才触发额外Full，第55批仍按周期Full。macOS/Windows选定Rust套件、Windows两个I/O场景及RSS缺口见第32节。成本试验待可运行的独立agent及真实usage计量，未解阻前不得把源码重放计为新受试会话。

正式门槛按`docs/plan.md`：配对通过率差单侧95%下界至少−5个百分点，单位成功交付成本较Rust低至少20%并独立复现；运行基准几何均值不超过C的1.5倍。小程序编译P50≤200ms、Linux小程序strip产物≤250KB分别验收；第52批小程序P50约206–221 ms尚未达标。第53批自编译前端P50为5次采样，后端为单次观测，不能替代小程序目标；成本token/金额仍缺真实usage。

## 历史批次（已移出）

第六至第十一批在 `history/handoff-batches-2026-11-19-to-21.md`；第十二至第二十六批（原第 18–31 节：构建缓存、第三到第五轮实验、CI、计量执行器、PCH、SH-1 各批）在 `history/handoff-batches-2026-11-21-to-23.md`。
第二十七至第三十批（原第 11–14 节：引导子集固定点、首个 CLI 与 stage2 sanitizer、Result、Copy Optional/pop）在 `history/handoff-batches-2026-11-23-to-24.md`。

## 11. 第三十一批：for 与真实遍历迁移（2026-11-24）

- AST 追加 ForRange/ForEach，复用 name/expr/target/body 池。range 支持 int/byte 半开区间、双向字面量上下文、空/逆向/极值；两个端点在新 loop frame 前物化，头部 catch break/continue 归属外层循环。C for 第三子句步进，有限循环保留零次路径。
- Copy Vec 支持名称及括号形式的局部、普通参数和 inout 参数；元素限 int/byte/bool/非拥有 struct/enum。独立 iterationLocks 防止遍历根的写入、push/pop/reserve、替换、take、移动和 inout 调用；嵌套退出仅撤销本层锁，所有权回放保留循环变量和锁。循环头拥有临时值在外层 C 作用域关闭前释放。
- 四处迁移：lexer_test 的 32 次 token 构造、512 个前导零、16 轮 Diagnostic 清理，以及 parser.store 的 Vec[int] 复制。结构复核要求三个受影响函数除这些机械替换外保持原文，输入字符串及断言原样。
- 独立对照发现 Rust For lowering 延迟读取 local/field/byte 起点。仅新增 self.bind(start.ty, &a)，在右端副作用前快照；新增 compiler/tests/p0/run_for_range_capture.yv。旧 Debug/Release 的 local/field/index/byte/cached 和为 0/0/6/0/6 并 P-ASSERT；修后五项均为 6、exit 0。原失败与修后证据保留在本批 oracle。
- 52 项本批语料包括 17 run、25 reject、10 unsupported；旧 for fixture 原样晋升，净新增 51。总表 490 = 144 run + 28 panic + 243 reject + 61 unsupported + 14 shared unsupported；172 个可执行输入。修后 Rust 独立 oracle 34 次运行通过。字段/临时/拥有/可变借用/双绑定集合/slice/Map/Set 保持 U0001；双绑定 range 为 E0020，不可迭代标量为 E0001。
- 本机回执 selfhost-for-2026-11-24.json：490/490、12/12、0 skip，stage2/stage3 C 685,990 字节、Linux 二进制 321,368 字节分别一致；真实 lexer 两模式通过。修后完整 Rust Debug/Release 各145/0/1，冻结规格124/3/2；生成程序 sanitizer 输入为173（172 fixtures + lexer），实际 GCC 门由本批 CI 提供。
- 实现 `046ccc6` 的 [run 45354873591](https://github.com/msly/yavo/actions/runs/45354873591) 六项全过；三平台各490/12/0、平台内C/二进制固定点、真实lexer与CLI各213次执行通过。Linux GCC生成程序173、stage2自编译及490checks/172emits/8坏输入通过。三份原生归档复核44,165文件、25,476嵌入流，837个本机输入绑定到提交；详见[原生索引](compiler/validation/batch31-native-2026-11-24.json)，原本机回执历史字段未改。

## 12. 第三十二批：插值与 format（2026-11-25）

- 基线 `08f19fa`。lexer 把含 `${` 的字符串拆成 StringStart / Text / InterpolationStart … InterpolationEnd / StringEnd 记号序列；片段内表达式就地重新词法分析（保留原文件偏移、行列），嵌套上限 128。片段内的词法错误存为 DeferredError 记号，解析到该处才报告，从而与 Rust 的报错先后一致。格式说明符为 FormatSpec 记号；`:.N` 用于非 float 报 E0001，其他说明符 U0001。
- parser 新增 `Interpolated` 表达式与 `Program.stringParts`；括号包裹的裸插值不是消息参数（E0001），与 Rust 一致。codegen 的 `messageWrites` 先把所有片段求值进 g.out，再把写出代码集中追加；String 片段以借用描述符快照，并在整条消息期间锁住其根。format 的结果只在全部片段成功后才登记为临时值，避免后续片段 try 时清理未声明的结果。
- 真实迁移四处：support.report 的完整诊断行、codegen.temporaryName、localName、lineColumn；诊断与生成 C 中对应字符串保持逐字节不变（固定点与全用例 stage1/stage2 一致即为证明）。其余 join/decimal 调用未改。
- 接手时的偏差与修正：上一会话的实现在 lexer 里写了 `tokens[head].end = …` 和 `tokens[marker].extra = …`，即给拥有型 Vec 元素的字段赋值——stage0 接受但超出引导子集，stage1 编译自身时报 U0001，固定点断开，全部 559 项失败。修正为不回写已入栈的记号：StringStart/StringEnd 只覆盖各自的引号；删掉只写不读的 `Token.extra`，DeferredError 紧跟在片段内记号之后。lexer_test 两处断言相应改为 `end == 3` 与 `fault == marker + 1`。此后 559/559 通过。
- Rust 修复见第 1 节；本批独立定标材料在 `selfhost/tests/evidence/batch32-format-oracle/`（58 例：16 run、36 reject、4 unsupported、2 shared；原 `unsupported_interpolation` 原字节晋升为 `run/interpolation_basic.yv`）。这是按旧流程生成的最后一份 oracle 包。
- 验收（新流程）：本机自举 547/547、12/12、0 skip，stage2/stage3 C 727,751 字节、Linux 二进制 339,512 字节一致；Rust Debug/Release 各 145/0/1、冻结 124/3/2。CI：`cc21ae5` 的 [run 45533511159](https://github.com/msly/yavo/actions/runs/45533511159) 五项成功、Windows 作业被后续推送取消；包含本批全部改动的 `1708d4b` [run 45535558990](https://github.com/msly/yavo/actions/runs/45535558990) 6/6 成功（含 Windows 上的 Rust Debug/Release 与 selfhost）。

## 13. 第三十三批：源模块（2026-11-25）

- 基线 `cc21ae5`。词法：新增 `lexInto(source, path, &tokens)`，多个文件共用一个 token 向量，每个文件以自己的 Eof（文本为路径）结尾；`fail` 从出错 token 向后找到所属文件的 Eof 取路径，单文件行为不变。token 新增创建时写入的 `lineBase`（前面各文件的行数之和），生成程序的运行时位置使用程序级行号，并在多文件时输出与 stage0 相同的 `yv_source_entry` 源文件表，panic 因此报在模块原文件。
- 解析：`parse` 拆为 `startParse`/`parseFile`/`finishParse`；Function/TypeDecl 记录 `file` 与 `public`；`SourceFile` 记录每个文件的首 token、std 导入与模块导入区间；`ModuleImport` 记录别名与路径前缀，文件号由加载器回填（Copy 元素，可在子集内写回）。别名在同一文件内重复报 E0011，与本文件顶层函数/类型同名报 E0011。类型位置的 `m.T` 以模块 token 为名、后随 `.`；表达式里的 `m.T{...}` 把模块 token 存在 Construct 的 extra。
- 加载（main.yv `compile`）：以入口文件所在目录为根（同时识别 `/` 与 `\`），按模块路径（`a/b`）去重、广度优先；入口自身的路径键是其文件名去掉 `.yv`，所以自导入与循环导入都复用已有文件号。读不到文件报 E0010（位置在导入别名），模块里的词法错误以模块路径报告。
- 名字解析：无限定调用只看本文件的函数；`m.f()` 需要 m 是本文件的导入且 f 为 pub；类型短名先找本文件，再找导入模块中唯一的公开类型（二义 E0010）；`m.T` 当值是 E0001；局部变量遮蔽模块名。只有入口文件的 `main` 是程序入口，模块中的 `main` 是普通函数。函数、类型的 C 名称本来就按下标编号，跨文件同名不冲突。
- 用例 21 个（`selfhost/tests/modules/`）：run 4（basic 含子目录与传递使用、cycle 含互递归/菱形/自导入、scopes 含同名类型/函数/局部遮蔽/模块 main、owned 含 String/Vec/inout/Result/per-file `use std/{os}`），panic 1（模块中除零，位置为 math.yv），reject 15，unsupported 1（`use` 在其他项之后）。所有错误码先用 stage0 实测；`modules_duplicate_in_module` 中 stage0 先报入口里的 E0010、随后报 E0011，selfhost 首错即停报 E0011。
- 验收：本机 568/568、12/12、0 skip，stage2/stage3 C 783,814 字节、Linux 二进制 365,864 字节一致。未改 Rust。
- 编译器自身改为模块（单独提交，决定 28）：`/tmp` 下的脚本把跨文件调用改成 `模块.函数(...)`（codegen 541 处、types 47、parser 24、main 15、lexer_test 3、lexer 2），跨文件使用的项补 `pub`，各文件补 `use`；main.yv 的局部 `parser` 改名 `state` 以免遮蔽模块名。bootstrap.py 把 `COMPILER_PARTS` 与 lexer_test.yv 原样复制到 `run-*/selfhost-src/`，只交入口文件；回执的 `compiler_bundle`/`lexer_unit_bundle` 保留键名，新增 `directory`，`path` 指入口。`tools/ci/selfhost_compiler_sanitize.py` 与 `selfhost_sanitize.py` 的拼接字节核对改为逐文件核对（本机无 GCC，靠 CI 验证）。模块用例的非入口文件纳入 `fixture_modules` 输入哈希。改后本机 568/568、12/12，stage2/stage3 C 785,468 字节、二进制 366,936 字节一致。
- CI：模块功能 `1708d4b` 的 [run 45535558990](https://github.com/msly/yavo/actions/runs/45535558990) **6/6 成功**：Linux x86-64（Rust 全量、selfhost 568 例、test-summary、stage2 ASan/UBSan）、Windows x86-64、macOS arm64 原生均通过，模块路径在 Windows 分隔符下正常。编译器改为模块的提交 `636f84a`：[run 45539950828](https://github.com/msly/yavo/actions/runs/45539950828) 成功。注意工作流 `cancel-in-progress: true`，同分支新推送会取消进行中的运行，推送前先等上一次运行结束。


## 14. 第三十四批：借用返回（2026-11-25）

- 基线 `636f84a`。目标是解除 examples/test-summary 的首个阻塞（`-> Vec[str] of line`、`-> str of raw`）。本批覆盖 `-> str of …`；`Vec[str]` 留给下一批。
- 解析：`of name` / `of (a, b, …)` 跟在返回类型后，与 stage0 一样接受任何词（含 `static`、`self`、关键字），检查时才解析为参数；非词报 E0020。Function 新增 `sourced/sourceStart/sourceCount`（名字记号存在 Program.lists）。
- 签名规则（函数体之前检查，同 stage0 的 check_ret_of）：返回 str（或 ok 为 str 的 Result）未写 `of` 报 E0302；名字不是参数报 E0010；ok 为 str 的 Result 写了 `of` 报 U0001；`of` 用在不带借用的返回类型上照常接受。
- 来源模型：子集里持久的 str 只指向参数或静态数据（拥有 String 的视图是 transient，不能绑定），所以 Local/Value 各加一个 `sources` 位掩码，第 k 位是第 k 个参数，静态数据没有位。字面量 0；str 参数 `1 << k`；切片继承；赋值替换。if 按可落下的路径合并（与 moved 状态同一判断），break/continue 的来源记在与 `exits` 平行的 `sourceExits`，循环用 replayBody 重放到入口状态不再增长，退出状态 = 入口不动点 ∪ break。参数超过 62 个且需要位时报 U0001。
- 返回检查（O2）：非 transient 值的来源须 ⊆ `of` 列出的参数；transient 值指向拥有局部或临时值报 E0303，指向 String/inout 参数时未列出报 E0303、列出报 U0001（stage0 接受）。调用方按被调函数的 `of` 合并对应实参的来源；对应实参是拥有 String 或 transient 时结果是同一根的 transient（不能绑定，输出期间锁根，所以 `"${first(owned)} ${change(&owned)}"` 报 E0102）；两个不同根报 U0001；`of` 指向 inout 实参报 U0001。
- O4：给 `inout str` 参数赋值时右值来源必须为 0（只能是静态文本），否则 E0306，与 stage0 相同（连 `s = s[1..2]` 也拒绝）。这顺带堵上了接手前 selfhost 接受 `fn set(s: inout str, b: str) { s = b }` 而 stage0 拒绝的差异。
- 顺带修复：replayBody 的探针没有复制 `g.file`，在非入口模块里重放会按入口文件解析无限定调用。此前 moved 重放几乎总会以 E0402 结束所以没暴露，本批的来源重放通常会成功，`modules_borrowed` 用例覆盖了这一点。
- **Rust stage0 缺陷（决定 27）**：loans 按最后一次写入记录，if/match/catch 之后不合并，循环也不把后面写入的来源带回下一轮。`if c { t = b } else { t = a }`、循环里先 `return t` 后 `t = b`、`t = u; u = b` 链式传递、只在 continue 路径上写入等都被接受；实测 `pick("lit", temp.toString())` 返回已释放内存（打印出后来分配的字节）。修复（check.rs）：新增 `Loans` 快照/恢复/合并，if、两种 match、catch、`?? return` 与 moved 同处处理；loop_body 重放到 loans 不再增长（上限 256 轮），重放中保留 E0402/E0303/E0305/E0306/E0102/E0703。新增 `compiler/tests/p0/errors_loan_paths.yv`（9 处，旧 stage0 只报出其中 break 那 1 处）与 `run_loan_paths.yv`（合法流程仍通过，Debug/Release 堆检查干净）。
- 用例 30 个：run 3（`borrowed_return_basic`、`borrowed_return_flow`、`modules_borrowed`），reject 22（E0302/E0010/E0020/E0303 各类/E0102/E0306 四类），unsupported 5（String 参数来源、inout 来源、持久视图、ok 为 str 的 Result、两个拥有视图）。全部先用修复后的 stage0 实测；其中 7 个拒绝在旧 stage0 上会被接受。
- 编译器自身迁移：`integerOperation` 的运行时函数名改由 `checkedStem`/`wrappingStem`（`-> str of static`）给出，不再为每个运算符分配 String；生成的 C 逐字节不变。
- 验收：本机 598/598、12/12、0 skip，stage2/stage3 C 818,715 字节、Linux 二进制 381,784 字节一致；Rust Debug/Release 各 145/0/1，冻结 124/3/2。CI：`01c7856`（Rust 修复）与 `b6694a7`（本批）一起推送，[run 45558307665](https://github.com/msly/yavo/actions/runs/45558307665) **6/6 成功**：三平台 Rust Debug/Release（含修复后的 loans 检查与新 p0 用例）、selfhost 598 例与固定点、test-summary，Linux stage2 ASan/UBSan。

## 15. 第三十五批：Vec[str]（2026-11-25）

- 基线 `f3fac89`。目标是 test-summary 的 `fn fields(line: str) -> Vec[str] of line`；该函数原样放进 `run/vec_str_basic.yv`。
- 类型：`types.vector` 放行 str 元素；新增 `carriesBorrow`（str 或 `Vec[str]`），字段与错误类型里出现即 E0301（与 stage0 相同），参数、签名 E0302 检查、返回检查与调用合并都改用它。
- 来源：`Vec[str]` 局部的位掩码是元素来源的并集。`push`、`v[i] = s` 合并；整体赋值替换；移动（修正了 `takeValue` 移动拥有值时丢失来源）、`take`（被清空的位置保留来源，同 stage0）、`clone` 保留；字面量取元素并集；元素读与 `for` 绑定继承容器来源（`for` 现在允许 str 元素）。元素来自拥有 String 的视图时 U0001。
- 调用：列在 `of` 中的实参若是元素为 Copy 的 Vec，贡献其来源；其他拥有值（String、`Vec[String]`、拥有结构体）或 transient 视为语句内视图；结果为 `Vec[str]` 时这种视图 U0001。
- O4 与 inout：`storeSources` 统一处理三种写入。`inout` 参数只能接收静态文本（E0306）；`out.push(out[0])` 报 E0403（同 stage0）；只要还有别的局部指向该 inout 参数就报 U0001。stage0 按活跃性判断（不再使用则接受、仍使用则 E0102），U0001 对两者都安全。这关掉了第三十四批遗留的差异：子集曾接受 `let t = s; s = "x"; println(t)`（`s: inout str`），stage0 报 E0102。
- **Rust stage0 缺陷（决定 27）**：调用点 `recv_loans` 对 String/结构体以外的实参只取元素借用。`fn first(v: Vec[String]) -> str of v { return v[0][0..1] }`、`fn head(v: Vec[int]) -> []int of v` 的结果实际指向实参存储，`owned = [...]` 后仍可使用，实测打印乱码。修复：拥有堆内存的实参按存储借用记录（局部/字段/下标取 storage_loans，临时值记 Temp）；只有元素为 Copy 的 Vec 且返回类型的借用全是 `str`（新增 `only_text_borrows`）时保持只取元素借用，所以 `let s = first(words); words = []` 仍合法。新增 p0 `errors_owned_view_args.yv`（3 处，旧版只报出结构体那 1 处）与 `run_text_vector_views.yv`（合法用法，Debug/Release 堆检查干净）。
- 用例：新增 25 个（run 1、reject 18、unsupported 6），全部先用修复后的 stage0 实测；旧的 `unsupported_vec_str_element`（`["first", "second"]`）原字节晋升为 `run/vec_str_literal.yv`，记入 promotions。约 100 个探针上子集与 stage0 无“stage0 拒绝而子集接受”的情况。
- 编译器自身没有为绕开 `Vec[str]` 写的变通代码（`main.yv` 的模块路径是拼出来的拥有字符串，lexer_test 的 `Vec[String]` 是有意测试清理），本批无迁移。
- 验收：本机 623/623、12/12、0 skip，stage2/stage3 C 826,223 字节、Linux 二进制 386,344 字节一致；Rust Debug/Release 各 145/0/1，冻结 124/3/2。CI：`fbbffb0`（Rust 修复）与 `7825d08`（本批）一起推送，[run 45567225110](https://github.com/msly/yavo/actions/runs/45567225110) 的三个原生作业都在 setup 步骤失败（日志需管理员权限，本机按 CI 方式复现 setup 全部通过）；随后包含本批的下一次推送 `0db8fb7` 的 [run 45571423128](https://github.com/msly/yavo/actions/runs/45571423128) **6/6 成功**，三平台 setup、Rust 全量（含本批 stage0 修复与 p0 用例）、selfhost 与 test-summary 均通过，确认前一次是环境问题。

## 16. 第三十六批：跳转式 ??（2026-11-25）

- 基线 `2c01ceb`。目标是 test-summary 72 行 `let value = word.parseInt() ?? return err(...)` 的解析期阻塞（`parseInt` 本身属于 str 方法组，留给后续）。
- 解析：`??` 右侧遇到 `return`/`break`/`continue` 时生成新表达式 `Jump`（记号为关键字，`left` 为返回值或 -1）；`return` 后紧跟换行、`}`、`)`、`,` 或文件结尾时无值，同 stage0 的 `jump()`。
- 位置规则（同 stage0）：只能是 `let` 的整个初始值或 `=` 赋值的右侧，生成器用 `jumpExpr` 标记允许的表达式 id，`a ?? b ?? return` 沿右侧链传递；加括号、实参、运算式、复合赋值报 U0001（stage0 也是 U0001，记为 shared_unsupported）。
- 生成：把 `return` 语句与 `break`/`continue` 语句的生成抽成 `returnStatement`、`loopExit`，语句与跳转分支共用（抽取后已有用例生成的 C 逐字节不变）。跳转分支放在 `if (!x.has) { … }` 中，结束后恢复分支前的 moved 与来源状态。
- 顺带修复第三十四批遗留的子集差异：三处 `catch _ { … }` 块（用户 Result 与两个标准库调用）执行后只恢复 moved 状态，没有恢复来源状态。块里 `t = a; return a` 之后 `return t`（`of a`，`t` 仍指向 `b`）会被子集接受，stage0 报 E0303；上一版 stage1 实测接受，现已拒绝（`catch_block_sources`）。
- 编译器自身迁移：`types.importedFile` 改返回 `?int`；`qualifiedType` 用 `importedFile(...) ?? return -1` 代替 `if module < 0 { return -1 }`，`moduleOf` 用 `?? -1` 保持原接口。stage1 编译自身因此必须正确处理跳转式 `??`。
- 用例：新增 14 个（run 1、reject 9、shared_unsupported 4），旧的 `unsupported_optional_coalesce_return/break/continue` 原字节晋升为 `run/optional_coalesce_*.yv`。
- 验收：本机 637/637、12/12、0 skip，stage2/stage3 C 836,154 字节、Linux 二进制 390,648 字节一致；本批未改 Rust，Rust 全量沿用第三十五批结果（各 145/0/1，冻结 124/3/2）。CI：`0db8fb7` 的 [run 45571423128](https://github.com/msly/yavo/actions/runs/45571423128) **6/6 成功**（Linux x86-64 含 stage2 ASan/UBSan、Windows x86-64、macOS arm64；同时覆盖第三十五批）。

## 17. 第三十七批：只读 []T 参数（2026-11-25）

- 基线 `37d358f`。目标是 test-summary 76 行 `fn declaredCounts(words: []str, line: int)`（实参为 `Vec[str]`）。
- 类型：`BasicType.Slice`；解析 `[]T`（元素为单个原子类型，容器/Optional/Result 元素 U0001）；解析期只接受 int/byte/bool/str/Copy 命名类型元素，拥有元素 U0001。`cType` 为 `yv_vec`，不拥有，`carriesBorrow` 为真（字段/错误类型 E0301，返回需 `of`）；`same` 把 `os.args()` 的 `Args` 视为 `[]str`。
- 操作：下标读走 Copy 路径并继承来源；`len`；`for` 遍历；写元素/`push`/给参数赋值 E0014，`var` 切片局部写元素 E0101（同 stage0）；比较 E0501、打印与插值 E0001 沿用通用路径。
- 调用：形参为 `[]T` 时 `Vec[T]` 实参直接传描述符（调用期间锁根）；字面量不按切片元素类型推断（stage0 报 E0001；本批曾误加推断导致子集接受 `total([1, 2, 250])`，已撤销并做成拒绝用例）。列在 `of` 中的 `Vec` 实参被转为切片、或结果本身是切片时，结果视为指向该 Vec 的存储（与 stage0 第三十五批修复后的 SliceOf 行为一致），绑定为局部时 U0001。
- 不支持（U0001）：`let ys: []T = v`、返回 `Vec` 当切片、子切片、`toVec`、拥有元素切片、`inout []T` 参数；`clone` 两边都是 U0001。
- 编译器自身迁移：`contains`、`restoreState`、`restoreSources`、`joinSources`、`sourcesGrew`、`iterationSources` 与 parser 的 `store` 改为 `[]T` 参数（`joinStates` 用 `clone`，保持 Vec）；用户程序生成的 C 不变。
- 用例：新增 26 个（run 1、panic 1、reject 16、unsupported 7、shared_unsupported 1）；约 160 个旧探针无回退。
- 验收：本机 663/663、12/12、0 skip，stage2/stage3 C 849,712 字节、Linux 二进制 394,552 字节一致；本批未改 Rust（Rust 全量沿用第三十五批：各 145/0/1，冻结 124/3/2）。CI：`0889cb8` 的 [run 45576210191](https://github.com/msly/yavo/actions/runs/45576210191) **6/6 成功**（Linux x86-64 含 stage2 ASan/UBSan、Windows x86-64、macOS arm64）。

## 18. 第三十八批：str 查询方法（2026-11-25）

- 基线 `40547b5`。目标是 test-summary `main.yv:18` 的 `arg.startsWith("-")` 及 parser.yv 的 `split`/`endsWith`/`parseInt`。
- selfhost：`textQuery` 处理 str/String 接收者的 `startsWith`/`endsWith`/`contains`（Bool）、`find`/`parseInt`（`?int`，`sh_optional_int`）、`split`（`Vec[str]`），C 与 stage0 同用 `yv_str_starts/ends/find/split/parse_int`。实参个数错 E0012，实参非文本 E0001（String 实参取视图）。`split` 结果来源随接收者：str 接收者继承来源位（可返回 `-> Vec[str] of text`，元素也可按来源返回；未列来源 E0303）；String 或临时接收者的结果是语句内视图，绑定为局部 U0001（stage0 对临时 String 报 E0305、绑定后修改报 E0102，子集一律 U0001）。
- 求值顺序：实参先于接收者文本被读取，所以实参求值期间锁住拥有型接收者（经 inout 修改报 E0102，同 stage0 修复后行为）；str 局部接收者的槽也被守护，实参经 inout 改写它时 U0001（stage0 接受）。
- **Rust stage0 缺陷修复**：`method2` 在求值单实参的文本方法（`startsWith`/`endsWith`/`contains`/`find`/`split` 等）实参前没有持有接收者，`owned.startsWith(grow(&owned))` 通过检查，生成的 C 在实参扩容 String 后读旧缓冲区（释放后使用）。现在实参求值期间以 `hold_call_argument` 持有接收者，报 E0102。P0 回归 `errors_text_method_receiver.yv`（startsWith/endsWith/contains/find/split 五处 E0102）。
- 编译器自身迁移：`main.yv` 的 `.yv` 后缀判断改为 `path.endsWith(".yv")`。
- 用例：新增 12 个（run 1、reject 7、unsupported 2、shared_unsupported 2）；无旧 unsupported 用例被提升；约 200 个旧探针无回退。
- 验收：本机 675/675、12/12、0 skip，stage2/stage3 C 864,824 字节、Linux 二进制 406,680 字节一致；Rust Debug/Release 各 145/0/1，冻结 124/3/2。CI：`72cafa1` 的 [run 45586217122](https://github.com/msly/yavo/actions/runs/45586217122) **5/6**：Linux x86-64（含 stage2 ASan/UBSan）、macOS arm64 与三个独立作业成功；Windows x86-64 在 setup 步骤下载 95 MB 工具链时速度约 60 KB/s，约 20 分钟后被终止（环境问题，未进入测试）。服务器上的令牌没有 actions 写权限（rerun 返回 403），后由第三十九批 `aa3097d` 的 6/6 覆盖（见第 19 节）。

## 19. 第三十九批：遍历拥有元素（2026-11-25）

- 基线 `919c42f`。目标是 test-summary `main.yv:31` 的 `for path in paths`（`Vec[String]`）。
- selfhost：`for x in v` 的元素可以是 `String` 或拥有型结构体（其余拥有元素如 `Vec`、Optional 仍 U0001）。循环变量是元素的只读视图（`Local.element`，按 borrowed 处理：不 drop、不可移动），C 中按值复制描述符；被遍历的 Vec 在循环内加 iterationLock。规则与 stage0 定标一致：移动元素（push、赋值、结构体字段、返回）E0404，修改/赋值/`&x` E0014，移动元素的字段 E0401，循环内 push 或移动该 Vec E0102，`let s: str = x` E0001。stage0 接受而子集 U0001：`let y = x`（stage0 生成第二个只读别名）、遍历临时 Vec、返回元素的视图（如 `x.split(",")`）。
- **子集缺陷修复**：第三十六批的跳转式 `??` 回退分支里创建的拥有型临时值（如 `?? return err(format(...))`、`?? return err("x".toString())`）在分支内清理后仍留在语句的临时列表中，分支后再次 drop，生成的 C 引用未声明的变量，无法编译。现在分支结束时丢弃这些记录。旧用例未覆盖，新增 run 用例 `optional_jump_owned_fallback`。
- test-summary 里程碑：把 parser.yv 的两个 Map 临时换成 `Vec[String]`（`has` 改为恒假，`set` 改为 `push`）后，selfhost `check` 通过，`emit-c` + zig 构建的程序与 stage0 构建在 `tests/cases.json` 的 70 个可在本机执行的场景（跳过需要仓库文件与目录输入的 2 个）及两份归档 R4 日志上 stdout/stderr/退出码逐字节一致（`YAVO_ALLOC_CHECK=1`）。差分脚本思路：逐场景建临时目录写入 `files`，分别运行两个二进制比较三元组。
- 编译器自身：没有可迁移的写法（`Vec[String]` 只有 main.yv 的 `keys`/`paths`，循环需要下标）。
- 用例：新增 18 个（run 3、reject 11、unsupported 4），并把 `unsupported_for_owned_string`、`unsupported_for_owned_struct` 原样提升为 run（`for_owned_string`、`for_owned_struct`，记录在 promotions）；约 220 个旧探针无回退。
- 验收：本机 693/693、12/12、0 skip，stage2/stage3 C 868,714 字节、Linux 二进制 407,544 字节一致；本批未改 Rust（沿用第三十八批：各 145/0/1，冻结 124/3/2）。CI：`aa3097d` 的 [run 45594410475](https://github.com/msly/yavo/actions/runs/45594410475) **6/6 成功**（Linux x86-64 含 stage2 ASan/UBSan、Windows x86-64、macOS arm64），同时补上第三十八批 Windows 未跑完的覆盖（`aa3097d` 包含其全部代码）。

## 20. 第四十批：Map 与 test-summary 自举构建（2026-11-25）

- 基线 `fd7333f`。目标是 test-summary parser.yv 101–142 行的两个 `Map[String, int]`。
- selfhost Map：类型 `Map[String, V]`（`BasicType.Map`，V 为 int/bool/byte；其他键类型、`str` 键、拥有值或枚举值 U0001），`[:]`（`ExprKind.EmptyMap`，需要期望类型，否则 E0001；也可作结构体字段默认值），方法 `set`（消费 String 键，键先于值取走，同 stage0：`m.set(k, m.getCopy(k) ?? 0)` 报 E0402；接收者预留期间修改它报 E0403）、`remove`/`getCopy`（`?V`）、`has`（str 或 String 查询）、`len`、`clone`；可作局部、参数（只读/inout）、返回值、Result 载荷、结构体字段，drop 与 clone 按值类型生成辅助函数（`sh_map_*_<int|bool|byte>`，与 stage0 生成的辅助函数同结构：插入顺序条目 + 开放寻址槽 + 重建），按需拼接在布局之后。`get`（返回引用）、非空字面量、遍历、比较（E0501）与打印（E0001）同 stage0 或为 U0001。stage0 对 `m.has(grow(&m))` 不持有接收者（生成的 C 在实参之后才读 Map，安全），子集为 U0001。
- 编译器自身迁移：main.yv 的模块键线性查找改为 `Map[String, int]`。
- **SH-3 实际判据达成**：selfhost 原样编译 examples/test-summary（生成 C 约 56.6 KB），zig 构建的 Debug/Release 程序在 `tests/cases.json` 的 71 个本机适用场景上都符合人工期望（stdout、诊断顺序、退出码），且与 stage0 构建逐字节一致（`YAVO_ALLOC_CHECK=1`）。实现为 `selfhost/application.py`（复用 `tools/ci/test_summary.py` 的场景加载、冻结 oracle 校验与期望匹配），由 bootstrap 作为第 13 项检查 `test_summary_application` 运行，三平台 CI 自动覆盖；相关输入纳入 bootstrap 的输入不变检查。
- **子集越界修复**（均为旧缺陷，新扫描发现）：块语句 `{ ... }`（原 E0020）、`assert(cond, "msg")`（原 E0012）、`*x` 解引用（原 E0020）、数值类型转换与常量 `i32(x)`/`u8(x)`/`i64.min`（原 E0010），现在都报 U0001。新增 `selfhost/subset_sweep.py`：全仓 391 个 stage0 接受的程序 0 越界（selfhost 接受 70 个），220 个 stage0 拒绝的程序 selfhost 一个也不接受。
- 用例：新增 40 个（run 7、reject 18、unsupported 13、shared_unsupported 2）；无旧用例提升；约 250 个旧探针无回退。
- 验收：本机 733/733、13/13、0 skip，stage2/stage3 C 937,451 字节、Linux 二进制 439,760 字节一致；本批未改 Rust（沿用第三十八批：各 145/0/1，冻结 124/3/2）。CI：`3e14afc` 的 [run 45608756237](https://github.com/msly/yavo/actions/runs/45608756237) Linux（含 stage2 ASan/UBSan）、macOS 与三个独立作业成功，bootstrap 第 13 项在这两个平台通过；Windows 因慢 runner 超过 45 分钟作业上限被取消（工具链下载 24 分钟，bootstrap 进行到模块用例时到时，此前已通过的 Windows 运行同一作业耗时 17–44 分钟），未出现失败。随后把原生作业上限调到 75 分钟（`.github/workflows/ci.yml`），`82c4254` 的 [run 45616232256](https://github.com/msly/yavo/actions/runs/45616232256) **6/6 成功**（Linux 含 stage2 ASan/UBSan、Windows、macOS；三平台的 bootstrap 均含 `test_summary_application`）。

## 21. 第四十一批：std/io、视图绑定与 str 方法（2026-11-26）

- 基线 `4afc1f6`。按第四十批扫描选择：`std/io`（107 个程序的首个阻塞）与 str 方法 `fields`/`trim`/`lines`（21 个）。
- `std/io`：`use std/io`（含 `use std/{io, os}`）；`io.readAll() catch _ { ... }` 产生拥有 String（`yv_io_read_all`，任何失败进入处理块，块必须离开）。`catch e` 绑定标准库错误、`io.readLine()`（返回 `?String`）、不带 catch 的调用为 U0001；实参个数 E0012、处理块可落空 E0601、未导入 E0010，同 stage0。
- str 方法：`trim`（str）、`lines`/`fields`（`Vec[str]`），C 用 `yv_str_trim/lines/fields`，来源规则与 `split` 相同；带实参 E0012。
- **视图绑定**（原 U0001 “persistent views of owned strings”）：`let lines = text.lines()`、`let t = s.trim()`、`let w = rows[0].trim()` 等指向拥有局部（或循环元素）的视图现在可以绑定，记为 `Local.viewOf`；读出时仍是带所有者的瞬时值（`Value.owner`），可以再绑定、移动、下标、`clone`、遍历，但不能赋给外层变量、push 进别的 Vec、放进 Result 或返回（指向局部 E0303）。视图在作用域内时，修改或移动所有者为 U0001（stage0 只在视图之后仍被使用时报 E0102，子集没有活跃性分析）。指向只读 String 参数的视图按普通来源处理，可以经 `of` 返回（以前是 U0001）；指向 inout 参数或临时值的视图仍为 U0001（stage0 对临时值报 E0305）。
- 遍历临时 Vec：`for x in make()`、`for w in text.fields()`、`for x in v.clone()` 等；临时 Vec 作为循环头的所有者活到循环结束后释放，遍历视图会锁住其所有者，遍历字段锁住整个结构体（E0102，同 stage0）。
- 扫描又发现一处越界并修复：内建 `max`/`min`/`abs`（及 `Box`/`Rc`/`Arc`/`Mutex` 构造）原报 E0010，现为 U0001。
- 覆盖：当时记录全仓 391 个 stage0 接受程序中 selfhost 接受 88 个（第四十批 70 个），0 越界；220 个 stage0 拒绝程序均未被接受。第四十二批对本批最终源码 `3ce5d36` 无缓存重建得到 91/391；88 未能复现，见第 22 节校正。
- 用例：新增 23 个（run 5、reject 11、unsupported 7），原样提升 11 个旧 unsupported 用例为 run（记录在 promotions）；约 290 个旧探针无回退（8 个由 U0001 变为接受，均与 stage0 一致）。
- 验收：本机 756/756、13/13、0 skip，stage2/stage3 C 953,599 字节、Linux 二进制 443,536 字节一致；本批未改 Rust（沿用：各 145/0/1，冻结 124/3/2）。CI：`0c270fa` 的 run 45653050661 中 Windows 在 setup 下载 Zig（约 70 KB/s）时撞上 tools/ci/run.py 单命令 20 分钟上限（第二次出现，未进入测试）；随后 `87623d6` 给原生作业加了按 `toolchain.lock` 键控的 Zig 工具链缓存（actions/cache v6.1.0），冷缓存时安装命令放宽到 45 分钟。`87623d6`（含本批全部代码）的 [run 45657470106](https://github.com/msly/yavo/actions/runs/45657470106) **6/6 成功**（Linux 含 stage2 ASan/UBSan、Windows、macOS；Windows 冷下载 22 分钟后成功并写入缓存）。

## 22. 第四十二批：带下标遍历与 Copy Optional if let（2026-11-26）

- 基线 `3ce5d36`。根据上批扫描的带下标遍历与 if-let 阻塞扩展现有表示，不在本批加入元组或拥有型 Optional。
- **带下标遍历**：语法为 `for index, item in values`（没有括号）。索引是只读 int；支持既有 Vec/只读切片、拥有 String/结构体元素、临时 Vec 和 `fields()` 临时视图；`_` 可丢弃任意绑定。循环仍锁住集合根，continue 仍递增，break/return/循环头 catch 的清理保持原规则。重复/遮蔽 E0011、越作用域 E0010、修改绑定 E0014、修改/移动集合 E0102、移动拥有元素 E0404。
- **旧边界修复**：`os.args()` 的内部 Args 类型现在按静态 []str 遍历，单绑定与双绑定均可用；以前会误报 E0001。双绑定 Map 遍历仍为 U0001。范围仍仅允许一个绑定。
- **if let**：支持现有 Optional 的 int/byte/bool/非拥有结构体/无载荷枚举载荷，含 else、else-if-let、丢弃 `_`；条件只求值一次，绑定仅在 then 可见。沿用分支 moved/source 合并与循环重放。`Local.matchRoot` 单独记录匹配借用，不把 Copy 载荷伪装成视图，允许复制/返回载荷。
- **保守边界**：then 内修改被匹配的源变量 U0001（stage0 按最后一次使用判断接受或 E0102）；`_` 不保留此锁。修改来自只读源的绑定 E0101；来自可写源或临时值的 Copy 绑定修改 U0001，同 stage0。拥有/str 载荷、Optional 字段、解构模式均未开放。
- **真实迁移**：`types.declaredIn` 用双绑定扫描类型表；`types.qualifiedType` 用 if-let 处理模块查找。两条路径由编译器自身、模块正反例和固定点共同覆盖。
- **用例**：新增 36（run 8、reject 20、unsupported 4、shared_unsupported 4）；原样提升 `unsupported_optional_if_let` 与 `unsupported_for_two_bindings`，promotions 记录基线与源码哈希。合计 792（run 213、panic 30、reject 426、unsupported 94、shared_unsupported 29）。包含循环头 catch + 拥有临时 Vec + indexed for + if-let 的组合清理回归。
- **独立核对**：35 个额外差分检查无越界，5 个运行组合在分配检查下与 stage0 输出/退出一致。最终 stage2 全仓扫描覆盖 92/391、0 越界；220 个 stage0 拒绝程序均未被放行。
- **覆盖基线校正**：从精确基线 `3ce5d36` 提取全部 selfhost 源码并禁用缓存重建，得到 **91/391**；有缓存和无缓存构建的基线二进制哈希一致，391/220 的语料成员及内容复查一致。故本批实际是 **91 → 92，新增 1、退步 0**，新增路径为 `experiments/coldstart-2026-11-20/yavo/T07.yv`（罗马数字与整数转换 CLI，原首阻塞为 if-let）。该原文件经 stage2 生成 C、构建并运行 21 个输入，双向转换、1/3999 边界与非法输入均符合固定期望及 stage0，分配检查无错误。旧记录 88 无法从该基线复现，原因未定位；不能用它宣称本批新增 4 个。最小复核记录见 [coverage 记录](compiler/validation/batch42-coverage-2026-11-26.json)。
- **本机验收**：792/792、13/13、0 skip；stage2/stage3 C 967,346 字节、Linux 二进制 448,416 字节一致；真实 lexer、test-summary 的 71 个本机场景、输入不变检查全部通过。最终 stage2 全仓复扫仍为 92/391、0 越界。CI：实现提交 `819ea1e` 的 [run 45763574200](https://github.com/msly/yavo/actions/runs/45763574200) **6/6 成功**；Linux x86-64（含 Yavo 前端生成 C 与 stage2 自身 ASan/UBSan）、Windows x86-64、macOS arm64 原生作业及三个独立作业全部通过。

## 23. 第四十三批：Copy 元组与原始单位换算 CLI（2026-11-26）

- 基线 `dcb562f`。以原样编译 `experiments/coldstart-2026-11-22-r5/runs/yavo-b/tasks/T04/final/{main,conversion}.yv` 为目标；没有修改历史程序或冻结规格用例。
- **Copy 元组**：平坦的 int/byte/bool/非拥有结构体/无载荷枚举元素；支持类型注解、构造、数字投影、参数/返回、局部值、整体赋值与 inout，以及 Optional 元组的 some/none、隐式包装、两类 ?? 和 if-let。逐元素从左到右求值并保存 Copy 快照，后续元素的 inout 副作用不改变前面的元素。
- **表示与布局**：TypeRef 的 tupleStart/tupleCount 指向共享元素类型池；解析后的 Type 继续为 Copy，以命名类型数加 4 为基数编码结构签名，逐步检查 int 溢出并报 U0001，无哈希碰撞。无命名类型时 31 个 int 元素可编码、32 个拒绝；容量随命名类型数变化。C tuple/Optional tuple 布局位于完整命名布局之后、函数声明之前；只出现在未调用函数签名中的元组也生成布局。
- **边界与诊断**：嵌套/拥有/借用/Optional 元素、元组字段、Vec/Slice/Result 元组、引用和解构仍 U0001；unit 元素表达式 E0001。推导单元素 `(x,)` 可用，显式单元素类型 E0020。十进制数字投影（包括 `.01`）可用，越界/未知字段 E0010；同形比较 E0501、异形 E0001；元素写入经不可变根 E0014，否则 E0001。Optional 不透传隐式包装的字面量上下文：`?(byte, byte) = (1, 2)` 为 E0001，`some((1, 2))` 可接受。
- **abs**：支持 int 与 byte，参数只求值一次，保留期望 byte 上下文；负 int 调用既有检查式取负，最小值报 P-OVERFLOW，byte 原样返回。用户同名函数优先，局部遮蔽保持原诊断；其他数字类型、min/max 仍 U0001。
- **Rust 修复**：元组直接输出原先到 codegen 才 panic；`compiler/src/check.rs` 现在与结构体/容器一样在检查期报 E0001。`compiler/tests/p0/errors_tuple_print.yv` 覆盖 8 处 print/println/eprintln、format/插值、assert 消息及拥有元组诊断。完整 Rust Debug/Release 各 145 通过、0 失败、1 个既有忽略，冻结规格仍为 124/3/2。
- **用例**：新增 55（abs 14、tuple 41），无原样提升；合计 847（run 222、panic 31、reject 452、unsupported 111、shared_unsupported 31）。新增支持、拒绝与保守边界均先定标 stage0；额外差分审查覆盖求值快照、上下文、仅签名类型和长签名边界。全仓扫描暴露的解构误报 E0020 已改为 U0001，未开放解构。
- **应用门**：新增 `selfhost/conversion_application.py` 与 `tests/applications/unit-conversion.json`，纳入 bootstrap 第 14 项 `unit_conversion_application`。固定两份原文件哈希，20 场景/330 条输入，双方 Debug/Release 共 80 次分配检查执行；固定 stdout 独立来自公开契约与精确分数，覆盖 16 种单位对、符号/约分/零、数值/精度/长度限制、非法行、空白/编号及 200 行输入。验收器、契约、场景和两份源码参与输入首尾哈希；优先用固定点 stage2。超时杀进程树并有界回收，临时普通文件承载输入输出，避免后代持有管道导致永久等待。
- **全仓覆盖**：最终 stage2 **92 → 98 / 391，新增 6、退步 0、越界 0**；新增均为 r5 的 yavo-a/yavo-b T04 各 final/work/snapshots/0001，入口源码只有两种。stage0 接受集合仍为原来 391 个；拒绝数增至 221，唯一新增是上述 P0 元组输出 fixture，全部未被 selfhost 放行。
- **本机与 CI**：最终完整自举 **847/847、14/14、0 skip**；stage2/stage3 C **1,010,808 字节**、Linux 二进制 **472,064 字节**逐字节一致；真实 lexer、test-summary 的 71 个本机场景、新单位换算的 20 场景/80 次执行、输入不变检查全部通过。首轮新增应用构建曾因宿主磁盘耗尽失败，清除可再生 Zig 缓存后完整复验通过。CI：实现提交 `7a2d08f` 的 [run 45771997599](https://github.com/msly/yavo/actions/runs/45771997599) **6/6 成功**（首次运行）；Linux x86-64、Windows x86-64、macOS arm64 原生自举和应用门均成功，Linux 生成 C/stage2 ASan/UBSan 与三个独立作业全部通过。

## 24. 第四十四批：整数 min/max 与原始文本 diff CLI（2026-11-26）

- 基线 `91bb20a`。目标为原样构建运行 `experiments/coldstart-2026-11-21-r4/yavo/T11.yv`，只补实际阻塞的整数 min/max；原文件和冻结规格均未改。
- **min/max**：恰好两个同型 int/byte 参数，保留双向数字上下文、用户同名函数优先和局部同名不可调用。用 emitContext 保持包装边界；`?byte = min(1, 2)` 为 E0001，some/ok 等显式构造才传入 byte 提示。参数个数 E0012、不兼容类型 E0001、越界字面量 E0003；浮点及其他整数宽度仍 U0001。
- **值顺序**：普通路径的标量读取立即物化，右侧 inout 修改不影响第一参数；两个参数均恰好一次。左侧是无类型纯数字树、右侧有类型时，先推导右类型，但把左 C 放回右 C 之前；左侧除零必须先于右侧 assert(false)。没有为数值参数增加借用锁。
- **Rust 修复**：旧 MinMax 代码生成保留本地/字段表达式到第二实参求值之后，`min(value, writeInt(&value, 100, 10, ...))` 在 value=5 时错误输出 10，正确为 5。`compiler/src/codegen.rs` 现在依次 bind 两个操作数；新增 `compiler/tests/p0/run_min_max_snapshot.yv` 覆盖 int/byte、本地/字段/inout参数/下标/嵌套副作用/单次求值与极值。新 P0 两模式通过，完整 Rust Debug/Release 各 145/0/1，冻结规格仍 124/3/2。
- **用例**：新增 28（run 5、panic 1、reject 21、unsupported 1），原样提升 builtin_max；合计 875（run 228、panic 32、reject 473、unsupported 111、shared_unsupported 31）。提升记录绑定基线 91bb20a 和原始源码哈希，双方 D/R 固定输出均为 2。各诊断/输出先按修复后的 stage0 定标；新增 12 组 D/R 运行差分全部通过。额外 RHS try 成功/失败与临时拥有 Vec 清理组合也经四次分配检查执行核对，无新增缺陷。
- **应用门**：`selfhost/diff_application.py` 与 `tests/applications/text-diff.json` 纳入 bootstrap 第 15 项 text_diff_application，复用已验证的进程树超时 runner。原始 T11 SHA256 为 `6caddd13162d57caa859c58323c4993e27809e5c3100bf23b3139d9880f43ec8`，35 场景/140 次执行通过，退出码 0/1/2 各 8/19/8 个场景。期望独立遵循公开 LCS 平局先删除规则并核对公开 fixture；27 contract、3 line API、3 CLI、2 file API 边界区分记录。10 项输入绑定原始源码、验收器、共享 runner、契约、固定场景和公开输入输出。
- **分配范围**：全部构建启用分配插桩，32 次正常返回执行分配检查；108 次差异/错误按原程序 os.exit(1/2) 退出，不执行正常析构及正常返回分配校验。后者只声明输出、错误和退出码正确，不混作资源检查通过。
- **覆盖口径**：沿用 subset_sweep.py 的全工作区 rglob（包含已有未跟踪实验快照）。原有 612 源文件内容和 391 个 stage0 接受成员均未变；原有覆盖 98→99，仅新增原始 T11、减少 0。新增 P0 单列后，全仓 100/392，stage0 拒绝 221，越界 0。
- **本机验收**：完整自举 **875/875、15/15、0 skip**；stage2/stage3 C **1,018,462 字节**、Linux 二进制 **476,112 字节**逐字节一致。真实 lexer、test-summary 的 71 个本机场景、单位换算 20 场景/80 次执行、文本 diff 35 场景/140 次执行和输入不变检查全部通过。最终 stage2 全仓扫描 **100/392、0 越界**；再逐一复核原有 98 路径及新增 T11/P0，100/100 接受，确认接受集合一致、退步 0。首轮仅旧 builtin_max 的 unsupported 分类过时，源码原样提升后完整复验通过。
- **CI**：实现提交 `1c8207d` 的 [run 45783874254](https://github.com/msly/yavo/actions/runs/45783874254) **6/6 成功**（首次运行）。Linux x86-64、Windows x86-64、macOS arm64 原生 Rust Debug/Release、自举及应用门全部通过；Linux 生成 C/stage2 ASan/UBSan 与三个独立作业成功。已核对 run/head 精确绑定 `1c8207dcd77a193b7ccf3ec3e42abedb089c0681`，分支 main，六个 job 均 completed/success。

## 25. 第四十五批：整数 Vec 排序与原始窗口中位数 CLI（2026-11-26）

- 基线 `1a7fc4a`。目标为原样编译运行 `experiments/coldstart-2026-11-22-r5/runs/yavo-b/tasks/T11/final/main.yv`，SHA256 `e4d211582198c47570790de1791bba37e3907d6524736e1b3ee73c97e6206828`；历史应用、冻结规格和 Rust 源码均未改。
- **sort**：仅开放无参 Vec[int].sort()，稳定原地升序、返回 Unit。复用 runtime 的 yv_sort 与关系比较器 yv_cmp_i64，比较不做整数减法；空/单元素直接返回，其他情况的辅助缓冲区在调用内释放。支持可写变量、inout 参数、嵌套结构体字段及字段括号，不复制或移动 Vec 描述符。
- **接收者与诊断**：名称路径先检查借用再检查可变性；有效字段路径先检查可变性再检查借用，坏字段在接收者预检查中先报 E0010。只读根 E0014、已移动 E0402、循环/先前借用 E0102、预留根 E0403；参数个数 E0012、无 Ord 的 bool/Named 元素 E0501。`let _ = values.sort()` 可用；把无值结果作普通绑定或 return 值仍 E0001。裸变量外加括号、临时、未知名称和非 Vec 接收者按 stage0 保持 U0001；拥有元素的下标 place、byte/str/String 排序、sortBy 仍在子集外。
- **用例**：新增 22（run 3、reject 12、unsupported 3、shared_unsupported 4），无旧用例提升；合计 897（run 231、panic 32、reject 485、unsupported 114、shared_unsupported 35），263 个可执行输入。22 条 stage0/candidate 定标全部匹配，三个运行程序的双方 D/R 共 12 次分配检查执行通过。覆盖整数极值、重复排序、字段/inout、排序后 push/pop/整体移动、return/break/continue 清理及错误优先级。独立组合探针还验证视图作用域结束后排序和资源释放。
- **应用门**：新增 median_application.py 与 tests/applications/sliding-median.json，纳入 bootstrap 第 16 项 sliding_median_application。原 judge 14 个场景（含两个公开样例）逐字节保留，补 14 个契约内边界，共 28 场景、1,405 个输入值、1,112 个窗口、双方 D/R 112 次正常返回分配检查执行。覆盖 K=25、长度 0/24/25/200、K=24 偶数下中位数、K=1、重复值离窗、混合空白、正号/前导零/负零及窗口和 ±25,000,000,000。期望先用秩计数独立确定，再由另一套窗口排序计算复核，0 不符。
- **输入范围与绑定**：仅公开有效域：非空 ASCII/LF，独立 K 首行 1..25，后续 0..200 个整数，每项 ±10^9。空序列不等于空文件；不把无效整数、CR 或空文件行为纳入契约。8 项输入绑定原源码、harness、共享 runner、场景 JSON、两份契约和 judge/public cases，首尾哈希一致；优先用最终 stage2 执行。
- **全仓覆盖**：沿用 subset_sweep.py 的全工作区 rglob。613 个源文件、392 个 stage0 接受成员均未变；最终 stage2 覆盖 **100→106/392、新增 6、退步 0、越界 0**。新增是 yavo-a/yavo-b T11 各 final/work/snapshots/0001，只有两种入口源码；221 个 stage0 拒绝输入全部未放行。
- **Rust 验收**：本批无 Rust 改动，仍重新完成 Debug/Release 全量，各 145 通过、0 失败、1 个既有忽略；冻结规格 124 pass、3 unsupported、2 superseded。stage0 固定副本 SHA256 为 `3db1eb23f6abf2478081f2e805e0491fac00d71800ef699f796a76710cf2fddd`。
- **本机验收**：完整自举 **897/897、16/16、0 skip**；stage2/stage3 C **1,027,977 字节**、Linux 二进制 **479,152 字节**逐字节一致。真实 lexer、四项应用门和输入不变检查全部通过；最终 stage2 对全 613 个路径复核，与候选的 106 个接受成员完全一致；旧 100 个接受路径全部保留。
- **CI**：实现提交 `67407bb` 的 [run 45794313520](https://github.com/msly/yavo/actions/runs/45794313520) **6/6 成功**（首次运行）。Linux x86-64、Windows x86-64、macOS arm64 原生 Rust Debug/Release、自举及应用门全部通过；Linux 生成 C/stage2 ASan/UBSan 与三个独立作业成功。已核对 run/head 精确绑定 `67407bbcf25cf7b737ec372961d2348b722a3b9b`，分支 main，六个 job 均 completed/success。

## 26. 第四十六批：Map 遍历、String 排序与原始原子账本 CLI（2026-11-26）

- 基线 `9d55af8`。目标为原样编译运行 `experiments/coldstart-2026-11-22-r5/runs/yavo-b/tasks/T01/final/main.yv`，SHA256 `8a8403e63b51d427f57da3c052f9ea50c5e9c4f8a039123d707ab36976a0d4d9`；历史应用、冻结规格及Rust源码未改。
- **Map遍历**：`for key, value in map`支持Map[String,V]，V为int/bool/byte；必须两绑定，可用 `_`。按插入顺序扫描entries并跳过删除空槽，更新已有键不换位，重插键到尾部。键为只读借用String，不独立析构或移动；值为只读Copy局部。支持具名Map、普通字段、只读/inout参数及完整临时Map；循环期间其根不可修改、移动或inout访问（E0102），可查询、clone及嵌套只读遍历。
- **键与生命周期诊断**：键赋值/push/take为E0103；显式String绑定、入Vec或拥有返回为E0404；inout String(&key)首E0404，inout int/str首E0001，值赋值E0014。`let _ = key`只读取，推断引用别名仍U0001；`key.trim()`可在循环内绑定，返回、赋外层或放入另一Vec仍U0001。独立审查发现 `for k,v in makeHolder().values` 原先误放行，已在头部按stage0报E0305；直接makeMap()等合法控制项保留。
- **String排序**：沿用上一批接收者和借用规则，将Vec[String]接入稳定的yv_sort/yv_cmp_String。按UTF-8字节比较，支持空串、重复、NUL、组合/预组合Unicode和emoji。只排列String描述符，不clone或析构其分配；最终由Vec逐元素释放。byte/str排序、sortBy和拥有索引place仍U0001。
- **用例**：新增28（run5、reject18、unsupported5），indexed_map与sort45_string两条旧源码逐字节提升为run；合计925（run238、panic32、reject503、unsupported117、shared_unsupported35），270个可执行输入。60次双方分类定标和7个运行程序双方D/R的28次分配检查执行全部通过；覆盖Map三种Copy值、顺序/删除/重插/扩容、借用键、临时拥有者、return/break/continue及String排序资源边界。
- **应用门**：新增ledger_application.py及tests/applications/atomic-ledger.json，纳入bootstrap第17项atomic_ledger_application，优先用最终stage2。原judge14组（含2公开）逐字节保留，补18组合同内边界；32场景、783命令、517条batch支付行，双方D/R共128次正常返回分配检查执行全部通过。独立差额日志oracle与第二套clone账本模型逐条输出一致。
- **合同与绑定**：有效ASCII/LF，账户名1..16字节、输入金额0..10^9、最多200命令、batch0..100，支付行不计命令数；空文件合法。覆盖失败批次首/中/末回滚且消费剩余行、来源/目的/资金检查顺序、自转账、零金额、前导零、ASCII排序、Map扩容、99,000,000,000单户余额和200,000,000,000总额。8项源/契约/场景/验收器/共享runner输入及编译器首尾哈希一致。
- **全仓覆盖**：全工作区rglob的613源路径及552,219字节与冻结基线完全一致；本批stage0重新定标为392接受/221拒绝。最终stage2覆盖106→112，新增6路径来自yavo-a/yavo-b T01各final/work/snapshots/0001、只有两种入口hash；旧106路径全部保留，221拒绝输入无放行，越界/超时0。最终接受集合SHA256 `06f02862e4844c751cf7cc2d1d8cb1f8208ae13afd402ef0d36fd8c968fadf7d`。
- **距目标的计数口径**：剩余280路径首拒全部U0001；入口源码hash去重后，stage0接受222份、selfhost接受52份、剩余170份。前十首拒桶涉及181路径，仍可能存在后续阻塞。该计数不衡量等权任务、完整依赖图或项目完成率；SH-3的build/run/诊断入口与SH-4剩余两个正式项目另计。
- **Rust验收**：本批无Rust改动，Debug/Release全量各19组、145通过/0失败/1既有忽略；冻结124pass/3unsupported/2superseded。本批固定stage0 SHA256 `0aa26645f51df9f0ddb1429f9bbf7b32145eca0a513193deffb7d81f0e262992`，不同于上批构建副本，因此基线分类已重跑。
- **本机验收**：完整自举925/925、17/17、0 skip；stage2/stage3 C **1,039,982字节**、Linux二进制 **484,496字节**逐字节一致。C SHA256 `661b1a564a2af55946b44fc3717419a99cd3cb35050edc291eaa300496ae8b2d`，二进制SHA256 `cebfe5fe704adbe56ca7c44b6462a19503050d569109af96dec6a48bd08d8aa6`。真实lexer、五项应用门及输入不变检查通过；回执在compiler/target/ci/selfhost-batch46/receipt.json，work为run-_nhr3raf。
- **CI**：实现提交 `bc8aefa` 的 [run 45826605112](https://github.com/msly/yavo/actions/runs/45826605112) **6/6成功**（首次运行）。Linux x86-64、Windows x86-64、macOS arm64的Rust Debug/Release、自举及应用门全部通过；Linux selfhost生成C/stage2 ASan/UBSan与三个独立作业成功。已分别核对run及jobs：head为 `bc8aefa53a469de4cdc888652efbf8bae4e559b4`、main、push、attempt1，六job均completed/success；Windows最后作业于2026-11-26北京时间21:52:15完成。

## 27. 第四十七批：Set[String] 与独立 CSV 校验 CLI（2026-11-27）

- **基线与目标**：基线 `84cd8ef`。第二个正式SH-4项目为 `examples/csv-check`，main/parser/validator/report四模块共271行；[SPEC](examples/csv-check/SPEC.md)先冻结，应用作者未读取独立oracle输出。完整项目首次stage0 check成功，仅W0003未使用导入；删除该导入后冻结源码，Debug/Release均0错误、0警告，无行为修复。八次完整编译调用及源码/工具身份见[开发记录](examples/csv-check/evidence/DEVELOPMENT.md)，未把局部片段探针算成项目交付。
- **真实阻塞**：第46批stage2对冻结原文只在 `validator.yv:15:20` 的Set构造报U0001；补Set后候选stage1/stage2均可check/emit-c，无需改写CSV程序或引入拥有Optional。
- **Set边界**：仅拥有型 `Set[String]`；局部支持 `[]`、`[:]`、`Set[String]{}`，字段默认值只支持 `[]`。`add`消费String并返回Unit，重复键释放新传入所有者；`has/remove`接受str或String查询且不消费查询值，remove删除时释放存储键并返回bool；支持len和独立拥有键的clone。局部、参数、返回、结构体字段及Result成功/错误载荷均接入正常与提前退出析构。C内部复用Map[String,bool] helper，语言类型检查仍禁止Set/Map互换。
- **审查修复与限制**：保留写接收者的两阶段预留及借用检查；只读查询参数反过来修改/移动其接收者仍U0001。独立审查修正Set遍历误报E0001、非空Set初始化的分类及字段默认 `[:]` 被误接受三处边界；Set遍历/take、其他键类型、直接Vec[Set[String]]及拥有Optional仍U0001。新增34例（run4、reject21、unsupported6、shared_unsupported3），无旧例提升；总计959（242/32/524/123/38）。
- **CSV合同**：完整UTF-8解码后逐记录解析；支持引号、双引号转义、逗号、LF/CRLF及引号内跨行字段。表头按解码后内容判非空/唯一且不trim，数据列数须一致；同行词法优先、早记录结构错误先于后记录词法错误。行列按UTF-8字节，结构错误定位记录起始行第1列；拒绝裸CR、开头BOM、除TAB外的ASCII控制符与DEL。stdin/文件可组合，首个失败仅写一条稳定stderr且stdout原子；退出码成功0、CSV错误1、用法2、读取/UTF-8错误3。
- **独立预期**：139条手工合同预期与独立字节解析oracle在执行应用前一致；POSIX适用138，Windows适用137，其余明确not_applicable。冻结记录为 `examples/csv-check/tests/oracle-freeze.json`；cases SHA256 `a0abf46feaf6185864573641cfc4df6f64776f7b734907dec2f2d4862929f257`，oracle SHA256 `eff38afb971cd0064430cc0623c3e453696b57788700cecc868e2ead7edd82f9`，SPEC SHA256 `4a87a12f941122c8dea2244c87ba0124ad72311f20fe1369ba8814237da61a89`。
- **应用门矩阵**：bootstrap第18项 `csv_check_application`优先最终stage2，双方Debug/Release及双方Release exit-shim共六产物，POSIX828次、Windows822次；最终本机828/828。独立native门运行Debug、Release、exit-shim三种产物，POSIX414次、Windows411次，另建独立空缓存Release副本比较C/二进制。清洁/泄漏退出控制先校准，成功和错误路径均检查输出、退出与清理。Linux CI须先通过独立GCC clean/UAF/overflow控制，再对stage0 C及从最终bootstrap stage2重新生成的C各跑138例，共276次sanitizer执行；Linux原生CI已通过此项；Linux/macOS六产物门各完成828/828、Windows822/822，native三产物门对应414/414和411/411。
- **新runner本机native**：`compiler/target/ci/csv-check-batch47-rss/attempt-xyp1f13q/receipt.json`为passed，414/414、3次native构建、6次计时构建，Release两副本C/二进制逐字节相同。应用C46,702字节，SHA256 `6d32d6dd002adda1377bd3eba57d22a49f3cca98dbe2a0b10d77123b18c56a27`；Release二进制30,456字节，SHA256 `bd53883ea38843a63561a22bae375298462df64b5743117bdc9087aefdcbb996`。Debug冷/不变/注释编辑为22.284126/0.170244/0.486040秒，Release为4.942010/0.020308/0.825170秒，均miss/hit/miss；各条件只有一次观察，非P50/P95。锁定工具链预安装、空缓存和含空格/非ASCII路径均纳入验收，源/工件首尾身份一致。
- **RSS与超时**：新runner全部431条命令均有wait4 RSS，最大417,312,768字节；414次应用执行最大26,951,680字节。Linux将ru_maxrss KiB转bytes，macOS为bytes，Windows不可测时留null及原因；这是OS对waited child的报告，非同时进程树RSS总量。正常exit0、非零exit7和带子/孙进程超时控制均通过，超时1.005秒返回−9且三PID均已终止；手动reap同步Popen.returncode。finally路径清缓存通过注入构建异常控制，新native五棵缓存均清除。控制回执在 `compiler/target/batch47/rss-controls-7x7tqsxm/receipt.json`；本机无GCC，sanitizer为unavailable/null，未记为通过。
- **覆盖口径**：原613文件、392个stage0接受成员和全部原字节不变；最终stage2仍112/392，去重52/222。加CSV四模块后617文件、393个stage0接受，最终stage2为113/393，去重53/223；退步/越界/超时0。最终扫描在 `compiler/target/batch47/final-stage2-coverage.json`；该增量为一个完整CSV入口，覆盖计数不换算SH里程碑完成率。
- **Rust与首轮自举**：无Rust/runtime改动；Debug/Release各145/0/1，冻结124/3/2。首轮完整自举959/959、18/18、0 skip，回执 `compiler/target/ci/selfhost-batch47/run-wc7teq0m/receipt.json`。stage2/3 C1,057,613字节，SHA256 `694a454c2e1ba59f4b19fd2bd1e4a641472433e74e53f461baf8b576b4416ded`；Linux二进制490,144字节，SHA256 `7dfc1373b1e0ab8ae510c61565abdc93e813748d8869905124a89e255675bcbe`，两代逐字节一致。
- **最终自举**：新runner的 `compiler/target/ci/selfhost-batch47-final/receipt.json` 已通过959/959、18/18、0 skip，六项应用门及输入身份检查全部通过，stage2/3 C与二进制逐字节一致。较长输出目录进入源诊断路径，故本轮C为1,057,805字节、SHA256 `6b88386c7a52c839e6c937345250a7125e187d61686cdab9f0c766dcd5ab8107`，二进制490,192字节、SHA256 `9d3e68bce7b96e59ddd25281a1787d2b006b3aeae8e99c66955b66344d5a5cbb`；首轮身份仅保留为该次运行历史。
- **验收修复与CI**：首轮之后发现可观测RSS恒为null及失败时冷缓存未清理两个验收器缺口，已修复并重跑native。RSS脚本冻结后的完整959例、18项门及最终stage2覆盖复扫均已通过；[验证索引](compiler/validation/batch47-csv-set-2026-11-27.json)保存回执、输入与产物身份。实现提交 `0373fb8a36579a4db8d2fbaedfc853e3bb242492` 的 [run 45937402633](https://github.com/msly/yavo/actions/runs/45937402633) **6/6成功**，首次运行。已核对main/push/exact head、三平台bootstrap/CSV/归档/上传及Linux双份C sanitizer和selfhost sanitizer步骤；CI归档内容未另行下载，平台结论依据执行脚本的必需门与API成功状态。SH-4正式交付更新为2/3；SH-3仍check/emit-c。下一批为第三个独立多文件依赖/索引CLI。



## 28. 第四十八批：拥有型图结构与独立依赖索引 CLI（2026-11-27）

- **基线与应用**：基线 `5e527961eba9fbf4547251b42a8b1f21daff5b05`；五模块309行，源项目SHA256 `a48f8f8dc9879fa5101efb67d72232a91f61c23a575edaa983fa4f6992d84f64`。SPEC先冻结，应用作者未读selfhost或独立预期；两次check、两次build，仅修else同行语法。应用原文未为selfhost改写；见[开发记录](examples/dep-index/evidence/DEVELOPMENT.md)。
- **合同与独立预期**：显式UTF-8声明文件，重复模块/缺失引用/循环按固定阶段报错；ASCII最小就绪节点的依赖优先顺序，成功后原子TSV。113手工预期与独立oracle在执行应用前一致；POSIX112、Windows107适用。不是Yavo源码解析器，无目录发现、增量持久化或构建命令执行。
- **selfhost扩展**：Vec[Vec[int]]及深clone/索引写入，String平坦tuple与Optional，Heap[(String,int)]及无捕获纯表达式比较器，临时Optional while-let，[]拥有struct的只读索引/foreach别名链，已支持类型的sink参数。正常/提前返回、循环退出及实参求值中断清理；一般拥有Optional、其他Heap/嵌套Vec形状、捕获闭包、局部Vec持久别名、命名io/fs.Error等保持U0001。
- **回归与审查**：新增68（27run、2panic、25reject、14unsupported），原字节提升2，合计1027=271/34/549/135/38。修正Heap比较错误接受、过宽String→str转换导致的三条旧E0001误接受、Optional来源与别名边界、readonly-slice foreach别名及标准Error晚边界。两轮中止的初验不记最终通过；最终清单分类1027/1027及最终全量均已复验。
- **最终本机**：完整自举 **1027/1027、19/19、0 skip**，七项应用门、真实lexer及输入身份通过。C **1,171,654字节**、SHA256 `4bab3b7a9711045e910a99300b6710435132e1b769164670b2cc72707617163f`；Linux二进制 **545,632字节**、SHA256 `1d39ff5a88157ce680676510c215720e9d4f19be7acf800d1f1480b57244987c`，stage2/3逐字节一致。最终回执 `compiler/target/ci/selfhost-batch48-complete/receipt.json`。
- **应用与资源**：最终stage2/0六产物672/672，独立native336/336。stage0独立Release C62,982字节，二进制39,328字节，两副本字节相同；Release冷/不变/编辑5.109620/0.008643/1.022913秒，均单次miss/hit/miss。353/353命令有wait4 RSS，最大425,816,064字节；本机无GCC，sanitizer为unavailable/null。CI要求Linux对两个实际producer的C执行ASan+UBSan，正负控必须先通过。
- **覆盖与Rust**：原613文件和392个stage0接受成员字节不变，112→117/392，去重52→54/222；上批617文件113→118/393；全622文件119/394、去重56/224。历史新增五路径为两种sink源，dep-index新增一个完整入口；退步/越界/超时0。无Rust/runtime变更，完整Debug/Release各145/0/1，冻结124/3/2。
- **CI与目标**：实现提交 `cc78059` 的 [run 45955439200](https://github.com/msly/yavo/actions/runs/45955439200) **6/6成功**，三平台原生门及Linux双前端C sanitizer均通过。 **SH-4正式独立应用完成3/3**：test-summary、csv-check与dep-index均完成声明范围内的三平台验收。 SH-3仍check/emit-c；公开系统接口、锁定后端普通build/run、结构化诊断和更广语义仍是主工程。性能与成本目标另验收。完整来源见[验证索引](compiler/validation/batch48-dep-index-2026-11-27.json)。

## 29. 第四十九批：公开系统接口与普通 build/run（2026-11-27）

- **范围**：基线 `e4c0302`。新增os.env/host，fs.tempDir/removeFile/removeDir/sameFile，process.run；stage0与C runtime同步实现。selfhost以catch-_接入，增加只读[]String；标准命名Error/一般Result仍U0001。进程为显式程序+argv，无shell/PATH搜索；正常退出与负信号码分开，driver把信号转为128+信号。
- **普通驱动**：原生build/input/-o/--release及run/--argv；内嵌生产header和锁版本，bootstrap检查生成物新鲜度。完整前端成功后才创建唯一目录，源码图身份保护覆盖hardlink/symlink，已知临时文件删除后验证空目录；清理失败报告位置并返回4，不递归删除未知文件。
- **独立合同**：55主案例在读取/执行新driver前冻结；另两项相对-temp/@temp独立补充，原55不变。POSIX每driver57，Windows54；正式stage1+最终stage2对应114/108。实际stage2普通build自身、产物emit-c固定点以及产物普通run独立多模块程序单列检查。
- **修正与回归**：36新增+1旧原字节提升，1063=279/34/571/141/38。审查修复std/user模块别名冲突漏拒E0011、索引String隐式返回str误接受、POSIX pipe/fcntl/fork并发描述符继承窗口及fd0/1/2重用、NULL空路径内存函数UB、临时根选项/响应文件解释。最初bootstrap在268例处停止，排除最终验收。
- **最终本机**：完整bootstrap1063/1063、20/20、0skip；七应用门和输入身份全部通过。stage2/3 C1,616,267字节、SHA256 `9219295c09b89fb96cd47db73b59eee142e053936466abb1817713b6f68148ce`；二进制680,160字节、SHA256 `163025a368ebe8f038eafe01b8a9e0a012327c595a68b07af7b0eefa6068aee0`，两代一致。
- **本机普通driver与资源**：114/114、9/9；普通重建二进制也与上述stage2一致。133/133命令有wait4 RSS，最大373,264,384字节，口径为单个等待子进程而非进程树并发总和。普通重建编译器12.932秒是单次观测；P50、token、金额未测。
- **系统运行时**：6新增Rust集成测试在生成的Debug/Release程序中验证，包含8路temp创建、成功/127/失败区分、Unicode argv、stdio、并发快慢子进程。六目标真实C对象编译通过。独立GCC14.2的ASan+UBSan正负控与直接probe通过；probe102次API调用=67正常退出+1信号+33启动失败+1非法参数。CI门另要求7个固定程序×2实际前端+1Cprobe，共15插桩入口，controls另计。
- **Rust/覆盖/目标**：完整Debug/Release各151/0/1、冻结124/3/2；622源字节和stage0分类不变，119/394、56/224，退步/越界/超时0。扫描器首轮误用git文件清单漏掉30份ignored历史副本，已恢复原有全文件口径；不计为语言退步。SH-4维持3/3；本批关闭native普通入口，SH-3整体仍未完成。
- **CI**：修正后的提交 `e03cfc0` 的 [run 45975880319](https://github.com/msly/yavo/actions/runs/45975880319) **6/6成功**；三平台原生普通驱动及Linux系统ASan+UBSan门通过。 首次run 45971497025的准备门因API索引触碰R6冻结输入而失败；提交修正后旧原生作业被并发策略取消。修正原字节恢复该输入，并让41个冻结Markdown输入的变更触发CI；完整准备门重新通过。后续run 45972361245的Windows测试helper输出CRLF、macOS覆盖输出保留0644两处失败已按原合同修正；修正提交e03cfc0只改driver和测试helper，runtime及冻结用例未改。 完整来源见[验证索引](compiler/validation/batch49-build-run-2026-11-27.json)。
- **macOS普通重建二进制**：完整文件哈希不同；全部1,262个不同字节位于代码签名区，前632,752字节、全部机器码/数据/装载命令/UUID相同，39个代码页哈希独立重算一致。输出名 `yavo-selfhost` / `rebuilt-selfhost` 进入CodeDirectory标识，导致签名字段长度和偏移变化。生成C固定点与运行验收通过；保留原始完整文件差异，详见[字节比较记录](compiler/validation/batch49-macos-binary-comparison-2026-11-27.json)。

## 30. 第五十批：结构化诊断、UTF-8 范围与不可变源码身份（2026-11-27，历史记录）

- **实现**：新增内部 `digest.yv`，纯 int 位运算 SHA256，编译器成为十个 Yavo 模块；`support` 统一 JSON 渲染，`lexer` 在 JSON 模式的文件 EOF 持有原始源码与摘要，既有 parser/types/codegen 的 fail 调用保留原位置和首错优先级。普通文本模式不保存这些快照。`check` 支持两种 JSON 拼写和前后位置；成功 exit0、首错 exit1；参数错 exit2，根读取/UTF-8 失败 exit3 且 stdout 为空。
- **冻结合同**：主合同、98 个固定案例与独立 oracle 在首次执行新 JSON 前冻结；旧 batch49 stage2 仅提供 80 个文本起点/消息观察。位置/范围按源字节独立定义，哈希来自 hashlib。两份 POSIX 特殊文件名的仓库存储名在执行前改为 Windows 可 checkout 名，逻辑路径、源字节和预期不变，amendment 保留旧身份。另 8 个 legacy CLI 案例在发现回归后、修复前单独冻结，旧 stage2 8/8 通过。
- **兼容修正**：初候选通过 98 JSON/CLI+80 text 后，审查发现普通 `check -legacy.yv` 和 `emit-c ... -o --json` 被误解释为选项；首次完整自举在 294 项处停止并排除验收。恢复原位置语法后，修正候选 98+80+8 及 8 项检查全过，再从新目录完整自举。原主合同及预期未放宽。
- **正式本机**：1063/1063、20/20、0 skip，七应用门和输入身份通过。C 1,684,975 字节，SHA256 `3e453870eb13aae13d310333cf3995f3a4f35e106e15f670febd95ff92f4f546`；Linux 二进制 682,864 字节，SHA256 `7553ed87ca0082ade3834a388eeeac956459d45553e8cf56568c400d7ad39f67`；stage2/3 逐字节一致。最终 stage1/stage2 JSON/CLI 196、文本 160、补充 16，372/372 命令；10 个 oracle 负控全部拒绝，FIFO 对根/已加载模块的修改证明使用此前快照。46 SHA256 向量经 stage0/stage1/stage2 Debug/Release 共 276 次通过，包括块边界、Unicode、NUL 与一百万个 a。
- **普通驱动与范围**：最终双 producer 114/114、9/9，本机实际 stage2 普通 build 自身的 C/二进制等于固定点，再普通 run 独立多模块程序。原 1063 清单和 Rust/runtime/lock 的 163 个来源文件字节不变；本机 Rust 完整结果引用同源 batch49 的 151/0/1，不冒充本批新运行。原 622 语料仍 119/394、去重 56/224，零退步/越界/超时；原 613 仍 117/392。
- **CI**：实现提交 `6e1d22f` 的 [run 45991816609](https://github.com/msly/yavo/actions/runs/45991816609) **6/6 成功**；三平台 SHA256、JSON 诊断和普通驱动门全部通过，Linux 实际 stage2 C 的 ASan+UBSan 诊断门通过。三份原生 ZIP 已下载并核对 GitHub 哈希，原始回执、源码和产物身份均已复核。Linux 编译器插桩门通过 98 JSON/CLI+80 text+8 supplement、10 负控与 4 次 FIFO 屏障；已有 program/compiler/self-compile/stress 门全部通过。Linux/macOS 双 producer 为 196+160+16，Windows 为 188+152+16，四个 POSIX 专属案例明确排除。当前 CI Rust Debug/Release 各为 Linux 完整 151/0/1、macOS 原生选定集 90/0/1、Windows 原生选定集 87/0/1。详见[验证索引](compiler/validation/batch50-json-diagnostics-2026-11-27.json)。
- **macOS 普通重建差异**：原始 stage2 与普通 build 自身的二进制各 634,224 字节，1,264 个差异字节全部位于 1,376 字节的代码签名区；Mach-O 头、加载命令、代码/数据节和重算的代码页哈希一致。签名标识分别含输出名 `yavo-selfhost`、`rebuilt-selfhost`，连带改变标识长度、哈希表偏移和签名 blob 长度。两份原始文件保留不同哈希，详见[独立原始字节比较](compiler/validation/batch50-macos-binary-comparison-2026-11-27.json)。
- **下一批**：标准库错误值与 catch e 优先；独立定义命名错误、错误显示/匹配/传播和拥有资源清理，再以未改原文暴露后续阻塞。SH-3 默认接替、正式性能和成本仍未完成。

## 31. 第五十一批：标准错误值、完整 Result 与真实 I/O（2026-11-27）

- **实现范围**：`fs.Error`、`io.Error`、`os.Error`、`process.Error`为独立名义Copy枚举，载荷保留真实int；prelude `Utf8Error`为Copy struct。支持上下文`.Utf8(offset: n)`/`.Io(code: n)`与零载荷构造、参数/返回/普通struct字段、标准错误显示及标准Error-only match。match只求值一次，沿已有分支状态合并与临时/局部清理处理拥有结果和return/break/continue。
- **完整Result**：fs.readText/writeNewText/tempDir/removeFile/removeDir/sameFile、io.readAll、os.env、process.run、String.fromUtf8可保存、返回、try或命名catch。catch必须终止；错误绑定不可变、不越域、不遮蔽既有局部。String.fromUtf8成功或失败均只消费一次Vec[byte]；不同Error不能隐式传播转换。
- **边界**：std导入不引入短名Error；用户同名类型继续普通解析。直接Error/Utf8Error Vec、Optional与tuple、一般用户payload enum及match、Result/Optional模式、arrow catch、io.readLine、fs.writeText均未开放。`fs.Error.Utf8(...)`一类qualified payload构造维持旧stage0的U0001；Error比较E0501，Utf8Error直接显示E0001。
- **独立合同与修订**：73新例按30run、29reject、10unsupported、4shared_unsupported预先判定；10原例仅提升分类，源字节不变。73个新增语义用例中，一项最初使用 `['a', 0xE2, 0x82]`，触及既有非十进制词法 U0001 边界。按显式唯一 amendment 新增等值 `['a', 226, 130]` 源文件，并只替换该 manifest 项的 file；原稿、原 freeze、原 manifest 快照和首次候选失败全部保留。旧 stage0 对原/新源 Debug/Release 的4次执行均输出 `1\n`，预期未改；正式 stage0 接受原稿，stage1/2仍报 U0001。 语义/IO freeze及amendment合计绑定101输入，当前manifest1136；[合同](selfhost/tests/errors51/CONTRACT.md)和[修订](selfhost/tests/errors51/semantic-amendment.json)分别保留。
- **真实IO门**：48固定场景独立oracle覆盖Unicode/NUL、UTF-8偏移、IO失败、路径/参数错误、独占写不覆盖、临时目录/删除/身份、环境缺失与空值、子进程非零正常退出与启动失败；native errno只检非零，合成payload另验精确显示。三个实际前端各D/R、每次独立输入目录，验精确stdout/stderr/exit及前后文件树；Linux/macOS288、Windows276（目录stdin和无效native UTF-8环境两例不适用）。6oracle控制、4checked-exit清理控制、3原hex边界另计；Linux原stage0/最终stage2 C的GCC ASan+UBSan96场景及3能力控制是独立门。
- **环境隔离**：bootstrap只对run/panic接受`environment`（仅name/PATH，str或null）及`isolated_cwd`；执行时逐producer/模式新建cwd，编译环境不变。program sanitizer bundle保留同一配置，ASAN/UBSAN/YAVO_ALLOC_CHECK不可覆盖；5个真实子进程与27项非法参数负控已验证。
- **正式本机**：1136/1136、20/20、0skip；七应用兼容门通过。C **1,774,302字节**、SHA256 `25d8e8a287e3997ca157bc1362df371f10b1abe96c406b36452f206cef95f7f7`；Linux二进制 **729,968字节**、SHA256 `179cb25e6a07503e085cb58cfd703ea2839bd7dcce0bb94fcaca8495d01dcbfb`；stage2/3分别逐字节相同。标准错误288/288、9检查通过，本机sanitizers off；JSON/text/supplement196/160/16、SHA256276、普通driver114/9和普通重建闭环通过。
- **原始语料与Rust**：622源字节和stage0分类不变，119→125/394、56→62/224，0退步/越界/超时。6个原入口经12场景、48次stage0/最终stage2 D/R运行通过。清单1136=319run+34panic+600reject+141unsupported+42shared_unsupported；原1063源码不变。本批未重跑本机 Rust 全量；当前 CI 实际日志为Linux完整 Debug/Release各151/0/1，macOS原生选定 Debug/Release各90/0/1，Windows原生选定 Debug/Release各87/0/1。
- **CI与归档**：实现提交 `76915bc` 的 [run 46028799189](https://github.com/msly/yavo/actions/runs/46028799189) **6/6 成功**；三平台标准错误六产物门分别通过 Linux/macOS 288、Windows 276 次，Linux 原 stage0 与实际最终 stage2 C 的独立 ASan+UBSan 通过96次。三份原生 ZIP 的 GitHub 大小/哈希、原始回执、源输入和产物身份已复核。 首次 [run 46018585973](https://github.com/msly/yavo/actions/runs/46018585973) 为5/6：Windows新错误门因原生反斜杠与冻结POSIX路径比较不等，在发射C和执行场景前退出。该处已改用 `.as_posix()`，路径正负控8/8、本机错误门288/288复验通过；首次失败和原始归档保留。 正式审计复核实际编译器/原始C/二进制身份、101冻结输入、原始命令与字节流、前后文件树、环境与sanitizer控制；ZIP身份和TAR安全索引独立核验。[验证索引](compiler/validation/batch51-standard-errors-2026-11-27.json)。
- **下一批与目标**：下一批优先 Copy 元组 Vec：当前首阻塞共25路径/11份入口字节，其中Copy为22/8，另3/3是包含String的拥有型元组。先冻结空/非空构造、push/pop、字段及参数/返回、索引读写/遍历与边界诊断，再用原文暴露后续限制。Map值首阻塞27/14混合Counter、元组、String、Vec和Set，不统一归入Copy。首阻塞计数不等于预期覆盖增量。 SH-4仍3/3，本测试driver不另计正式应用；SH-3默认接替、正式性能与成本仍未完成。

## 32. 第五十二批：验收分层与方向调整（2026-11-28）

- **验收**：validation-policy.json 当前batch52、baseline61b17c4、N=5。Core保留三平台stage1→2→3固定点、稳定核心和新增/变更用例、原622源分类与资源记录；Full在55/60…、tag、manual full或milestone触发，不能降级。原重型入口保留，详细结果见本批索引。
- **选题**：subset-features从stage0完整模块图、AST和typed HIR收集已建模结构阻塞；subset_sweep继续到后续函数/模块并按完整特性组合列候选。流敏感所有权及未建模结构显式unknown；当前check仍严格拒绝不支持代码。标准Error-only match必须归并通用实现，不长期保留两套。
- **词法**：0x/0b/0o/分隔符归一为现有十进制token；u128词法容量和int/byte上下文范围分开。原utf8_consumed_failure.yv恢复，旧freeze/amendment保留历史身份。首次12abcE+3误判浮点已修正并补回归。
- **平台已知缺口（单列）**：第51批macOS/Windows Rust仅native选定集，未覆盖build_cache、conformance、harness、p0_regressions、targets、verify；第55批逐套件补齐可移植部分。Windows标准错误门缺env_invalid_utf8与stdin_read_error：前者原始字节环境在Win32不适用，补Unicode/转换错误对应例；后者补可控句柄/管道读错例。WindowsRSS目前null，待原生计量；详见SH-3清单。
- **报告**：每批只写交付、覆盖变化、失败/修正、下一批，数字、命令和原始证据放验证索引。历史第51批首页另存 history/handoff-batch51-summary.md，第31节原始记录未改。

## 33. 第五十三批：通用模式与拥有枚举（2026-11-28）

- 共同Pattern树、variant描述和唯一matchValue处理用户enum、标准Error、Optional/Result及scalar通配/绑定；矩阵穷尽检查覆盖嵌套和多字段关联，没有固定tag位数限制。
- 已有place借用；拥有临时值绑定搬出后置零，未绑定字段进入arm前释放。只读参数视图保留来源，局部/临时视图仍有U0001边界。Utf8Error保持struct，标准Error nominal身份与ABI不变。
- 新59语义用例、1字面量全ASCII/UTF8回环；12旧unsupported以原稿提升。旧diagnostics冻结历史不改，通过diagnostics53分层提升与独立C模板升级生效。
- 本批新增枚举析构/布局，policy batch53 baseline5fa6401 milestone=true；触发一次Full。普通批次继续Core，第55批仍为周期Full。完成信息与最终commit/CI见[索引](compiler/validation/batch53-delivery-2026-11-28.json)。
- 已知参考编译器缺口：stage0的loans_of未传播Match结果；生成C可在返回view前drop拥有String。本批selfhost拒绝，下一批修stage0并将对应边界迁为双方拒绝。此问题与SH-3默认切换无关，不能等切换完成再修。
- 第32节平台缺口仍在：原生selected Rust套件、Windows两I/O场景与RSS缺口没有被本批新模式覆盖自动关闭。成本计量环境阻塞亦未关闭。


## 34. 第54批：借用来源、隔离计量与CI协议

[交付索引](compiler/validation/batch54-delivery-2026-11-28.json)、[借用审计](compiler/validation/batch54-borrow-provenance-2026-11-28.json)、[性能汇总](compiler/validation/batch54-paired-performance-2026-11-28.json)、[完整原始性能报告](compiler/validation/batch54-paired-performance-raw-2026-11-28.json)、[外部P0 sanitizer回执](compiler/validation/batch54-p0-sanitizers-2026-11-28.json)。

| 验收 / 结果 | 证据与范围 |
| --- | --- |
| 本机Core | 90/90用例、13/13辅助检查、C与二进制固定点；校准399/0/3。固定原语料135/394、模块图68/224，接受集合无增减。 |
| 借用修复 | 34种AST表达式、9类C清理边界；7+6组Rust借用回归、17个P0精确诊断、59模式合同。3条旧源码不改，仅迁移为E0305/E0303/E0303参考拒绝；selfhost为U0001/U0001/E0303。 |
| 外部P0 sanitizer | cec3862 / run46132191802 / job140939620892成功；50run+15panic、零排除，clean正控制及ASan UAF/UBSan overflow负控制通过。原始P0 cwd、EOF和输出合同全部绑定。 |
| 独立性能 | 同run job140939620862成功；199原始usage，精确52/53输入配对、当前54PCH单列；每样本负载/CPU/进程及wait4原始数据保留。12个PCH arm均≤200ms，条件阶段诊断未触发。 |
| 最终三平台Core | e58f5e5 / run46133275430成功，plan加三平台4项执行全部成功、4项按policy跳过；三平台各90/90及13/13，校准399/0/3、原622字节与接受集合一致。每平台只读5份JSON回执，未做Full成员审计；专项producer仍绑定cec3862。 |

两次失败均如实保留。505f5f9的run46132017263在作业创建前因job级env使用runner.temp失败，未执行任何测试或采样；cec3862将其移到测量step。随后三平台均在旧subset_features断言失败：旧测试仍要求stage0接受escaping_view，新checker正确报E0305。三条迁移负例现在严格核对退出1、来源分类及E0305/E0303/E0303，合法borrow_return仍证明结构模型不声称流敏感完整；本机该门15/15通过。该轮独立性能和sanitizer作业各自成功，未将整轮失败冒充全绿。

为避免重做已完成专项，policy记录cec3862的producer/run/job、不可变报告SHA及输入等价约束，关闭54一次性触发；三平台Core必须在修复head通过。55仍按周期Full执行P0 sanitizer。该复用只适用于未改编译器/runtime/selfhost/workload/测量器/导出器输入的测试或报告修正；真实输入改变须重新专项验证。

历史C−16.07%与ELF+4.55%来自旧服务器的精确产物，字节身份有效。新独立CI在自身路径/CPU条件下为C−16.02%、ELF+4.53%，不能混用绝对大小。新.text净增32,688 B，codegen模块+28,609 B、types+1,817 B、parser+1,628 B；旧已存在的printValue与outputValue合并净增1,687 B，避免把内联变化误记为全新增逻辑。字符串只改变C字面量拼写的控制得到完全相同的773,080 B二进制。后端7/7对较慢、中位配对比+4.15%；它记录整组编译器变更的净构建成本，未对编译耗时做逐函数剖析，也不能还原旧共享主机12.2→13.9秒的因果来源。

平台已知缺口继续单列：macOS/Windows Full目前选定14个Rust套件；Windows标准错误门的env_invalid_utf8和stdin_read_error是POSIX场景，原生对应测试计划55；Windows峰值RSS仍null。原生完整Rust套件的可移植/平台前提分类及可移植项补齐按路线图55执行。成本实验现为明确等待API配置决策，建议gpt-6.2-sol/high与10美元总上限仅为提案，未获付费执行授权。

下一批：恢复完整元组与拥有载荷的共同表示/生命周期工作，按全部已识别阻塞集合排序并以原稿实编译确认收益；完成55周期Full及平台缺口核对。SH-3完整工作包0/8、剩余8，覆盖51–54批125→125→135→135（固定分母394）；本批新增覆盖0，原第65–66批窗口保留，偏差显式重估。

## 35. 第55至57批：组合类型、Optional控制流与通用引用

55批本机覆盖152/394，56批165/394，57批175/394；各批实际交付、修正、固定点与原稿执行逐项见[55](compiler/validation/batch55-delivery-2026-11-30.json)、[56](compiler/validation/batch56-delivery-2026-11-30.json)、[57](compiler/validation/batch57-delivery-2026-11-30.json)。原分母394、模块图224不变。CI状态以第1节和各批producer资格为准；本节不把候选、历史通过或本机Core充当当前三平台验收。

## 36. 路线调整：先切换，再扩充（2026-12-02）

**为什么调整。** 自举固定点 2026-11-23 就完成了。SH-3 把“接替”定义为“selfhost 覆盖 stage0 全部语义（394 个原稿）并逐位对齐”，于是每个能力要在 Rust 与 Yavo 各做一遍，近 16 批覆盖只有 125→181/394，批次精力大多在证据材料上。用户决定：目标是摆脱 Rust 依赖，先切换再扩充；“比 Rust 便宜”不作目标。

**阶段 A：切换。**

| 项 | 内容 | 状态 |
| --- | --- | --- |
| A1 C 种子 | `selfhost/seed/yavo-selfhost.c` + `SEED.json`；`tools/seed/seed.py build/check/update/install-zig`；CI 作业 `seed`（三平台，不需要 cargo，子进程 PATH 去掉 cargo/rustc/rustup） | 已完成并本机通过：约 70 秒从种子构建到固定点（c1==c2、S1==S2），含冒烟与三个示例应用；三平台 CI 已确认（提交 dee876d，运行 46814108440，11 个作业全绿，Linux 生成的种子在 macOS 与 Windows 上逐字节复现） |
| A2 冻结 stage0 | `compiler/src` 不再加语言能力；语义以 docs/semantics.md 为准；stage0 只当对照裁判（selfhost 接受 ⊆ stage0 接受、运行输出对照） | 本节与决定 31 |
| A3 默认入口 | 种子构建产出 `build/seed/yavo`（同一二进制也叫 `yavo-selfhost`）；它提供 check / emit-c / build / run，驱动不委托 Rust（非空 `YAVO_CC` 被拒绝）。第22批接通 build/run JSON，第23批接通 `check --emit-c`，第24批接通 `build --emit-c`，第25批接通六项 `build --target`，第26批接通与宿主 OS、CPU 匹配的 `run --target`。待迁移入口包括 `fix`、`verify`、`allocations` 和编译器内 `toolchain`，命令对照表见 selfhost/seed/README.md。锁定 Zig 可由 Rust-free 的 `seed.py install-zig` 安装；当前语义边界见 selfhost/README.md | 已完成；剩余命令并入阶段 B |
| A4 内部整理 | ① `lastNameUse` 全表达式池扫描已改为 Program.nameTokens 有序索引 + 二分，语义不变：前端自编译 0.57s→0.12s，622 个原稿加 2 个编译器入口的新旧编译器退出码/输出/生成 C 逐字节一致（`tools/seed/diff_compilers.py`），完整 bootstrap 套件 123/123、13/13 检查通过，种子已更新。② 拆分 codegen.yv：**未做**。codegen.yv 是检查与发射融合的单遍实现（207 个函数、共享一个可变 Generator），check/borrow/emit 不是机械的文件切分，需要先设计独立检查遍；留到方法/接口可用之后 | ① 完成；② 推迟 |

**阶段 B：在 Yavo 里扩充。** 顺序按“编译器自己想用的”与“agent 写普通程序最常用的”：方法/接口 → 数值与浮点 → 闭包与 sortBy → Map/Set → 切片 → 标准库模块 → Box → 并发。验收用 stage0 已有的正例与负例 fixture；覆盖率只作副产品。某能力完成并有独立 fixture 后，对照裁判里对应部分撤出；常用能力齐备后整体退役 stage0。

**阶段 C：agent 体验回归（轻量）。** 每隔几批用固定的 24 题只记录首次编译通过率、修复轮数、诊断质量，不比较 Rust、不计费。

**验收（取代决定 25/26 的逐批材料）。** 功能测试、固定点、三平台 CI；回执留在 CI artifacts，不再提交大 JSON；Full 只在里程碑做。

**种子规则。** 改动任一编译器模块、`compiler/runtime/yavo_rt.h` 或 Zig 版本后，`seed.py check` 会失败，须运行 `seed.py update` 并同提交种子。种子编译器只能编译它理解的语法：新特性先实现、不在编译器自身源码里使用，更新种子后才可使用。生成 C 嵌入源码路径，只能在源码目录内执行 `emit-c main.yv`（见 selfhost/seed/README.md）。

**已知前提（已验证）。** 种子在 Linux x86_64 生成；CI 的 `seed` 作业已在三个平台上确认重新生成逐字节一致（运行 46814108440）。

## 37. 阶段 B 第一批：定宽整数（2026-12-02）

方法/接口排在最前，但先做了数值里的定宽整数，因为它不依赖新的类型系统机制，改动面清楚，且 stage0 已有的 numeric 与 abs 夹具可直接当验收。浮点留到下一批。

**新增能力。** `i8 i16 i32 u16 u32 u64`（`i64`/`u8` 是已有 `int`/`byte` 的别名，行为不变）。算术、比较、位运算、移位、`abs`、`sort`、打印、字面量范围检查都按各自宽度处理；溢出、除零、`MIN / -1`、移位量越界、转换越界分别报 docs/semantics.md §7 的 P-OVERFLOW、P-DIV-ZERO、P-DIV-OVERFLOW、P-SHIFT、P-CONVERT。`T(x)` 是检查转换，`T.wrap(x)` 是显式回绕，`T.min` / `T.max` 是类型常量；对整数类型的其他成员报 U0001。

**实现落点。** `model.yv` 的 `BasicType` 追加六个枚举值；`parser.yv` 的 `typeAtom` 认这些拼写；`types.yv` 里 `isInteger`、`integerKind`、`integerSuffix`、`integerSigned`、`integerMaxDigits`、`integerMinMagnitude`、`integerLiteralMacro`、`integerLimitStem` 一组帮助函数；`codegen.yv` 的 `integerOperation`、`shiftAmount`、`printValue`、`callValue`、`wrapConversion`、`integerLimit`、数字字面量与一元负号、`sort`；`compiler/runtime/yavo_rt.h` 不变，沿用已有的 `yv_<op>_<suffix>`、`yv_conv_<from>_<to>`、`yv_cmp_<suffix>` 系列。`peekType` 保持原样（它只做泛型推断用的纯查询，必须与 stage0 的 `peek_ty` 一致）。

**验证。**
- 对照裁判：`tools/seed/diff_compilers.py` 在 622 个原稿加编译器入口上新旧对比，零回退；现在分类为“新增接受 / 不变 / 回退”，只有回退使检查失败，`--verbose` 列出明细。
- 原稿扫描（`tools/ci/subset_core.py`）：181 → 208 / 394，分母不变。
- 新夹具 26 个，在 `selfhost/tests/integers60/`（panic 11、reject 9 加 `member` 一个 shared_unsupported U0001、其余 5 个为正例）；另有 4 个原 `unsupported/` 夹具改为 run 并记入 `promotions`：`numeric_conversion`、`numeric_type_constant`、`abs43_other_integer`，以及 `sort45_byte`（`Vec[byte]` 排序，由全量 bootstrap 暴露出旧预期过时，stage0 输出 `1`，已核对一致）。
- 本机：全量 bootstrap 1391 项通过（唯一的真实失败是上面的 `sort45_byte` 旧预期，另有一项 `inputs_unchanged_during_run` 是因为运行中改了 cases.json）；修正后 core 档 166 项全过，驱动检查 114/114；`seed.py update` 达到固定点，`build --require-current --with-apps` 通过。三平台 CI 以推送后的运行为准。
- 首次推送（7b8527f）后 Native Linux 在两处与分析器相关的检查失败，随后修正：`compiler/tests/subset_features.rs` 里仍指向已移走的 `unsupported/sort45_byte.yv`，改指 `run/sort45_byte.yv`（冻结的 batch52 画像仍标出 `sort_general`，该测试检查的正是这一点）；`selfhost/calibrate_subset.py` 要求每个 run/panic 夹具在 Rust 分析器画像里没有阻塞项，而分析器已冻结、不认识定宽整数，所以对冻结之后的批次（常量 `POST_FREEZE_BATCHES`，现为 `integers60`）只要求 selfhost 接受，分析器的原始阻塞项仍记录在回执里。以后每个新批次的 `batch` 名加进这个集合，不再改 Rust 分析器。
- 种子已按规则更新（本批源码里没有使用定宽整数；以后的提交可以用）。

**不在本批。** 浮点、整数与浮点的转换、`u64` 的十进制以外字面量；这些都按未支持处理，报原有诊断。

## 38. 阶段 B 第二批：方法（2026-12-02）

方法/接口原定排最前；定宽整数先做之后，本批做方法，接口留到下一批（接口依赖方法，且要动态分派与 `: Drop`，单独成批更稳）。

**新增能力。** 非泛型 struct/enum 里的 `fn` 成员（`pub fn` 可跨模块）：`self`（只读）、`inout self`、`sink self`、无 `self` 的静态函数；`recv.m(args)`、`Type.f(args)`、`module.Type.f(args)`；`self` 只在方法体内是保留字；用户方法优先于同名内置方法；同名自由函数、字段同名、嵌套 `self` 调用、返回 `str of self` 都和 stage0 一致。`inout self` 接收者按 two-phase 预留：参数可以读接收者（`c.add(c.total)`），不能改它，也不能带指向它的借用（E0403）。泛型方法、泛型类型的方法、索引位置上的 `inout` 接收者仍是 U0001。

**实现落点。** `model.yv`：`Function` 增 `owner`（Program.types 下标）与 `hasSelf`。`parser.yv`：`parseFunction` 接受接收者并把 `self` 作为第一个形参（`inout`→byRef，`sink`→consuming），方法体内 `State.inMethod` 让 `self` 成为合法名字；`aggregate` 成员循环接受 `fn`/`pub fn`。`codegen.yv`：`userCall` 增 `receiver` 参数（隐式第 0 个实参，inout 接收者走 `g.reservations` 而不是 `inoutLocks`，并对每个实参检查是否仍指向接收者）；`methodValue` 先处理静态调用（含模块限定类型），再按新的不失败查询 `receiverType` 分派到用户方法，然后才走内置方法；`peekType` 保持纯查询、不认用户方法。

**验证。**
- 对照裁判：622 个原稿新旧对比零回退；新增接受 4 个（`run_methods.yv`、两个 T03、r4/T02）；7 个仍被拒绝的原稿只是拒绝理由从“methods are outside”变成下一个未支持点（接口、非 String 的 Map 键、Vec 方法等）。
- 原稿扫描：selfhost 接受 208 → 212 / 394。
- 新夹具 26 个，在 `selfhost/tests/methods61/`（正例 10 个加一个跨模块目录 `mod_basic/`、reject 15 个，全部与 stage0 的首个诊断码一致）；旧的 `unsupported_struct_method` 改为 run 并记入 `promotions`，批次改标 `methods61`；`methods61` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`。
- 本机：core 档 180 项全过（固定点达成）；`subset_core` 550/0/3；Rust `subset_features` 26 项与四个借用回归测试集全过；种子已更新（本批源码没有使用方法，以后的提交可以用）。

**已知差异（可接受）。** 一个文件里同时有“签名错误”和“函数体错误”时，selfhost 先报签名类（如 E0302），stage0 按位置先报函数体类（E0401），所以 `compiler/tests/p0/errors_methods.yv` 这种多错误文件的首个诊断码不同；单错误夹具全部一致。索引位置上的 `inout` 方法调用，stage0 报 E0403，selfhost 报 U0001；`Self` 类型别名两边都未支持，stage0 报 E0020，selfhost 报 U0001。

**不在本批。** 接口（`interface`、`struct X: Iface`、`: Drop`、泛型约束）、泛型方法、方法值/函数指针。

## 39. 阶段 B 第三批：浮点数（2026-12-02）

按既定顺序做 `f64`/`f32`，编译器自己的源码仍不使用浮点；所有行为以 stage0 为裁判。

**新增能力。** `f64`/`f32` 类型和十进制字面量（需要 `.数字` 或指数；去下划线；溢出为无穷是 E0003，写法错误是 E0020；整数字面量在浮点上下文里变成浮点，整数变量不隐式转换，E0001）；`+ - * /`、一元负号、IEEE 比较、`+= -= *= /=`；转换 `f64(x)`/`f32(x)`/`int(f)`/`i8(f)` 等（浮点转整数向零截断，NaN 或越界是 P-FLOAT-CONVERT）；`print`/`println`/`format`/`${x}`/`${x:.N}`；浮点的 `min`/`max`/`abs`；`std/math`（`sqrt floor ceil round pow`、`math.pi`、`math.e`）；`s.parseFloat()` 得 `?f64`；浮点用于 struct/enum 字段、字段默认值、Vec、切片、参数、返回、`take`。`%`、位运算、整数浮点混合（非字面量）、`f32` 与 `f64` 混用是 E0001；浮点做 Map 键、Set 元素、`sort`/`contains`、`T: Ord` 是 E0501（与 stage0 同码）。

**实现落点。** `lexer.yv`：新 `TokenKind.Float`；`floatToken` 扫描小数/指数并重建去下划线文本；有限性在文本上判定（阈值取 2^1024−2^970 的 309 位十进制串，按有效位与量级比较，指数夹到 1e8），所以编译器不需要浮点运算。`model.yv`：`BasicType` 增 `F64`/`F32`，`ExprKind.Float`，`SourceFile.importsMath`。`types.yv`：`isFloat`/`floatKind`，C 类型 `double`/`float`，默认值，`checkDefault`（整数字面量可作浮点默认值，浮点字面量不能作整数）。`codegen.yv`：浮点运算每次落在独立临时变量（避免 FMA 合并，与 stage0 逐位一致）；转换走 `yv_f2i_<后缀>`；`:.N` 走 `yv_out_fixed`；`mathCall`；`parseFloat` 走 `yv_str_parse_float`；`sortValue`/Map 键/Set 元素/`contains` 对浮点给 E0501。`parser.yv`：类型名 `f64`/`f32`、`use std/math`。

**验证。**
- 对照裁判：约 60 个小程序（字面量类型推断、转换、`:.N`、math、parseFloat、聚合字段、泛型、take、各类 E0001/E0003/E0020/E0501）逐项对比 stage0 的“接受/拒绝、首个诊断码、运行输出”，全部一致；新旧自举编译器 622 个原稿对比见下。
- 新夹具 40 个，在 `selfhost/tests/floats62/`（run 6、panic 6、reject 28，诊断码均与 stage0 一致）；4 个旧 unsupported 夹具（`unsupported_float`、`unsupported_format_float`、`abs43_float`、`minmax44_float`）以原稿提升为 run 并记入 `promotions`；`floats62` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`。
- 诊断冻结体系：`diagnostics50` 里的 `unsupported_float`（`1.25+4`）和 `unsupported_exponent`（`1e-2+4`）现在是合法程序；按第 52/53 批的做法新增第三层显式提升 `selfhost/tests/diagnostics62/promotions.json`，`selfhost_diagnostics.py`/`selfhost_compiler_sanitize.py`/`diagnostics52/test_promotions.py` 同步（三层、98 项清单不变）。
- 种子已更新（本批源码没有使用浮点）。

**已知差异（可接受）。** 多错误文件（如 `compiler/tests/p0/errors_floats.yv`）首个诊断码可能与 stage0 不同（selfhost 先报签名/声明类，stage0 按位置）；诊断列号使用 selfhost 自己的锚点（运算符/表达式起点），不与 stage0 逐列比较。`12abcE+3` 这类“非法后缀后跟指数”的输入保持冻结诊断期望（`invalid integer literal`，范围 `12abcE`），与 stage0 的文字不同、错误码都是 E0020。

**遗留问题（非本批引入；已在第 40 节修复）。** 用候选模式（`selfhost_diagnostics.py --candidate`）跑 `diagnostics50` 的 98 项，97 项通过；`immutable_assignment` 不通过：第 57 批起 `let` 局部的赋值报“cannot modify a read-only value”，冻结期望仍是旧文案“cannot assign through an immutable local or parameter”（E0014、位置一致，只是消息不同）。用方法批的二进制同样失败，所以不是浮点引入的；Full 档在批 57 之后没有跑过，所以一直没暴露。

**不在本批。** `totalCmp`（需要 `Ordering`，与 `sortBy` 闭包同批）、闭包、浮点作 Map 值、`Vec[f64].join` 等 Vec 方法、`match` 浮点模式。下一批：闭包与 `sortBy`。

## 40. 阶段 B 第四批：闭包与 `sortBy`（2026-12-02）

按既定顺序做闭包；编译器自己的源码仍不使用闭包，所有行为以 stage0 为裁判。批次标签 `closures63`。

**先修的遗留问题。** 第 39 节记录的 `immutable_assignment` 冻结诊断不一致：赋值给 `let` 局部时 selfhost 报“cannot modify a read-only value”，冻结期望是“cannot assign through an immutable local or parameter”（E0014，位置一致）。已把 Assign 处的文案恢复为冻结文案；`selfhost_diagnostics.py --candidate` 现在 98/98、文本 80/80、补充 8/8。

**新增能力。**
- 闭包字面量只能直接作为 `Vec.sortBy`、`Map.update`、`Heap.by` 的实参。参数可不写类型或写类型（必须等于期望类型，E0001）；参数个数 E0012；表达式体按期望返回类型检查（E0001）；块体必须每条路径都终止（E0013）。具名函数、带括号的闭包是 E0001；存成变量的闭包（`let f = ...`）在两个编译器里都是 U0001。
- 捕获：闭包体里指向外层局部的自由变量是捕获，变成提升后 C 函数的只读形参；拥有型值只借用不移动。赋值捕获 E0014，移出拥有型捕获 E0401，使用已移动的捕获 E0402，`&inout` 值 U0001。
- `v.sortBy((a, b) => a < b)`：接收者必须是可写位置，Vec 以外 U0001，一个实参（E0012），闭包回答“a 是否排在 b 前”；稳定归并排序，对任何比较器（`<=`、恒真）都终止，结果与 stage0 一致；闭包里用到正被排序的向量是 E0102；浮点、String、带字段的结构体等 Vec 元素都有用例。
- `m.update(key, init, (n) => ...)`：仅 `Map[String, int/bool/byte]`；key 不存在时从 `init` 起算再应用闭包（首次得到 `init` 的闭包结果）；key/init 用到 map 是 E0403，闭包用到 map 是 E0102；闭包里的整数溢出与普通运算一样 panic。

**实现落点。** `model.yv`：`Expression.typeStart`；闭包布局写在注释里（参数名 token 在 `nameStart/nameCount`，类型在 `typeArgs[typeStart..]`，未写类型记 `Unknown`，表达式体放 `left`，块体语句放 `args` 且 `left == -1`，`extra` 为闭包最后一个 token）。`parser.yv`：`closure()` 支持类型与块体。`codegen.yv`：`liftClosure`（预扫描 `p.nameTokens` 范围确定捕获，嵌套 `Generator` 生成 `static ... sh_closure_N(...)` 放进 `g.comparators`）、`sortByValue`（`sortTarget`/`sortValue` 拆分，C 端复用 `yv_sort_ctx` 的上下文比较器 + 蹦床）、`mapUpdateClosure`；`heapConstructor` 对块体/带类型闭包给 U0001。运行时未改。

**验证。**
- 对照裁判：约 60 个小程序逐项对比 stage0 的“接受/拒绝、首个诊断码、运行输出”，除故意的“重绑定捕获名”（见下）外全部一致。
- 新夹具 42 个，在 `selfhost/tests/closures63/`（run 12、panic 2、reject 25 个与 stage0 同码、共同 U0001 2、unsupported 1）；`tuple43_pair_closure_boundary` 以原稿提升为 run 并记入 `promotions`；`closures63` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`。诊断冻结体系不需要新的提升层。
- 新旧自举编译器在 622 个原稿上：0 回归，新增接受 14 个（stage0 也接受），16 个改变的拒绝都是 U0001 的位置或措辞变化（含 `totalCmp`）。
- 种子已更新（本批源码没有使用闭包）。

**已知差异（可接受）。** 闭包体里重新声明一个与捕获同名的局部（`let q = a` 而外层有 `q`）stage0 接受，selfhost 给 U0001（`unsupported_closure_rebind`）；`Map.update` 只支持 int/bool/byte 值，Map[String, Vec]/f64 值是 U0001。多错误文件的首个诊断码可能与 stage0 不同，沿用第 39 节的说明。

**明确推迟：`Ordering` / `totalCmp`。** 需要内置枚举，用户类型还需要 `Ord` 接口，所以与“接口”一起做（或做成接口之前的一个小步）。因此 `a.totalCmp(b)` 目前仍是 U0001，`Vec[f64]` 排序请用 `sortBy((a, b) => a < b)`。

**不在本批。** 存储、返回、逃逸的闭包；`Map.update` 以外的 Map 回调方法；`Heap.by` 带捕获/块体/类型参数；`totalCmp`。下一批：Map/Set（更完整的 API 与遍历）。

## 41. 阶段 B 第五批：Map/Set（2026-12-02）

按既定顺序做 Map/Set；编译器自己的源码仍不使用新能力，所有行为以 stage0 为裁判。批次标签 `mapset64`。先用 `/tmp` 里的脚本把 622 个原稿中 stage0 接受的程序按“第一个 U0001”统计，结果是“拥有型 Map 值”缺口最大，所以先补它，再补 Set 遍历。

**新增能力。**
- 拥有型 Map 值：`Map[String, V]` 的 `V` 可以是所有数值标量、bool、byte（原有），也可以是 String、Vec、Set、嵌套 Map、具名 struct/enum、平坦元组。`set` 消费键和值并释放被覆盖的旧值；`get`/`getMut` 返回 `?&V`/`?&inout V`（由 `if let` 消费，借用期间冲突使用是 E0102）；`remove` 返回拥有型 `?V`；`clone` 递归克隆；`drop` 释放所有存活的键和值；`getCopy` 对拥有型值是 E0404；把变量放进 `set` 之后再使用是 E0402；携带借用的值类型（`str`、切片、引用）是 U0001（“Map values that carry borrows”），其它不支持的值类型是 U0001（“Map values of this type”）。
- 双绑定遍历 `for k, v in m`：拥有型值绑定为只读视图（和 Vec 元素一样，不移动、不释放，遍历期间 Map 被冻结）。
- Set 遍历：`for x in s` 按插入顺序，`x` 是只读借用 String；两个绑定是 E0001，`for x in &s` 是 E0103，循环里增删 Set 是 E0102，移动 `x` 是 E0404。
- 顺带放开一个旧限制：通过引用拿到的 Map/Set（`for mm in vecOfMaps { for k, v in mm ... }`、`&Map` 形参）现在可以遍历；临时结构体的 Map 字段仍是 E0305，和 stage0 一致。

**实现落点。** `parser.yv`：`mapValueAllowed`，`mapType` 对不支持的值类型报 U0001。`types.yv`：`resolveInner` 拒绝携带借用的 Map 值。`codegen.yv`：`mapHelper` 给拥有型值按元素类型编号命名（int/bool/byte 的旧命名与发射保持不变，所以此前接受的程序生成的 C 逐字节一致）；`mapLifecycle` 按 `needsDrop`/`cloneable` 生成 drop/clone/set 的释放与克隆代码，`declarations` 在任一拥有型 Map 出现时提前声明 `sh_vec_clone_copy` 和各 Map 的 drop/clone 原型；`mapUpdate` 的 set 路径对值做 `takeValue`/`zeroValue`；`mapLoopHeader` 同时处理 Map 和 Set（Set 只有键绑定）；`forLoopStatement` 的 `&` 迭代对 Set 给 E0001/E0103。运行时未改。

**验证。**
- 对照裁判：约 55 个小程序逐项对比 stage0 的“接受/拒绝、首个诊断码、运行输出、`YAVO_ALLOC_CHECK=1` 分配检查”，全部一致（含 Vec 里的 Map、`&Map` 形参、结构体字段、嵌套 Map 与 Set 邻接表）。
- 新夹具 43 个，在 `selfhost/tests/mapset64/`（run 29、panic 1、reject 12 个与 stage0 同码、unsupported 1）；`map_string_value`、`map_enum_value`、`set47_iterate` 三个旧 unsupported 原样晋升为 run 并记入 `promotions`；`mapset64` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`；`subset_sweep.py` 把两条新措辞归入 `map_values`。诊断冻结体系不需要新的提升层。
- 新旧自举编译器在 622 个原稿上：0 回归，新增接受 8 个（233 → 241，stage0 也接受），31 个改变的拒绝是 U0001 的位置或措辞变化。
- 本机：core 档全部通过（固定点达成）；`subset_core` 614/0/3；Rust `subset_features` 26 项与四个借用回归测试集全过；`selfhost_diagnostics.py --candidate` 98/98、文本 80/80、补充 8/8；`diagnostics52/test_promotions.py` 9 项、`seed_test.py` 5 项通过，`seed.py check` 为 current。
- 种子已更新（本批源码没有使用新能力）。

**推迟。** `Ordering`/`totalCmp`（等接口）；`for k, v in &m` 这类可变遍历（需要显式引用和 `*x`）；非 String 键、`Set[int]`、`Map[str, V]`（`Type` 编码里没有键信息，需要先改编码）；非空 Map 字面量（stage0 接受，这里仍是 U0001）；`Map.update` 作用于拥有型/浮点值。

**下一批：** 切片（`&Vec[T]` 的视图、范围切片、`for` 与方法）。

## 42. 阶段 B 第六批：切片与 `join`/`contains`（2026-12-02）

按既定顺序做切片；编译器自己的源码仍不使用新能力，所有行为以 stage0 为裁判。批次标签 `slices65`。先用 622 个原稿里 stage0 接受的程序按“第一个 U0001”统计：直接卡在切片上的只有 4 个，但 Vec 方法缺口里 `Vec[String].join` 约 33 个、`contains` 3 个，而这两个方法在 stage0 里对 Vec 和切片通用，所以和范围切片放在同一批。

**新增能力。**
- `v.join(sep)`：接收者是文本元素（`str`/`String`）的 Vec、切片或命令行参数，分隔符是 `str`/`String`，结果是新的 `String`；元素不是文本是 E0001，参数个数不对 E0012。
- `v.contains(x)`：元素为各整数类型、bool、byte、`str`、`String` 的 Vec、切片或命令行参数；`String` 元素用 `str` 或 `String` 查找；浮点或其它元素类型是 E0501，参数类型不符 E0001，个数 E0012。参数里修改或移走接收者是 E0102（读接收者允许），和 stage0 一致。
- 范围切片 `v[a..b]`（Vec、切片、`os.args()`）：得到只读的 Copy 切片描述符，运行时 `yv_vec_slice` 检查边界（越界、`b < a`、负起点都是 P-INDEX panic）；可以直接用于 `len`/下标/`for`/`join`/`contains`、作为切片形参的实参、嵌套切片（`v[1..4][1..2]`），也可以绑定到局部（`let mid = v[1..3]`，也可写 `let s: []int = ...`）：只要这个局部还会被使用，原向量就保持被借用（修改或移走是 E0102）；对临时值的切片绑定是 E0305，返回切片缺 `of` 是 E0302，改切片元素是 E0014，非整数边界是 E0001，非序列是 E0001。
- 元素类型：Copy 标量、`String`、具名 struct/enum；`Vec[Vec[...]]` 等其它元素的范围切片仍是 U0001。

**实现落点。** `codegen.yv`：`sequenceQuery`（join/contains 的类型检查、参数求值期间的借用锁、内联 C 循环，与 stage0 的发射一致）、`comparableScalar`；`sliceValue` 不再对 Vec/切片/Args 报 U0001，而是求值边界、调用 `yv_vec_slice`，按 Vec 的存储借用（切片则沿用其借用）派生结果的借用状态；文本切片路径不变。运行时、解析器、类型模块都没有改。

**验证。**
- 对照裁判：约 45 个小程序逐项对比 stage0 的“接受/拒绝、首个诊断码、运行输出、`YAVO_ALLOC_CHECK=1` 分配检查”，除故意推迟的 `Vec[Vec[int]]` 范围切片外全部一致（含借用冲突、panic、临时值、结构体/String 元素、`os.args()`）。
- 新夹具 44 个，在 `selfhost/tests/slices65/`（run 22、panic 3、reject 18 个与 stage0 同码、unsupported 1）；`unsupported_vec_slice`、`unsupported_for_slice`、`slice_range`、`slice_vec_range_argument` 四个旧 unsupported 原样晋升为 run 并记入 `promotions`；`slices65` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`；`subset_sweep.py` 把新的 U0001 措辞归入 `sequence_slices`。诊断冻结体系不需要新的提升层。
- 在 622 个原稿上，新旧自举编译器对拍：0 回归，新增接受 38 个（241 → 279，stage0 也接受），6 个改变的拒绝是 U0001 的位置或措辞变化；“vector method”和“vector slices”两类阻塞在语料里清零。
- 本机：core 档全部通过（固定点达成）；`subset_core` 643/0/3；Rust `subset_features` 26 项与四个借用回归测试集全过；`selfhost_diagnostics.py --candidate` 98/98、文本 80/80、补充 8/8；`diagnostics52/test_promotions.py` 9 项、`seed_test.py` 5 项通过，`seed.py check` 为 current。
- 种子已更新（本批源码没有使用新能力）。

**推迟。** `Vec[Vec[int]]` 等嵌套元素的范围切片（U0001，stage0 接受）；`Ordering`/`totalCmp`；可变遍历；非 String 键；非空 Map 字面量。

**语料现状（stage0 接受的 394 个原稿，selfhost 接受 279）。** 首个阻塞按数量：标准库模块 29（`std/…` 里还没实现的）、接口 17、语句 14、可变遍历 8、其它 item 7、`Box` 7、非 String 的 Map 键 5、Set 元素 4、零参数输出 4。

**下一批：** 见 §43（原定“标准库模块”经统计其实是并发，改为先补零碎缺口）。

## 43. 阶段 B 第七批：输出、panic 与小标准库缺口（2026-12-02）

按计划先统计“标准库模块”：语料里卡在 `std/…` 上的 29 个程序几乎全是 `std/sync`（`Mutex`/`Channel`/`scope`，即并发），这一类放到最后。本批改为补齐证据充分、便宜且能和 stage0 逐项对拍的零碎缺口，批次标签 `stdlib66`。编译器自己的源码仍不使用新能力。

**新增能力。**
- `println()`/`eprintln()` 零参数输出空行；`print()` 与 `println(a, b)` 仍是 E0012。
- `assert(cond, message)`：消息只在条件失败时求值，可以是任何可打印值；`P-ASSERT` 报告位置与 stage0 一致。
- `panic(message)`：恰好一个参数，`P-PANIC`；和 `os.exit` 一样是不返回的调用（值返回函数可以以它结尾，`catch` 处理块可以以它结尾，`exitsProcess` 同步处理）。`let x = panic(..)` 是 U0001（stage0 为 E0001，推迟）。
- 字符串 `toLower()`/`toUpper()`（运行时已有 `yv_str_case`）。
- `io.readLine()`：`Result[?String, io.Error]`，结尾为 `none`；缺 `use std/io` 为 E0010。`fs.writeText(path, text)`：返回 unit Result。新的 Result 布局只在程序真的调用 `io.readLine` 时才驻留，所以已接受程序的 C 不变。
- 切片 `toVec()`（Copy 元素；String 元素 E0001；借用元素 U0001）；`Vec[str].sort`；带类型标注的切片局部绑定 `let s: []T = v`（原 U0001），原向量在切片仍被使用期间保持被借用。

**实现落点。** `codegen.yv`：`panicMessage`（输出/断言/panic 共用的失败分支消息发射）、`callValue` 的输出/断言/panic 分支、`exitsProcess`、`standardCallOp`/`standardCallValue` 新增 op 11（readLine）与 12（writeText）、`sortValue` 接受 `.Str`、`.Bind` 的切片标注绑定；`types.yv`：`standardSuccess`/`standardResult`/`collectStandardResults`。运行时、解析器没有改。

**验证。**
- 对照裁判：每个特性用小程序逐项对比 stage0 的接受/拒绝、首个诊断码、stdout/stderr、退出码（`io.readLine` 带 stdin 的版本也对拍）。已知的差异只有两类：stage0 运行时 W0001 警告造成的 stderr 差别，以及“所有分支都以 panic/return 结尾的 match”触发的 C `-Wreturn-type` 警告（基线编译器对全 `return` 的 match 同样有，不是本批引入）。
- 新夹具 41 个，在 `selfhost/tests/stdlib66/`（run 15、panic 8、reject 17 个与 stage0 同码、unsupported 1）；另有 8 个旧 unsupported 用例晋升（`unsupported_println_zero`、`unsupported_eprintln_zero`、`slice_local_from_vec`、`slice_to_vec`、`assert_message`、`io_read_line`、`sort45_str`、`errors51_unsupported_readline`）并记入 `promotions`；`stdlib66` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`，`subset_sweep.py` 把新的 `toVec` U0001 归入 `sequence_slices`。readLine 夹具以 stdin=DEVNULL 运行，只覆盖到输入结束。
- 在 622 个原稿上，新旧自举编译器对拍：0 回归，新增接受 12 个（279 → 291，stage0 也接受），1 个改变的拒绝（coldstart T01，现在走到“元组元素切片”的 U0001）。
- 本机：core 档全部通过（固定点达成）；`subset_core` 674/0/3；Rust `subset_features` 26 项与四个借用回归测试集全过；`selfhost_diagnostics.py --candidate` 98/98、文本 80/80、补充 8/8；`diagnostics52/test_promotions.py` 9 项、`seed_test.py` 5 项通过，`seed.py check` 为 current。
- 种子已更新（本批源码没有使用新能力）。

**推迟。** `std/sync`（`Mutex`/`Channel`/`scope`，语料 29 个阻塞的主体）；`Ordering`/`totalCmp`；`Deque`；`Heap` 的 `(String,int)` 以外元素；块语句 `{...}`；可变遍历 `for x in &v`；非 String 的 Map 键与 `Set[int]`；元组元素的切片；泛型类型的方法；`time`/`rand`（stage0 里没有函数）；`str` 元素的 `toVec`；`let x = panic(..)`。

**语料现状（stage0 接受的 394 个原稿，selfhost 接受 291）。** 首个阻塞按数量：`std/sync` 并发 29、接口 17、语句 14、可变遍历 8、`Box` 7、非 String 的 Map 键 5、`totalCmp` 4、Set 非 String 元素 4、`Deque` 3、`Heap` 泛化 2。冷启动 24 题里 T05/T07/T12 都用整数键的 Map/Set。

**下一批建议：** 非 String 的 Map 键与 `Set[int]`（有冷启动程序直接证据），其次可变遍历 `for x in &v`；再往后是接口/`Box`，并发最后。阶段 C 的 24 题智能体体验回归已经拖了 7 批，建议在下一批之后做。

## 44. 阶段 C 第一次回归：回放第五轮 24 份首稿（2026-12-02）

阶段 C 已经隔了七批。没有新开冷启动会话，而是把第五轮冻结的 24 份 Yavo 首稿（12 题 × 两个独立会话，公开 2 + 隐藏 12 用例/题）逐份交给自举编译器重新构建并评判，脚本是 `tools/ci/agent_replay.py`，记录和结果表在 [docs/agent-regression.md](docs/agent-regression.md)。

- **当前（a52e0a3）：** 首编 22/24，首编通过的全部公开、隐藏用例正确（公开 44/48，隐藏 264/288，含 `YAVO_ALLOC_CHECK=1`）；唯一失败是 T06 的两份，`scope { spawn ... }` 报 U0001。
- **逐批趋势：** 阶段 A 末 12/24 → 闭包批 14/24（T12）→ 切片批 22/24（T03、T07、T08、T10，全是 `join`）；定宽整数、方法、浮点、Map/Set、stdlib66 在这组题上不改变结果。
- **诊断质量：** 8 份曾因不点名的 `vector method is outside the selfhost subset` 被拒；T06 的 `statement is outside the selfhost SH-1 subset` 也没写出 `scope`。整个语料里 `statement`、`item`、`method`、`this standard module` 四类消息不点名，约占自举编译器 103 个拒绝的一半。已列入第八批。
- **没测到的：** 修复轮数与“诊断能否一次改对”需要活的受试者（要启动子 agent，未做）；这组题在 Rust 编译器下已 24/24，只能当覆盖面回归，不是语言比较。

## 45. 阶段 B 第八批：整数键 Map/Set 与 U0001 点名（2026-12-03）

按第七批的建议和阶段 C 回归的发现，本批做两件事，批次标签 `intkeys67`：整数键的 `Map[K, V]`/`Set[K]`（冷启动第三轮的 T05/T07/T12 直接用到），以及让不点名的 U0001 说出具体构造。编译器自己的源码仍不使用新能力。

**新增能力。**
- `Map[K, V]` 与 `Set[K]` 的 K 可以是 `int`/`i64`、`i8`、`i16`、`i32`、`byte`/`u8`、`u16`、`u32`、`u64`。`set/add/get/getCopy/getMut/has/remove/update/len/clone`、局部/参数/字段/返回/嵌套（`Map[int, Set[int]]`、`Map[String, Map[int,int]]`、`Vec[Map[int,int]]`）、`take(&set)`、`Set[int]{}`、`for k, v in m` 与 `for x in s`（插入序，键是 Copy 局部，赋值为 E0103）都和 String 键行为一致。查询/插入按键类型定型（字面量取键类型，宽度不符是 E0001，文本查询整数 Map 是 E0001）。
- 不可哈希的键直接报 E0501，和 stage0 一致：浮点（原有）、元组、`Vec`、`Option`、`Map`/`Set`/`Heap`、切片、引用。bool、`str`、`Id`、具名类型仍是 U0001，消息写明键类型：`Map keys of type bool are outside the selfhost subset (String and integer keys only)`。
- U0001 点名：语句、表达式、表达式后缀、类型、item、`std/…` 模块、Map 值类型和七处方法（`vector/string/this Map/this Heap/this modifying method/method`）的消息末尾加 ``(`构造`)``，如 ``statement is outside the selfhost SH-1 subset (`scope`)``、``this standard module is outside the selfhost subset (`std/sync`)``。`bootstrap.py` 的 reject 类用例支持可选 `message` 子串；`subset_sweep.py` 的 `first_reason_feature` 先去掉点名后缀再归类，`Map keys of type …` 仍归入 `map_keys`。

**实现落点。** `model.yv`：`TypeRef.key`（0 为 String）、`keyCode/keyKindOf`；`types.yv`：`Type.key`、`mapKey/integerKeys`、`keyedUnary`（`unary` 的带键版本）、`same` 比较键、`describe` 打印 `Map[int, V]`/`Set[int]`、`resolveInner` 传递键；`parser.yv`：`mapType/setType` 接受整数键并编码，`unhashable` 给 E0501，点名；`codegen.yv`：`valueHelper/mapHelper`（整数键加 `i_` 前缀，String 键的名字不变）、`keyArgument/storedKey/mapKeyType`、`integerMapLifecycle`（`int64_t` 键、`yv_hash_u64`、无键释放）、`borrowedSlot/mapUpdate/mapUpdateClosure/mapQuery` 的键定型、`constructValue` 的 `Set[<integer>]{}`、`mapLoopHeader` 的整数键绑定。

**验证。**
- 对照裁判：用小程序探针逐项对比 stage0 的接受/拒绝、首个诊断码、stdout/stderr、退出码（含 `YAVO_ALLOC_CHECK=1`）；全部一致，唯一的差异是下面的 unsupported 夹具（stage0 接受、自举 U0001）。
- 新用例 34 个，在 `selfhost/tests/intkeys67/`：run 10、panic 1、reject 14（与 stage0 同码）、shared_unsupported 5（点名消息）、unsupported 4（bool 键、`str` 键、点名 `scope`、点名 `std/sync`）；3 个旧 unsupported 晋升为 run 并记入 `promotions`（`map_int_key`、`set47_int_set`、`unsupported_for_set`）；`intkeys67` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`。
- 在 622 个原稿上新旧自举编译器对拍：0 回归（已接受程序的 C 输出不变），新增接受 3 个（291 → 294，都是冷启动第三轮的 T05/T07/T12），101 个拒绝只是消息文字多了点名后缀。
- 本机：core 档通过（固定点达成）；`subset_core` 688/0/3；Rust `subset_features` 26 项与四个借用回归集全过；`selfhost_diagnostics.py --candidate` 98/98、文本 80/80、补充 8/8；`test_promotions.py` 9 项、`seed_test.py` 5 项通过，`seed.py check` 为 current。种子已更新。
- 阶段 C 回放（`tools/ci/agent_replay.py`）在新编译器上：首编 22/24，公开 44/48、隐藏 264/288，与上一批相同；T06 的拒绝现在写成 ``statement is outside the selfhost SH-1 subset (`scope`)``。

**推迟。** bool/`str`/`Id` 键、`Set[str]`、`Map[str, V]`（`str` 键是借用，要进借用模型）、非空 map 字面量（`run_maps`、`unsupported_for_map` 仍被它挡住）、元组键（stage0 也是 E0501）。

**语料现状（stage0 接受的 394 个原稿，selfhost 接受 294，拒绝 100，首个阻塞全部点名）。** 并发 43（`std/sync` 29 + `scope` 14）、接口 24（`interfaces are outside` 17 + `item (interface)` 7）、可变遍历 8、`Box` 8、`totalCmp` 4、`Deque` 3、`Heap` 泛化 2，其余各 1（`Id` 键、`str` 键、`Set[str]`、map 字面量、块语句、inout 实参形状、切片元素类型、泛型方法）。

**下一批建议：** 可变遍历 `for x in &v`（8 个程序，复用现有的 place/借用机制，范围小），然后接口（24 个，是并发之外最大的块，需要先定设计），再 `Box`，并发最后。阶段 C 的修复轮数测量需要活的受试者（启动子 agent），要你点头才做。

## 46. 阶段 B 第九批：可变遍历 `for x in &v`（2026-12-03）

按第八批的建议做可变遍历，批次标签 `mutiter68`。编译器自己的源码仍不使用新能力。语料里被“mutable collection iteration”挡住的 8 个程序全部放行（294 → 302）。

**新增能力。**
- `for x in &v`、`for i, x in &v`（`var` 的 `Vec` 或 `inout` 参数）与 `for k, n in &m`（`Map`，只绑定值，键仍是只读视图，赋值是 E0103）。循环变量是指向存储的 `&inout T`（Copy 与拥有型元素一样，`T *v_x = &((T *)(v).ptr)[i]`；Map 取非 const 的条目指针）。体内可以 `*x = ...`、`*x += 1`、`x.f = ...`、`x.push(...)`、方法调用，或 `bump(&x)`（重借用给 `inout` 参数）；Copy 元素在算术、比较、实参、区间边界和 `return` 里不写 `*` 也自动读取。
- 循环整体独占被遍历的集合：体内任何直接使用它（读、写、嵌套的 `for y in v` / `for y in &v`、`v.len()`、`v[0]`）都是 E0102，哪怕已经过了 `x` 的最后一次使用（stage0 就是整循环范围）。别的集合照常使用，嵌套 `for y in &w` 也行。
- 按 stage0 拒绝：`let` 所有者、按值参数、`&Vec` 参数是 E0014；切片所有者是 E0101（切片参数先报 E0014）；`Set` 是 E0103；`x = ...`、`swap(&x, ..)`、`replace(&x, ..)`、`take(&x)` 是 E0014；把 `String` 元素或键移出循环是 E0404；`let y = x` 移走引用（后续再用 `x` 是 E0402）；`w[x]`、`-x`、`!x`、`x || y` 对引用是 E0001（要写 `*x`）。
- 所有者必须是普通变量：`&s.xs`、`&v.len()`、`&[1, 2]` 以及通过 `&inout` 引用再遍历（`for row in &v { for y in &row }`）stage0 自己就是 U0001，这里也是。
- 只读 `for` 变量支持 `*e`：stage0 把它们当只读引用，`*e` 读值（Vec 元素、区间变量 `*i`、Map 的 `*k`/`*n`），`*e = ...` 是 E0101；`compiler/tests/p0/run_deref.yv` 因此从阻塞变成通过，它是那 8 个程序里最后被发现的一个。

**实现落点。** 都在 `codegen.yv`：`Generator.exclusiveLoops`（`readable`/`writable` 检查，与只读遍历的 `iterationLocks` 并列；通过 `x` 的间接读写不经过这两处，所以不会自己挡自己）；`forLoopStatement` 的 `&` 分支（原 U0001 的位置）按 `writing` 选择绑定类型 `RefMut(elem)`、所有者检查（`placeOf` + `checkPlaceAccess` 给出 E0014/E0102，再判切片 E0101）和锁的种类；`mapLoopHeader(…, writing)`；`Local.iterRef`（`swap/replace/take(&x)` 的 E0014，`loopReferenceOperand`）、`Local.loopVar`（`*x` 读取/E0101，`loopVariable`）；`accessLoans` 跳过 `mapKey` 局部（键视图与同一条目值的写入不冲突）；`readReference`（区间边界自动读取一次并物化）；`referenceVariable`/`rejectReferenceIndex` 与一元、逻辑运算对引用操作数的 E0001。已接受程序的 C 输出不变（新旧编译器在 622 个原稿上对拍 0 回归）。

**验证。**
- 对照裁判：一百多个小程序逐项对比 stage0 的接受/拒绝、首个诊断码、stdout/stderr、退出码（含 `YAVO_ALLOC_CHECK=1`），最终零差异。探针过程中修掉的差异：Map 值写入被键视图挡住、`&Vec` 参数应为 E0014、`swap(&x, ..)` 应为 E0014、`w[x]` 应为 E0001、区间边界 `0..x` 要自动读取、`-x`/`!x`/`x || y` 要 E0001、`*e` 读取只读循环变量。
- 新用例 64 个，在 `selfhost/tests/mutiter68/`：run 27、panic 1、reject 31（与 stage0 同码）、shared_unsupported 5（点名消息：`for ... in &` 只支持变量、`&inout` 引用）；2 个旧 unsupported 晋升为 run 并记入 `promotions`（`unsupported_for_mutable`、`mutable_iteration_deref`）；`mutiter68` 已加入 `calibrate_subset.py` 的 `POST_FREEZE_BATCHES`。
- 622 个原稿新旧对拍：0 回归，新增接受 8 个（294 → 302）。
- 本机：core 档 513/513、13/13 检查，stage2/stage3 同一哈希（固定点）；`subset_core` 718/0/3；Rust `subset_features` 26 项与四个借用回归集全过；`selfhost_diagnostics.py --candidate` 98/98、文本 80/80、补充 8/8；`test_promotions.py` 9 项、`seed_test.py` 5 项通过，`seed.py check` 为 current。种子已更新。
- 阶段 C 回放在新编译器上：首编 22/24，公开 44/48、隐藏 264/288，与上一批相同（这组题没有用 `for x in &v` 的）。

**推迟。** 字段/调用/字面量作所有者和经 `&inout` 引用的再遍历（stage0 也是 U0001）；通过 `x` 返回元素引用的函数（`-> &inout T`）与把 `x` 存进别处，沿用已有的返回/存储借用规则，没有新增。

**语料现状（stage0 接受的 394 个原稿，selfhost 接受 302，拒绝 92，首个阻塞全部点名）。** 并发 43（`std/sync` 29 + `scope` 14）、接口 24（`interfaces are outside` 17 + `item (interface)` 7）、`Box` 8、`totalCmp` 4、`Deque` 3、`Heap` 泛化 2，其余各 1（`Id` 键、`str` 键、`Set[str]`、map 字面量、块语句、inout 实参形状、切片元素类型、泛型方法）。

**下一批建议：** 接口（24 个，是并发之外最大的块，要先定设计：方法集、静态分派还是字典、与泛型约束 `T: Ord` 的关系），`totalCmp`（4 个）依赖它；然后 `Box`（8）、`Deque`（3）、`Heap` 泛化（2），并发（43）最后。阶段 C 的修复轮数测量需要活的受试者（启动子 agent），要你点头才做。

## 47. 阶段 B 第十批：用户 `Drop`，阶段 C 活的受试者测量（2026-12-03）

按第九批的建议做析构，批次标签 `drop69`。编译器自己的源码仍不使用新能力。语料里被“interfaces are outside”挡住的程序放行 8 个（302 → 310）；同一批里补做了阶段 C 的“活的受试者”修复轮数测量（见 `docs/agent-regression.md`）。

**新增能力。**
- `struct T: Drop { ... fn drop(inout self) { ... } }` 与带载荷的 `enum E: Drop { ... }`（协议列表也接受 `Drop + Drop`）。值死亡时先在完整值上跑用户的 `drop`，再按声明的逆序丢字段（枚举：丢当前变体的载荷，逆序）。凡是原来已经丢弃拥有型值的地方都会跑它：局部变量逆序、提前 `return`/`try`/`break`/`continue`、`sink` 形参在被调函数结尾、`let _ = v` 和未使用的调用结果立即丢、`_e` 形式的 catch 错误在作用域末尾丢（裸 `catch _` 立即丢）、被覆盖的赋值目标和 Map 值、弹出/删除/覆盖的 Vec 与 Option 载荷、Vec 元素按下标正序。`panic` 和 `os.exit` 不跑析构，与 stage0 一致。
- `Drop` 类型永远不是 Copy、永远是拥有型（哪怕只有 `int` 字段），也没有 clone：`.clone()` 是 E0010，`Vec[T].clone()` 是 U0001（stage0 同样）。
- 其他协议名（`Eq`、`Ord`、接口）、泛型 `struct G[T]: Drop`、没有载荷的 `enum E: Drop` 仍是 U0001（最后一个是因为 C 布局是 `typedef int64_t`，要先改布局；stage0 接受，已记入推迟）。

**实现。** 与 stage0 的 `yv_live` 同一思路：`Drop` 类型的 C 布局多一个隐藏的 `uint8_t sh_live`，所有构造点（结构字面量、枚举构造含字段默认值）置 1；`sh_drop_N` 在它为 0 时直接返回，先清零再调用用户的 `sh_fn_K(p)`，然后丢字段，最后 `*p = (T){0}`；被移走的值整块置零，所以已移动或已丢弃的值不会再跑一次。改动：`parser.yv` 的 `aggregate` 接受协议列表（`hasDrop`、`dropToken` 记在 `TypeDecl`，`model.yv`）；`types.yv` 的拥有/Copy 判定把 `Drop` 类型视为拥有且不可克隆，新增 `hasUserDrop`、`dropBlocksClone`、`Info.hasDrop/dropFn`；`codegen.yv` 的 `checkDrops`（发射前报声明类错误）、`Generator.inDrop`（析构体内的 E0803 检查）、`valueLayout`/`valueLifecycle`/`enumValue`/`constructValue`（`sh_live`）、`userCall`（E0801）。

**诊断（与 stage0 同码）。** E0802：`drop` 方法缺失、签名不是恰好 `fn drop(inout self)`（多参数、`sink`/普通 `self`、无 `self`、有返回值），或者类型没声明 `Drop` 却有保留名 `drop`；E0801：自己调用 `r.drop()`（路径形式 `T.drop(&r)` 两个编译器都是 E0001，要写 `let _ = r`）；E0803：析构体内移走 `self`（`let o = self`、作 `sink` 实参）、给 `self` 赋值、对整个 `self` 做 `take`/`replace`/`swap`（改字段没问题）；E0011：第二个 `drop` 方法；E0010：`.clone()`。因为 `Drop` 类型不是 Copy，`*r` 拷贝出值和把字段移出是 E0401，移动或 `sink` 之后再用是 E0402（与 stage0 同码）。

**验证。**
- 对照裁判：约 105 个小程序逐项对比 stage0 的接受/拒绝、首个诊断码、stdout/stderr、退出码（含 `YAVO_ALLOC_CHECK=1`），除上面“没有载荷的 `enum: Drop`”这一处记录在案的推迟外零差异。探针过程中发现并修掉的问题：`enumValue` 对 `StdError` 的注册表下标越界（改用 `types.hasUserDrop`）。
- 新用例 76 个，在 `selfhost/tests/drop69/`：run 52、panic 1、reject 22（E0802 ×7、E0803 ×6、E0402 ×3、E0401 ×2，E0010/E0001/E0801/E0011 各 1，与 stage0 同码）、shared_unsupported 1（`a generic struct cannot declare Drop yet`）；输出全部取自 stage0；`cases.json` 现 1783 个用例。
- 622 个原稿新旧对拍：0 回归（旧编译器接受的程序生成的 C 逐字节不变），新增接受 8 个（302 → 310）。
- 本机：core 档 589/589、13/13 检查，stage2/stage3 同一哈希（固定点，C 2,084,643 B、二进制 1,029,800 B）；`subset_core` 771/0/3；Rust `subset_features` 26 项与四个借用回归集（9+6+6+6）全过；`selfhost_diagnostics.py --candidate` 98/98、文本 80/80、补充 8/8（core 档的正式模式要求完整用例清单，只在 Full 层运行）；`test_promotions` 9/9；种子已更新（`seed.py check` 为 current，`seed_test` 5/5）。
- 阶段 C 回放在新编译器上：首编 22/24，公开 44/48、隐藏 264/288，与上一批相同（T06 是并发，仍被拒）。

**阶段 C：活的受试者。** 4 个新开的冷启动子 agent 独立完成 T01–T12（编译器为冻结的 01614dc 种子编译器）：首次编译通过 42/48（排除 T06 为 42/44），最终契约全对 44/48（4 个失败全是 T06），非 T06 的修复轮数 2 次、均一轮解决。T06 要并发（`scope`/`spawn`），自举编译器没有，诊断点名了构造但没有可行的等价写法。详见 `docs/agent-regression.md`，小体积证据在 `experiments/repair-2026-12-03/`（大文件和中间产物没有提交）。偏差：启动提示里的绝对 `cwd` 被工具拒绝，三个会话在没有任何 lab 操作的情况下停住，更正为相对路径后继续（这三份的墙钟时间含等待，不作指标）；三个会话各有一两次把两个独立调用放进同一个工具块。

**CI。** 提交 e69d00d，运行 47054658446：Validation tier、Linux/macOS/Windows 种子自举（macOS 这次分到了 runner，新种子逐字节复现）和 Native 三平台共 7 个作业成功，4 个照旧跳过。第九批自己的运行（47028095990）里被取消的 macOS 种子作业没有重跑；它的源码是 e69d00d 种子的一部分，已在 macOS 上随这一批验证。

**推迟。** 没有载荷的 `enum E: Drop`（要改 C 布局）、泛型 `Drop` 类型、`Eq`/`Ord`/接口协议名。

**语料现状（stage0 接受的 394 个原稿，selfhost 接受 310，拒绝 84，首个阻塞全部点名）。** 并发 44（`std/sync` 29 + `scope` 15）、接口 12（`item (interface)` 7 + `interfaces are outside` 5）、`Box` 8、`totalCmp` 4、`Deque` 3、`Heap` 泛化 3、块语句 2，另有 8 个各一（Map 键 `Id`、`Arena`、`inout` 实参、map 字面量、`Set[str]`、切片元素类型、`Map[str,..]`、方法）。

**下一批建议：** 接口（12 个，是并发之外最大的块；`Drop` 做完以后剩下的都要真正的接口：先定设计——方法集、静态分派还是字典、与泛型约束 `T: Ord` 的关系），`totalCmp`（4 个）依赖它；然后 `Box`（8）、`Deque`（3）、`Heap` 泛化（3）；并发（44 个，也是 T06 的阻塞）最后做，因为设计面最大。

## 48. 阶段 B 第十一批：比较协议、Ordering 与 totalCmp（2026-12-03）

批次标签 `protocol70`。非泛型 struct/enum 可声明 `Eq`、`Ord` 及与 `Drop` 的组合；用户比较类型进入泛型函数的 `T: Eq` / `T: Ord` 约束，`Vec[用户 Ord].sort()` 稳定排序可用于拥有型元素、结构体字段和可写参数。方法签名、返回及局部类型注解支持 `Self`。内建 `Ordering` 支持 `.Less` / `.Equal` / `.Greater`、match、打印及相等比较；`f32` / `f64.totalCmp` 返回 Ordering，可用于 `sortBy((a, b) => a.totalCmp(b) == .Less)`，保留正负零、无穷与 NaN 位模式的全序。

**协议语义。** `Eq` 要求 `fn eq(self, other: &Self) -> bool`，`Ord` 要求 `fn cmp(self, other: &Self) -> Ordering`，缺失或签名错误是 E0502。`Ord + Eq` 两个签名都验证，六个比较运算符优先调用 `cmp`，显式 `.eq()` 调用 `eq`；仅 Eq 的有序比较是 E0501。泛型结构声明协议仍为 U0001。冻结 stage0 的 `Ordering` 自身只满足 Eq，`<`、`T: Ord` 和 `Vec[Ordering].sort()` 均为 E0501，与 `docs/semantics.md` K2 的 Eq/Ord 描述存在差异；本批保留裁判行为，未改语言合同。

**求值顺序。** 用户比较与 `totalCmp` 的左侧若是 Name/Field/Deref 左值，先保留其位置，在右侧副作用执行后读取用于比较；Index/Call 保持从左到右求值时的快照。这与冻结 stage0 一致。实现过程中发现并修复两处输出差异，固定在 `selfhost/tests/protocol70/run_evaluation_order.yv`。具名拥有值比较后仍可使用，临时值继续按既有规则清理。

**功能与语料验证。**

- 新增 21 个夹具：10 run、10 reject、1 shared_unsupported；`cases.json` 共 1804 项。
- 622 个原稿新旧差分 0 回归，stage0 接受的 394 个原稿中 selfhost 接受 **310 → 317**；新增 7 个路径，去重后是 `run_floats`、`run_protocols`、`T-G25`、`T-K1p` 四种源码。剩余 77 个原稿的首错：并发 44、接口 8、Box 8、Deque 3、Heap 泛化 3、块语句 2、方法 2，另有 7 项各 1（Map 键 Id、Arena、inout 实参、map 字面量、Set[str]、切片元素类型、Map[str,..]）。按独立源码/模块图口径，接受 172/224。
- 本机 Core 108/108、13/13 检查通过，stage2/stage3 的 C 与二进制均达到固定点；其中完整选入本批 21 例。`subset_core` 完整原稿扫描零越界/超时/异常退出，校准 781/0/3。`seed.py update` 已完成 Rust-free 固定点并写入新种子，`seed.py check` 为 current。核心选择控制 9/9。首次本机 Core 被命令工具执行时限截断，保留该次 running 回执，改为后台运行后完整通过。[CI 47064563513](https://github.com/msly/yavo/actions/runs/47064563513) 绑定实现提交 `8fc63f6b89cd6aebc5957ddecadf5727c672009d`，Validation tier、三平台 Seed bootstrap、三平台 Native 共 7 作业成功，4 项按策略跳过。
- 本批两个穷尽 match 夹具的生成 C 触发后端 `-Wreturn-type` 警告，运行 stderr 为空、分配检查通过；保留为非阻塞已知项。

**诊断边界。** 一个 `&inout f64` 接收者在 `totalCmp` 参数中再次修改其指向值的冲突程序，两编译器均拒绝，但 selfhost 报 E0102、stage0 报 E0403；错误码精度尚未对齐，未计入本批 21 个合同的逐码一致结果。

**验证选择。** Core 的变更用例基线从 `67f4a5f` 更新到前批三平台全绿的 `d4e766e`，继续选择语义骨架及本批新增/改变的夹具，避免每批累积重跑全部旧批用例。Full 升级判定、完整原稿扫描、固定点和三平台 CI 要求不变；策略文件的历史 `batch: 58` 未重定义为阶段 B 的批号。阶段 C 没有新增回放或冷启动受试者，历史实验数字不变。

**下一批。** `Box` 的拥有/移动/释放和用户 `interface` 动态分派形成下一功能块；泛型结构声明协议、无载荷 `enum: Drop` 仍开放，`Deque`、`Heap` 泛化及并发继续保留。新的阻塞分类完成前不承诺下一批覆盖数量。

## 49. 阶段 B 第十二批：具体 Box、递归拥有与词法块（2026-12-03）

批次标签 `box71`。`Box(value)` 和 `Box[T]` 进入自举编译器：分配、移动、只读/可写投影、字段/方法/下标/切片、只读迭代、容器深拷贝及释放均接入现有类型与借用系统。支持递归 struct、带载荷 enum、泛型 `Chain[T]`，以及 Vec、Map 值、Optional、Tuple、Result 内的具体 Box。独立 `{ ... }` 语句复用 `emitBlock` 的词法作用域、逆序清理及 return/break/continue 退出路径；外层变量修改保留，禁止遮蔽已有局部名。

**机制。** Box 使用 `typedef void *sh_box_N`，断开按值布局依赖，全部生命周期 helper 先声明后定义。移走或释放后指针归零。内容不运行用户 Drop 时调用运行时工作队列 `yv_box_release`，避免递归链释放消耗栈；内容可能运行用户 Drop 时同步析构再释放，保持顺序。单次 200,000 节点深链探针正常退出且分配检查无输出。Rust stage0 与 runtime 未修改。

**借用与合同。** 成员投影跨过 Box 分配边界，保留实际 owner 来源，去掉指针描述符 Slot；经局部 `&Box[N]` 别名返回堆内字段引用现在与 stage0 一致，派生引用仍阻止冲突写入。裸变量的 `&inout N = &box` 投影到内容，`&Box[N] = &box` 保留只读描述符；最终字段位置的 Box 与普通 inout Box 参数仍保留描述符。显式 `*box`、`for x in &boxedVector` 是 E0001；裸 Box 没有默认值，`take(&box)` 是 E0405，`?Box` 可 take。Box 不存储 str/reference 等借用内容（E0301），不能移出拥有型字段（E0401）。

**clone。** 直接 `Box[String].clone()` 返回 String，`Box[Vec[T]].clone()` 返回 Vec[T]，因为方法在内容上查找。`Vec[Box[T]]`、`Map[String, Box[T]]` 的递归 clone 会分配独立 Box。含用户 Drop 的内容不可自动 clone，诊断为 U0001；同时修复 Map 的 clone 能力漏检，防止发出调用未生成 helper 的 C。

**交付验证。** 新增 27 个夹具（run 12 / reject 13 / shared_unsupported 2），输出与诊断来自冻结 stage0；`cases.json` 共 1831 项。最终 Core **114/114**、辅助 **13/13**，stage2/stage3 的 C 与二进制固定点均通过，回执 `compiler/target/ci/box71-final/receipt.json`。完整原稿与校准 `subset_core` 为 **793/0/3**，无子集越界、超时或异常退出。种子已按 Rust-free 流程更新，`seed.py check` current。完整 `compiler/tests/p0/run_box.yv` 已构建运行，stdout 与原稿期望一致、分配检查 stderr 为空。编译器生成 C 2,180,434 字节、二进制 1,067,560 字节；共享主机采样不作性能比较结论。

**语料增量。** 与 protocol70 最终编译器比较的 622 个原稿，原先接受的 317 个在退出码、诊断与生成 C 上逐字节无回归；新增接受 **9 个路径 / 5 种源码**：`run_box`、`run_control`、首轮冷启动 `T05`，以及 `T-A3`、`T-E2p` 的当前稿与两份历史副本。stage0 接受集合仍为 394，自举接受 **317 → 326**；独立源码/模块图 **172 → 177 / 224**。现存 68 个首错：并发 44、接口 8、Deque 4、Heap 泛化 3、方法 2，另 7 项各 1（Map Id 键、Arena、Map str 键、inout 实参、map 字面量、Set[str]、切片元素类型）。Box 与独立块已不再是原稿首错。

**验证选择与过程。** Core 变更基线推进到前批已验证的 `e1aaeb7`，选择语义骨架与本批全部夹具；Full 升级规则和历史 batch 计数未改变。夹具冻结前停掉一次尚在构建的自举；第一轮完整 Core 为 113/113，随后审查发现 Map clone 漏检，修复并增加一个拒绝合同后重新完成最终 114/114。前轮与最终回执分开保留，提交使用最终源码与种子。阶段 C 的 48 份受试者提交和 24 份回放本批未重跑，历史指标保持原值。

**提交与 CI。** 实现提交 `44141ed4846b99a14a00cdebe31e27d23ce76f3a` 已推送。[CI 47071323125](https://github.com/msly/yavo/actions/runs/47071323125) 绑定该提交，最终 success：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap、三个 Native 共 **7 项成功**，ASan/UBSan、历史实验、agent evaluation preparation、独立性能共 **4 项按策略跳过**。macOS 种子先排队、随后取得 runner 并成功，三平台种子均已复现。

**下一批。** 实现用户 `interface` 方法集检查与 `Box[Interface]` 动态分派，复用本批的具体拥有/释放机制并增加 vtable、具体值转接口、不同 self 权限与借用返回处理。具体 Box 已具备，动态接口仍是实际缺口；Deque、Heap 泛化、泛型类型的方法以及并发继续保留。

## 50. 阶段 B 第十三批：用户接口与 `Box[Interface]` 动态分派（2026-12-03）

批次标签 `interface72`。用户 `interface` 方法集、struct/enum 的显式实现声明、具体 `Box[T]` 到 `Box[I]` 的拥有权转换及动态调用进入自举编译器。支持只读、inout、sink self，非 self 的普通/sink/inout 参数，借用返回，Box/Result 返回，以及普通泛型函数的 `T: I` 约束。public interface、限定名实现和导入后的动态值沿用模块可见性。实现声明可与 `Drop`、`Eq`、`Ord` 组合。Rust stage0 与 runtime 保持冻结。

**机制。** `Box[I]` 是数据指针与 vtable 指针；转换接管具体 Box 的原分配，不重新分配。每个名义实现生成方法适配、内容析构及 clone 回调。动态调用复用普通调用的参数求值、两阶段 inout 保留、借用来源及提前退出清理。sink self 在后续参数求值前移动：成功时由具体方法清理内容、适配函数只释放外层 Box；后续参数 `try` 失败或 `catch` 块 return 时，由临时值清理原对象，调用不发生。两个紧凑机制探针与 stage0 的输出/诊断一致，包含已求值 owned 参数的逆序清理与 `receiver.modify(receiver.read())`。

**值组合与 clone。** 接口值支持局部、参数、返回值、字段、Vec、Optional、Map；容器 drop 分派到具体实现。容器 clone 为每个元素分配独立内容，能力检查遍历程序内该接口的全部名义实现：未使用的 Drop 实现也会以 U0001 阻断 clone，其他非 clone 类型为 E0001。直接 `Box[I].clone()` 只查接口的方法集。借用返回按接口签名的 `of` 传播；stage0 不比较具体实现与接口的 `of` 集合。泛型推断中的 `len`/`clone` 保留 stage0 的名称规则，未扩展推断边界。

**声明、诊断与边界。** 方法缺失或参数数量、接收者/参数权限、非 self 参数类型、结果类型不符为 E0019；重复方法 E0011，未知接口/方法 E0010，裸接口、无 self、非名义实现转换、接口间互转与泛型约束失败 E0001。只读动态 owner 的 inout 为 E0014，借来的 receiver 调 sink 为 E0401，消费后再用 E0402，视图仍存活时修改 E0102。动态 Vec 下标上的 inout 仍按 stage0 报 E0014；临时 `if let x = values.pop()` 不可直接修改（U0001），具名可写 Optional 的模式借用可用。泛型接口、泛型类型协议声明/方法、Send/Sync 能力组合与并发继续保留既有边界。

**交付验证。** 29 个新合同（run 11 / reject 17 / shared_unsupported 1）及两个模块辅助文件，期望来自冻结 stage0；候选 29/29，正例分配检查通过。`cases.json` 共 1860 项；`interface72` 已加入 `POST_FREEZE_BATCHES`。源码和清单冻结后仅运行一次最终 Core：**116/116**、辅助 **13/13**，C 与二进制固定点通过，回执 `compiler/target/ci/interface72/receipt.json`。`subset_core` 校准 **804/0/3**，无子集越界、异常退出或超时；Rust-free 种子已更新且 current。完整 `compiler/tests/p0/run_interfaces.yv` 输出与 stage0 一致、分配检查无输出。生成 C **2,268,062 B**、二进制 **1,113,560 B**；共享主机采样不作性能趋势结论。

**语料增量。** 622 个原稿与 box71 最终编译器逐字节比较，原先接受的 326 个退出码、诊断与生成 C 均无回归。新增 **4 个路径 / 3 种源码**：`compiler/tests/p0/run_interfaces.yv`、`experiments/coldstart-2026-11-19/programs/T08.yv`、`history/v0.5/yavo-tests/report/fixtures/alloc-unknown.yv`、`yavo-tests/report/fixtures/alloc-unknown.yv`。stage0 接受集合仍为 394，自举接受 **326 → 330**，独立源码/模块图 **177 → 180 / 224**。该 T08 与第五轮固定题组的 T08 是不同程序。

**剩余 64 个首错。** 并发 44（std/sync 29、scope 15），Send/Sync 能力组合 3，Deque 4，Heap 泛化 3，泛型类型的方法 3，另 7 项各 1（Map Id 键、Arena、Map str 键、索引 inout 实参、map 字面量、Set[str]、切片元素类型）。原接口首错中的三个 T-P2p 路径推进到 `Box[Named + Send]`，modules/basic 推进到泛型类型的方法；接口方法集与动态分派不再是原稿首错。

**范围与证据。** Core 变更基线推进到前批已验证的 `0686a3d`，选语义骨架与本批变更；Full 升级规则和历史批次计数不变。没有重跑阶段 C 或 24 份固定交付，历史测量保留。紧凑交付记录为 [interface72-delivery-2026-12-03.json](compiler/validation/interface72-delivery-2026-12-03.json)，本机完整证据在 `compiler/target/ci/interface72/` 与 `compiler/target/interface72*/`。

**提交与 CI。** 实现提交 `2f47c8175f7c656f1656f9406a41e577b542c6a6` 已推送。[CI 47076482334](https://github.com/msly/yavo/actions/runs/47076482334) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。macOS Native 先排队、随后取得 runner 并完成；三平台新种子均已复现。

**下一批。** 优先接通 Deque，再做 Heap[T] 与保存的拥有型比较闭包。冻结 runtime 已有 `yv_deque`/`yv_heap`；Deque 从 BasicType、parser 类型/构造、unary 能力递归、`methodValue` 及生命周期 helper 接入，四个端点操作、len、clone 是实际语言合同，元素按逻辑逆序析构。Heap 的三份原稿均含 captures：`heapConstructor` 要复用 `liftClosure` 并建立拥有 ctx/drop_ctx；当前 `heapLifecycle` 的正序元素析构须改成 stage0 的逆序。保存环境禁止含借用的捕获（E0307），元素本身可带借用，两套规则分别处理。

集合后续接入共用两阶段 receiver 保留、借用元素存储/弹出来源，以及 Call 返回 `&inout` 的临时稳定 place；后者是 `run_collection_returns` 的实际依赖。Deque 的 4 个首错包括 deque_ring、run_index_two_phase_defaults 与两份冷启动 T01；Heap 的 3 个包括 collection_drops/returns/collections，其中 run_collections 仍有 scope/spawn，不按 7 个首错承诺新增接受 7 个。泛型类型的方法留作独立块，并发与 Send/Sync 合并设计。只读接入路线保存在本机 `compiler/target/interface72/next-collections.md`，本批未开始实现集合功能。

## 51. 阶段 B 第十四批：Deque 与通用 Heap 保存环境（2026-12-03）

批次标签 `collections73`。`use std/collections` 下的 `Deque[T]{}`、四个双端修改方法、`len`/`clone`，以及 `Heap[T].by(...)` 的通用元素和保存捕获环境已进入自举编译器。元素可含 String、用户 Drop、借用 str、动态接口 Box，并沿用字段、Vec/Optional/Map 组合、泛型替换和返回值的共同类型/拥有权机制。Rust stage0 与 runtime 未改动。

**Deque。** 复用冻结 runtime 的环形缓冲区，push 转移拥有权，pop 返回拥有型 Optional 并清空原槽位，clone 按逻辑顺序深拷贝，析构按逻辑逆序释放尚存元素。空构造是显式 API，不代表语言默认值；`take(&deque)` 为 E0405。无直接索引、切片、for 遍历或公开 reserve 方法，后者按 stage0 报 U0001。

**Heap 与保存环境。** 元素不再限定 `(String, int)`；比较闭包支持类型标注、表达式/块正文及普通函数调用，bool true 表示左元素先出。Copy 捕获在构造时复制，拥有型捕获移动进 ctx，随后使用原变量为 E0402；回调的元素参数和捕获只读。任何携带借用的捕获为 E0307，包含 str、Vec[str]、引用；这与元素可携带借用是两条独立规则。环境由已有 `liftClosure` 生成普通函数和适配器，ctx 随 Heap 移动；析构先逆序释放元素，再逆序释放捕获与 ctx。捕获已转移但后续表达式 try/return 提前退出时，由已登记的 Heap 临时值清理。Heap 的 clone/default 仍分别为 E0001/E0405。原先无捕获的 tuple 专用路径保留，已接受原稿的生成 C 不变。

**接收者与借用。** Call 返回 `&inout` 可以直接作为修改方法接收者，只求值一次，并保留真实 owner 来源；该路径同时修复 Vec/String/Map 的相关方法。普通具名集合仍允许 `q.pushBack(q.len())` 两阶段读取，索引位置或已有独占引用在参数求值期间保护 owner。`pick(&lists).push(lists.len())` 为 E0403；临时引用的 root=-1 不再与字面量错误地视为同一局部变量。Deque/Heap 借用元素沿用存储与弹出来源检查，同一外部字符串的多个合法视图可进入同一集合；活着的弹出视图继续保护源 owner。

**合同。** 新增 31 项（run 12 / reject 18 / shared_unsupported 1）；7 个 batch48 Heap 原用例保持 ID、路径和源码字节，原位升级为 run。本批共 38 项合同，主清单 1891 项，已加入 POST_FREEZE_BATCHES。期望全部取自冻结 stage0；重点覆盖 wraparound、clone 独立性、Drop 顺序、捕获移动、部分构造、借用来源、索引/临时引用接收者及动态接口元素。最终门禁数字见下。

**交付验证。** 源码与清单冻结后的唯一一次 Core 为 **125/125**、辅助 **13/13**，C 与二进制固定点通过；本批 38 项合同全部匹配 stage0，完整校准 **823/0/3**，原稿无子集越界、异常退出或超时。Rust-free 种子已更新且 current，种子构建的固定点及驱动自编译检查通过。生成 C **2,352,058 B**、二进制 **1,154,856 B**；共享主机采样不作性能趋势结论。

**语料增量。** 622 个原稿与 interface72 最终编译器比较，原先接受的 330 项退出码、诊断和生成 C 均不变。新增 6 个路径：`benchmarks/small-c-v1/deque_ring.yv`、`compiler/tests/p0/run_collection_drops.yv`、`run_collection_returns.yv`、`run_index_two_phase_defaults.yv`，以及 `experiments/coldstart-2026-11-21/yavo/T01.yv`、`experiments/coldstart-2026-11-21-r4/yavo/T01.yv`。collection_drops/returns 的完整原稿运行输出与 stage0 相同，分配检查通过。`run_collections.yv` 已推进到 scope 并发阻塞。

**覆盖与剩余。** stage0 接受集合仍为 394，自举接受 **330 → 336/394**，独立源码/模块图 **180 → 186/224**。剩余 **58** 个首错：并发 **45**（std/sync 29、scope 16），泛型类型的方法 **3**，Send/Sync 能力组合 **3**；另 7 项各 1 为 Map Id 键、Arena、Map str 键、索引 inout 实参、map 字面量、Set[str]、切片元素类型。Deque 与 Heap 泛化不再是原稿首错。

**范围与证据。** 源码和清单冻结后只运行一次最终 Core，选择语义骨架与本批变更；基线为已验证的 `a293180d`，Full 升级规则与 legacy batch=58 保持不变。本批没有新开活受试者，也没有重跑第五轮固定 24 份提交或独立 Rust 测试矩阵；Rust 回归由必需 CI 作业执行。紧凑记录为 [collections73-delivery-2026-12-03.json](compiler/validation/collections73-delivery-2026-12-03.json)，本机证据在 `compiler/target/ci/collections73/` 与 `compiler/target/collections73*/`。

**提交与 CI。** 实现提交 `c34140f94c5c52b4a4da65d70546ef76fd1a4443` 已推送。[CI 47085695291](https://github.com/msly/yavo/actions/runs/47085695291) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现。

**下一批。** 优先接通泛型 struct 的普通方法：原稿阻塞为 `compiler/tests/modules/basic/main.yv`、`compiler/tests/p0/run_generics.yv` 和 `experiments/coldstart-2026-11-19/programs/T09.yv`。按接收者实例化 owner 的类型环境并复用现有函数实例缓存；方法自己的类型参数、泛型类型声明 Drop/Eq/Ord/interface 仍按冻结 stage0 的边界处理。具体入口为 generate 的惰性模板分类、registerFunctionInstance 的 owner 实参绑定、userCall/methodResultType/receiverType 的具体签名取得，以及 currentTypeParameter 的 owner 环境查找；计算得到的 receiver 必须只求值一次，不扩大全局 peekType。只读设计在本机 `compiler/target/collections73/next-generic-methods.md`，尚未实现。并发与 Send/Sync 留作联合实现，避免只放开语法而缺失线程安全能力检查。

## 52. 阶段 B 第十五批：泛型结构的普通方法（2026-12-03）

批次标签 `genericmethods74`。泛型 struct 内的普通 self / inout self / sink self 方法按具体接收者实例化，支持多类型参数、方法参数与结果中的 T、Self 与裸 owner 名、方法链、递归、泛型函数内调用、借用返回及模块导出。原有非泛型方法路径保留，Rust stage0 与 runtime 未改。

**实例化机制。** 解析器移除 generic owner 的方法 blanket U0001；所有 owner-generic 方法进入惰性模板分类，包含无 self 的静态声明。缓存键为 `(methodDecl, ownerArgs)`，实参只从具体接收者取得，复用 owner 的 namedEnvironment、TypeEnvironment.selfDecl/selfType 以及现有 fnInstances 工作队列。先登记签名再检查正文，递归复用同一实例；未调用的错误正文不会提前报错。普通调用、borrow 来源和 drop 沿用具体类型规则，运行时不新增泛型字典或 vtable。

**计算接收者。** receiverType 可查询显式泛型构造、泛型工厂及具体方法结果；全局 peekType 仍保留冻结 stage0 的推断边界。无法静态判定的 receiver 求值一次后，把完整 Value 的临时、owner、借用来源状态传入 checkedCall，readonly/sink 调用共用移动与提前退出清理。返回 `&inout` 的 Call/Paren/Field 接收者复用 receiverPlace 和参数冲突检查；拥有型临时调用 inout 为 E0014，临时 owner 的借用逃逸为 E0305。普通具名 receiver 的两阶段保留规则不变。

**模块与边界。** 导出的 pub owner，其方法无需再单独标 pub；私有 owner 为 E0010。方法自身的类型参数、泛型 owner 的协议声明、泛型 enum/interface 仍 U0001；泛型 owner 的静态调用也保留 U0001。冻结 stage0 对裸 owner 静态调用会读到占位签名，零实参可能不执行正文，本批不把该路径实例化为可用功能。用户方法的结果和显式泛型构造没有加入全局实参推断；`wrap(wrap(8))` 仍需写外层类型实参。索引位置的普通函数 inout/用户方法 inout 保留既有子集边界。

**合同。** 新增 20 项：run 9 / reject 8 / shared_unsupported 3，另 2 个模块辅助文件；无旧合同升级，主清单 1911 项，已加入 POST_FREEZE_BATCHES。覆盖 Stack 的 int/String/Drop 多实例、Self/裸 owner、多参数换实例、同实例递归、惰性错误正文、拥有权/借用、计算 receiver 单次求值、owner bounds 与模块可见性。候选 20/20，9 个运行合同分配检查通过。

**最终验证。** Core **107/107**、辅助 **13/13**，C 与二进制固定点通过；本批 20 项合同全部通过，完整校准 **832/0/3**，原稿无子集越界、异常退出或超时。Rust-free 种子已更新且 current；生成 C **2,374,940 B**、二进制 **1,164,968 B**，尺寸直接读取最终 Core 产物，本机未重复额外性能采样。

**语料增量。** 622 个原稿中，原先接受的 336 个退出码、诊断与生成 C 均不变。新增 `compiler/tests/modules/basic/main.yv`、`compiler/tests/p0/run_generics.yv`、`experiments/coldstart-2026-11-19/programs/T09.yv`，三份完整原稿均与 stage0 运行对拍通过并启用分配检查；括号检查器使用合法、错配、未闭合和多余闭合输入。modules/basic 输出 Ada 10 8；run_generics 的既有期望输出保持一致。

**覆盖与剩余。** stage0 接受集合仍为 394，自举接受 **336 → 339/394**，独立源码/模块图 **186 → 189/224**。剩余 **55** 个首错：并发 **45**（std/sync 29、scope 16），Send/Sync 能力组合 **3**；另 7 项各 1 为 Map Id 键、Arena、Map str 键、索引用户方法 inout 接收者、map 字面量、Set[str]、切片元素类型。泛型类型的方法不再是原稿首错。

**验证范围与修正记录。** Core 选择语义骨架与本批变更，基线为已验证的 `7110334`；Full 升级规则与 legacy batch=58 保持不变。首次启动在发现源码尾部多余空行后中止，规范 EOF 后冻结输入；首个完整 Core 为 106/107、辅助 13/13，唯一失败来自 shared_unsupported 夹具同时产生 stage0 的 U0001 与 E0019，随后收窄该夹具并重新完成最终门禁。编译器实现未因该分类修正而变化，种子无需重建。本批没有新开活受试者、没有重跑第五轮固定 24 份提交，Rust 回归由必需 CI 执行。交付记录为 [genericmethods74-delivery-2026-12-03.json](compiler/validation/genericmethods74-delivery-2026-12-03.json)，本机原始证据保存在 `compiler/target/ci/genericmethods74/` 与 `compiler/target/genericmethods74*/`。

**提交与 CI。** 实现提交 `c0cba3350230ae19480ca83029d1fdb0f6d2f5af` 已推送。[CI 47099168561](https://github.com/msly/yavo/actions/runs/47099168561) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现。

**下一批。** 以 Map[str,V] / Set[str] 与非空 Map 字面量为主线，同批补齐拥有型 tuple Slice，独立接入索引用户方法的 inout receiver。实际候选是 run_closures、run_maps、run_sets、首轮冷启动 T01 和 run_index_methods；前两项共享借用键与 storeBorrow 链路，字面量复用临时 owner 清理，索引接收者复用 placeOf/receiverArgumentConflict。Arena/Id 另批：Id[T] 需要保留完整键类型身份，run_arena 还含 Rc 与 scope/spawn；无并发的直接目标是 run_arena_drops。只读接入笔记在本机 `compiler/target/genericmethods74/next-nonthread.md`，上述功能尚未实现。

## 53. 阶段 B 第十六批：借用文本集合、Map 字面量与索引接收者（2026-12-03）

批次标签 `mapviews75`。新增 `Map[str,V]`、`Set[str]`、非空 Map 字面量、拥有型 tuple Slice，以及索引位置上的具体用户 `inout self` 和 `sort`/`sortBy`。词频统计、去重、嵌套映射、排序后截取和嵌套容器修改的五个完整原稿现已运行；Rust stage0 与 runtime 未改。

**键表示与借用。** str 使用独立 key code 9 和 `s_` C helper，原 String/整数编码与 helper 保持不变。entry 存 `yv_str` descriptor，按字节 hash/比较，克隆复制 descriptor，释放不碰文本字节。类型系统的 carriesBorrow 包含 Map 的键；set/add/update 将键和值的来源合并到集合，clone 和返回保留来源。临时或晚生 owner 报 E0305，caller-owned inout 写入借用报 E0306；经 RefMut 的 set/add 保持 stage0 U0001，update 为 E0306。插入要求实际 str，查询可接受 String。迭代的 str 键只继承文本 owner，String 键继续借用 Map entry，因此拷出的 str 键不会额外钉住 Map 头。

**字面量与清理。** AST 末尾追加 Map kind，交替记录 key/value；期望类型或首对元素提供键值类型。逐对按 key→value 求值，重复键复用 set 的替换和顺序语义。Map 在首项插入前登记 owner；拥有型 key 在 value 的 try-return 期间保留临时清理，成功插入后清零已转移值，错误边按既有生命周期丢弃已插入条目。推断、嵌套、覆盖 Drop 和中途失败合同均由 stage0 定标并启用分配检查。

**视图与索引。** 删除 Slice 对非 Copy 元素的额外白名单，沿用实际 sizeof(T)、只读引用与字段借用来源；tuple 切片不复制 String，toVec 仍要求 Copy。用户 indexed inout 和 indexed sort/sortBy 复用 receiverPlace；索引求值一次，求索引时可读 owner，元素借出后的参数读写 owner 均 E0403。只读容器先于字段投影报错，修正 tuple Slice 字段修改的 E0014 诊断。命名 receiver 的两阶段预约、动态 indexed inout 的 E0014、普通函数显式 `f(&v[i])` 的 U0001 保持原合同。

**边界与合同。** Map 的借用值、bool/Id/泛型 key、含借用集合的 aggregate 字段、非空 Map 字段默认值仍受现有边界约束。新增 **28** 合同（run **10** / reject **16** / shared_unsupported **2**），**6** 个原字节不变的旧 unsupported 晋升；主清单 **1939**，已注册 POST_FREEZE_BATCHES。首轮 33/34，唯一差异为上述诊断顺序；实际原稿暴露的 indexed sort 已补通并加入原有运行合同。源码与合同随后冻结，一轮最终 Core 完成。

**最终验证。** Core **121/121**、辅助 **13/13**，C/二进制固定点通过；28 新合同和 6 晋升全部通过，校准 **848/0/3**，种子 current。生成 C **2,402,530 B**、二进制 **1,180,312 B**，尺寸直接来自最终 Core。完整原稿扫描无子集越界、异常退出或超时；Rust 回归由必需 CI 执行，本机未额外跑 Rust 套件或性能采样。

**原稿增量。** 622 个原稿差分，原先接受的 **339** 个退出码、诊断和生成 C 均不变。新增 `compiler/tests/p0/run_closures.yv`、`run_maps.yv`、`run_sets.yv`、`run_index_methods.yv` 与 `experiments/coldstart-2026-11-19/programs/T01.yv`；五份均用最终 stage2 与冻结 stage0 的运行输出对照并通过分配检查，T01 使用非空输入覆盖计数、同频次排序和前五截取。

**覆盖与剩余。** stage0 接受 394 个路径；selfhost **339 → 344/394**，独立源码/模块图 **189 → 194/224**。剩余 **50** 个首错：并发 **45**（std/sync 29、scope 16），Send/Sync 能力组合 **3**，Map Id 键 **1**、Arena **1**。本批未新开活受试者、未重跑第五轮固定 24 份提交，历史成功率保持冻结测量。Core 继续采用语义骨架与相对 `51bb07c` 的变更合同，legacy batch=58 和 Full 升级规则不变。

**提交与 CI。** 实现提交 `92c097e5819d40e18a0a2137745a5d9b0557b78e` 已推送。[CI 47105591772](https://github.com/msly/yavo/actions/runs/47105591772) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现。

**下一批。** Arena/Id：用完整 Type 身份保存 `Id[T]` 的 T，贯通 Map/Set key、相等、排序和泛型；复用 runtime 已有 arena/slot/id 的 add/get/getMut/remove、代际失效和槽复用。Arena 拥有元素、不可 clone，Id 是 Copy 身份且不继承 T 的借用/Drop；析构按物理槽逆序只丢 live 值。直接完整原稿目标为 run_arena_drops；run_arena 后半仍含 Rc 与 scope/spawn，并发/Send/Sync 留联合批。实现入口笔记在本机 `compiler/target/mapviews75/next-arena.md`。本批证据见 [mapviews75-delivery-2026-12-03.json](compiler/validation/mapviews75-delivery-2026-12-03.json)。

## 54. 阶段 B 第十七批：Arena 与完整 Id 类型身份（2026-12-03）

批次标签 `arenaid76`。接通 `Arena[T]`、`Id[T]`、完整 Id Map/Set 键、比较排序与泛型。冻结 runtime 已提供底层槽位、代际与身份管理；本批只改 Yavo 编译器和生成的类型化 helper，Rust stage0 与 runtime 均未改。

**类型身份。** AST 新增 Map keyChild，类型增加 keyType 与独立 mapKeys pool；只为 Id 键登记完整类型，String/str/整数沿用原编码、注册顺序和 helper 名。Map/Set 构造、参数推断、字面量、查询和更新均保留 Id 的 T；Id[int] 与 Id[Person] 即使 C 都是 yv_id，也不能混用。hash 同时包含 arena/slot/generation；相等、排序、Vec/Slice contains 复用 runtime Id 比较。遍历拷出的 Id 不借用集合头。

**Arena 生存期。** 空构造取得唯一 identity；add 消费元素并返回无借用的 Id；remove 转移 Optional 载荷并清零旧槽；get/getMut 借用实际槽位；getCopy 要求 Copy，否则 E0404。移动 Arena 不改变 Id；旧代际返回 none/false，异 Arena 同型 Id 查询触发 P-ARENA-ID。析构按物理槽逆序只丢 live 元素，包含用户 Drop、嵌套容器及 try/return 提前退出。Id 是 Copy、无 drop，不继承 T 的借用或析构性质，递归 Person→Vec[Id[Person]] 在 Id 处截断属性遍历。

**借用与边界。** Arena 保存借用元素的实际来源；get/getMut 额外保护 Arena 存储，嵌套 RefMut 再借用同时保留父引用和底层 owner。getCopy/remove 的 str 结果只保留文本来源。临时/晚生 owner 为 E0305，caller-owned inout 借用存储为 E0306；借用插入经已有 RefMut descriptor、Id.clone 继续 stage0 的 U0001。Arena 不可 clone、不能隐式默认构造，Id 不可直接构造。现有 Map bool 键、借用值和其余容器边界保持。

**合同与修正。** 新增 **40** 合同：run **11**、panic **1**、reject **26**、shared_unsupported **2**；主清单 **1979**，无旧夹具晋升。首轮候选 34/37，三份运行失败均为 Set[Id[T]] 构造丢失子类型，已改为解析完整 annotation。独立审查另补齐空类型参数 E0020、Id[Missing] 构造 E0001 优先级、嵌套 getMut 来源和 RefMut 查询参数冲突 E0403；最终候选 40/40。额外核对六个可能受键解析影响的旧合同，0 差异。源码与合同随后冻结。

**最终验证。** 完整 Core **127/127**、辅助 **13/13**，两代 C/二进制固定点通过，校准 **860/0/3**。第一次 Core 在 63 个通过用例后被远程工具默认超时终止，未产生失败；连接器公布 timeout 而服务器要求 timeout_ms，修正调用后从头完成一轮 Core，中断回执和原因保留。C 种子已更新、Rust-free 固定点通过、seed check 为 current。最终 C **2,482,855 B**、二进制 **1,245,320 B**；本机未额外性能采样，Rust 回归留必需 CI。

**完整原稿。** 最终 stage2 对 622 份冻结原稿差分：原先接受的 **344** 份退出码、诊断和 C 字节均不变；新增未修改的 run_arena_drops，Release 的 stage0/最终 stage2 两产物输出与既有期望相同，构建和运行均启用分配检查。输出顺序为 drop one→removed→drop two→drop three→done，锁定槽位复用后按物理槽逆序析构。无子集越界、异常退出或超时。run_arena 的首错从 Map Id 键移到 scope，仍不计完整接受。

**覆盖与剩余。** 原稿 **344→345/394**，独立源码/模块图 **194→195/224**。剩余 **49** 个首错：std/sync **29**、scope **17**、Send/Sync 类型后缀 **3**。未新开活受试者或重跑固定 24 份提交，历史首编和修复轮数不改写。Core 以已验证 ee2c511 为变更基线，legacy batch=58 与 Full 升级规则不变。

**提交与 CI。** 实现提交 `43e9b7b00bb46176d99b799c565468642cfad9ca` 已推送。[CI 47137087064](https://github.com/msly/yavo/actions/runs/47137087064) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现。

**下一批。** 按完整源码依赖细分剩余 49 路径：共享所有权/锁守卫 12，作用域线程与结构能力 22，Channel 11，动态接口能力 4。先做 `shared77`：Rc/Arc/Mutex/Guard、clone/lock/tryLock/with 和透明投影，直接目标 run_sync_local、T-P4p/T-P6p/T-V5/T-GP5 及副本（12 路径/6 份不同源码）；再接 scope/spawn/Join。Rc/Arc clone 只增引用计数，不要求 T 可克隆；Guard 到作用域末尾解锁，来源不能逃出 with（E0703）。后续线程批必须把 scope loan 固定到 scope 结束，并补 println 整条语句锁。详细入口、源码裁判与分组见 [后续实施计划](docs/arenaid76-next-shared.md)。[本批交付证据](compiler/validation/arenaid76-delivery-2026-12-03.json)。

## 55. 阶段 B 第十八批：共享所有权与锁守卫（2026-12-04）

批次标签 `shared77`。接通 Rc/Arc/Mutex/Guard、clone/lock/tryLock、with 和透明字段/索引/方法投影；Rc/Arc clone 只增加引用计数，不要求元素可克隆。最后引用析构元素，Mutex 析构元素与锁，Guard 只解锁。Rust stage0 与 runtime 未修改。

**类型与权限。** 四类保留完整 child 身份；Rc/Arc 只读，Mutex 不透明投影，拥有型 Guard 可修改。普通借用参数和借用 pattern/loop 不传递写权限；if-let 从临时 tryLock 取出的 Guard 拥有修改权限。支持内建clone的内容可经g.clone克隆，Guard本身不复制，Vec[Guard].clone仍不可用。Mutex/Guard 要求逐文件 use std/sync；泛型用户 Rc/Guard 名称优先级与 unit 注解保持 stage0 语义，unit 构造拒绝。

**生命周期。** with 与普通 Guard 绑定持锁到词法清理；return/try/break/continue 释放块内仍拥有的Guard。let _ 立即解锁，sink 转移后原 owner 可移动。Guard 保留 Mutex 存储所有者的借用来源，经外层指针或聚合字段传播，不额外增加引用计数；with 视图逃逸 E0703。冻结 stage0 对 Guard 最后使用后提前移动 Mutex 的个别路径检查过宽，会导致释放后解锁；selfhost 对这两类路径保留 U0001，仅做静态 oracle 校验。Guard 后续仍使用的冲突为 E0102。同线程二次 lock 精确 panic P-LOCK-REENTRANT，tryLock 返回 none。

**合同与修正。** 新增 **53** 合同：run **18**、panic **1**、reject **29**、shared_unsupported **3**、安全保留边界 unsupported **2**；主清单 **2032**，无旧合同晋升。初版 30/44 暴露共享 helper 重名、with 初始化临时值作用域和 if-let Guard 权限；候选三 48/48。审查补齐 Vec Guard 自引用实参、Arena E0102、冻结泛型推断边界，最终候选四 **53/53**，另有12项推断检查符合裁判。原稿附带的 &Struct 临时只读借用补齐到语句末尾清理，存储逃逸 E0305。

**最终验证。** Core **140/140**、辅助 **13/13**，C/二进制固定点通过，子集校准 **879/0/3**。首轮 Core 在固定点及3个语义用例通过后遇到磁盘 ENOSPC；无语义用例失败，源码未变，清理约5.37 GiB未使用 Zig/Yavo 构建缓存后完整重跑通过，回执与清理记录保留。C 种子已更新，Rust-free 固定点通过，seed check 为 current。最终 C **2,547,169 B**、二进制 **1,273,048 B**；未在共享服务器另做性能采样，Rust 回归交给必需 CI。

**完整原稿。** 最终 stage2 对 **622** 份冻结原稿差分：既有 **345** 份退出码、诊断与生成 C 字节不变；新增 **12路径/6份不同源码**，含 run_sync_local、T-P4p/T-P6p/T-V5/T-GP5 及历史副本。stage0 与最终 stage2 实际构建运行全部符合原期望，10个正常退出、2个精确递归锁 panic；正常程序无分配泄漏。覆盖 **345→357/394**，独立源码/模块图 **195→201/224**。无子集越界、异常退出或超时。

**剩余与验证口径。** 剩余 **37路径/23份不同源码**，首错 scope **25**、Channel **8**、能力后缀 **4**。本批未新开活受试者，也未重跑固定24份提交；历史首编和修复次数不改写。Core 基线为58a1267，legacy batch=58与Full升级规则保持。

**提交与 CI。** 实现提交 `47421efa0b84822f5c506117130aebb770f27bf1` 已推送。[CI 47148844666](https://github.com/msly/yavo/actions/runs/47148844666) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现。

**下一批。** `threads78` 完成 scope/spawn/Join、结构化 Send/Sync、scope借用固定和整条println锁，完整原稿候选22路径/14份不同源码；之后 Channel 11/7、动态能力4/2。目标包括 run_arena、run_arena_resources、run_arena_sync、run_collections、run_threads、模块Arena与各轮T06。详见[下一批计划](docs/shared77-next-threads.md)及[本批交付证据](compiler/validation/shared77-delivery-2026-12-04.json)。

## 56. 阶段 B 第十九批：作用域线程与结构化能力（2026-12-04）

批次标签 `threads78`。接通 scope/spawn、推断 Join、结构化 Send/Sync、scope 借用固定与整条输出锁。支持普通、推断泛型及导出模块函数，实参从左到右只求值一次。Rust stage0 与 runtime 未修改。

**所有权。** 隐藏 Scope owner 先于块内局部声明；正常退出、return、try、break、continue 都沿既有清理路径等待线程。runtime 先等待全部线程，再按 spawn 顺序析构未领取结果并释放记录。worker 接管 sink 形参，普通函数清理形参，worker 只释放参数包；后续实参 try 失败仍清理已求值拥有值。Join 只能领取一次，第二次使用 E0402；领取后记录仍归 Scope 所有，避免结果和记录的释放责任混合。

**能力与借用。** sink 实参和结果要求 Send，普通实参要求 Sync，结果不得携带借用。完整 Type 与能力组成递归 visited 键，Map/Set 保留完整键身份，Id 在 phantom 子类型处截断；Arc 要求 Send+Sync，Mutex 要求 Send。spawn 来源固定到 scope 结束，显式 join、分支合并与循环重放不提前解除固定；冲突写入/移动 E0102，临时或 scope 内新建 owner 为 E0705。移入 Vec[str] 与 Copy 文本描述符保留实际文本来源，不错误固定已移动的容器槽。

**边界与输出。** 显式 Join 注解、显式泛型 spawn、Join 再移动、分组/临时 Join 接收者、方法/闭包/函数值 spawn，及线程边界中的嵌套 Heap、冻结裁判不支持的可变引用实参仍为 U0001。只读引用无法抽出独占内容，名义字段借用限制另行维持；静态探针未执行潜在竞态路径。带 Spawn AST 的程序在所有输出操作数求值后加锁，覆盖完整 print/println/eprintln；操作数中的用户代码不在锁内运行。没有 spawn 的旧接受源码维持生成 C 字节。

**合同。** 新增 **63**：run **22**、reject **29**、shared_unsupported **12**；修正候选与冻结 stage0 均 63/63。旧 intkeys67_unsupported_named_scope 原字节晋升 run，旧2032条仅此项预期变更；主清单 **2095**。23项结构能力探针与独立生命周期审查通过。候选合同全套开始前修正裸 spawn 表达式语句白名单，合同首跑无失败。首次冻结74个输入；完整原稿发现次级阻塞并修正后，最终冻结79个源码/合同/策略输入。

**原稿驱动修正。** 首轮Core146/146、辅助13/13通过，随后完整原稿只接受21/22：run_collections在线程段后暴露Heap闭包的假捕获。保存型Heap的顶层局部Bind完成后，同名引用不再捕获外层拥有值；初始化器/声明前真实捕获仍以E0011拒绝。普通sortBy/update旧边界不变。复查另补齐lifted callback中的线程helper合并与输出锁标记继承；sortBy与Heap回调各有scope/spawn运行合同。首轮源码及回执独立保留。

**最终验证。** 修正后重新完成最终 Core **151/151**、辅助 **13/13**，C/二进制固定点通过，校准 **902/0/3**。种子更新、Rust-free 固定点及 seed check current。最终 C **2,626,134 B**、二进制 **1,322,184 B**；本机未追加性能采样，Rust 回归由必需 CI 执行。

**完整原稿。** 最终 stage2 对 **622** 份冻结原稿差分：此前接受的 **357** 份退出码、诊断和 C 字节均不变。新增 **22路径/14份不同源码**，全部与冻结 stage0 构建运行核对，包含空输入和跨线程分段边界的 **30次执行/每个编译器**，均通过分配检查。完整目标包括 run_threads、run_arena、run_arena_resources、run_arena_sync、run_collections、模块Arena、各轮T06及T-P1p/T-P3/T-GP1历史副本。覆盖 **357→379/394**，独立源码/模块图 **201→215/224**，无子集越界、异常退出或超时。

**验证口径。** Core 基线为 cebd6b0，legacy batch=58 与 Full 升级规则不变；本批在既有清理/借用框架及冻结 runtime 上增加 typed lowering，未重写所有权模型、ABI或runtime。未新增活受试者，未重跑完整固定24份提交，历史首编与修复次数不改写。

**提交与 CI。** 实现提交 `234d6ba6d84a06bf90953617ce733b5911e55b53` 已推送。[CI 47253946066](https://github.com/msly/yavo/actions/runs/47253946066) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现。

**下一批。** 剩余 **15路径/9份不同源码**，首错 Channel **11**、动态能力后缀 **4**。接 channels79：有界 Channel、send/recv/close/clone、推断 SendError 和队列/结果析构，候选11路径/7份不同源码；再接 dyncaps80（4/2）。详见[实施计划](docs/threads78-next-channels.md)与[本批证据](compiler/validation/threads78-delivery-2026-12-04.json)。

## 57. 阶段 B 第二十批：有界 Channel 与拥有值传递（2026-12-04）

批次标签 `channels79`。接通 `Channel[T]{cap: n}`、clone/send/recv/close、推断 `SendError[T].Closed(value)`，覆盖普通、借用、Arc 透明、索引及回调中的 receiver。容量表达式只求值一次，容量非正及溢出保持 runtime panic 与源位置。Rust stage0 与 runtime 未修改。

**所有权与关闭。** send 先求值借用 receiver，再消费实参；成功由队列拥有载荷，关闭失败由 Closed 持有，已交接临时归零。recv 将队首元素移入 Optional，旧槽退出队列所有权。clone 只增同一队列引用计数，不要求载荷可克隆；最后一个句柄按 FIFO 清理剩余元素。close 幂等、唤醒发送/接收等待者并保留已有元素，排空后 recv 返回 none；丢弃单个句柄不隐式 close。

**类型与能力。** Channel 保留完整 T，要求 std/sync 的文件级 import；携带借用载荷 E0704，构造的非 Send 载荷 E0701。Channel 的 Send/Sync 都取决于 T:Send，Id 的 phantom 子类型仍为能力叶子；嵌套 Heap 保留 U0001。合成 SendError 使用普通 Named 枚举、Closed tag0/field0 和完整载荷身份，参与延迟布局完成及现有模式/清理生成；不引用不存在的用户声明。

**安全与后端边界。** 冻结 stage0 接受发送实参先销毁/替换 receiver 的四种形状，selfhost 在实参期间固定来源并报 U0001；这些裁判仅静态检查。已有显式借用冲突仍保持 E0102/E0403。Unit 字面量 send 保持 E0001；冻结 check 接受但生成无效 void C 的 unit-return send/Unit recv 保留 U0001，未执行无效生成物。显式 SendError 注解、send Result.clone 和嵌套 Heap 保持共同 U0001；直接 SendError.clone 保持冻结 E0010。

**合同。** 新增 **64：run 22、panic 3、reject 30、共同不支持 3、安全/后端保留 6**。最终候选和冻结 stage0 校准均 64/64；旧 **2095** 条预期不变、无旧边界晋升，主清单 **2159**。独立类型探针覆盖15种Channel与15种合成枚举布局；构造分派及synthetic负索引交叉审查通过。初版候选两个首诊断差异已在最终冻结前修正，记录保留在交付证据。

**最终验证。** 冻结80个源码/合同/策略输入，最终 Core **151/151**、辅助 **13/13**，C/二进制固定点通过，校准 **927/0/3**。种子更新、Rust-free 固定点及 seed check current。最终 C **2,668,355 B**、二进制 **1,335,360 B**。本机未追加性能采样，Rust 回归由必需 CI 执行。

**完整原稿。** 对 **622** 份冻结原稿差分，此前接受的 **379** 份退出码、诊断和生成 C 字节不变；新增 **11路径/7份不同源码**，覆盖 **379→390/394**、独立源码/模块图 **215→222/224**。目标包括 run_channels、panic_channel_cap、两轮 T10 以及 T-P5p/T-GP3/T-GP4 历史副本。全部与冻结 stage0 构建运行核对；每个编译器 **15次执行**，含 T10 冻结公开输入、空输入、全非法输入，输出与分配检查通过。无子集越界、异常退出或超时。历史实验判分、首编与修复次数不改写。

**验证口径。** Core 基线 b8e9c8c，legacy batch=58 与 Full 升级规则不变；本批沿用已有清理/借用框架与冻结 runtime。关闭并发合同用 ready 通道建立先后关系和进程超时，不用睡眠假定调度，也不声称已观察线程进入条件变量等待。无新活受试者、未重跑完整固定24份提交。

**提交与 CI。** 实现提交 `1f5791e18470c82a64c018da9522086f5cb6b099` 已推送。[CI 47260657056](https://github.com/msly/yavo/actions/runs/47260657056) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现。

**下一批。** 剩余 **4路径/2份不同源码**，首错均为动态接口 Send/Sync 后缀。接 dyncaps80：能力属于擦除后的完整类型，具体 Box 构造验证、能力单向擦除、虚调用与单次释放及 Arc/Mutex/Channel 组合。目标 run_safety_combinations 与三份 T-P2p；见[实施计划](docs/channels79-next-dyncaps.md)和[本批证据](compiler/validation/channels79-delivery-2026-12-04.json)。

## 58. 阶段 B 第二十一批：动态接口 Send/Sync 能力（2026-12-04）

批次标签 `dyncaps80`。接通 `Box[I + Send]`、`Box[I + Sync]`、`Box[I + Send + Sync]` 的解析、完整类型身份、具体 Box 转换、能力单向擦除与并发组合。后缀顺序和重复项规范化；Rust stage0 与 runtime 未修改。[交付证据](compiler/validation/dyncaps80-delivery-2026-12-04.json)。

**类型与运行表示。** `Type.caps` 保存 Send/Sync 位，参与相等、描述、子类型注册、泛型实例和递归能力证明；`Type.decl` 保留基接口，动态值 C 表示、虚表和 drop/clone 槽继续共用。具体 Box 转换先检查实现关系，再独立检查 Send（E0701）和 Sync（E0702）；已有嵌套 Heap 保留 U0001。同一接口只允许减少能力，原有 root/owner/loan/origin 随值保留，擦除不增加分配或引用计数。

**组合与边界。** 普通参数及 Arc/引用投影可按目标擦除能力；裸 Dyn 可以先擦除、再隐式包装 Optional。已有 Optional/Vec/Map/Ref 及普通 inout 保持完整类型不变性，显式 some 仍要求载荷身份已经正确。虚方法的 inout self 共用基接口槽，只修改具体对象。Arc 要求 Send+Sync，Mutex/Channel 的能力沿各自载荷 Send 规则；借用来源与单次释放复用既有机制。

**普通合同与参考后端缺口。** 新增 **63：运行21、拒绝39、共同 U0001 3**；冻结 stage0 与候选最终校准均63/63。旧2159条预期及2476个fixture文件不变，主清单2222，无旧边界晋升。另有两项独立正例：不同能力的 Optional 同时出现，以及不同能力的泛型实例同时出现。冻结 stage0 check/emit 成功但 C 名称丢失能力身份，分别出现 `yv_opt_Dyn_Read` 重定义和 `yv_fn_wrap__Dyn_Read` 返回类型冲突；从未执行其失败产物。

两项缺口使用单列 manifest 和 `reference_backend_gaps.py`：先锁定源 SHA、具体 C 诊断与退出4，再验证 selfhost Debug/Release 的独立 stdout、stderr、退出码及分配检查，共 **2/2、4次执行**；诊断错误与源 SHA 错误两个负控被拒绝。门已接入 `subset_core.py`，三平台 Native 均须执行。Sweep 步骤补齐与安装步骤一致的 YAVO_HOME/YAVO_CACHE_DIR，使新增真实构建找到锁定 Zig；该工作流修正未改变编译器或本机Core的冻结输入；后续runner修正单列如下。

**最终本机验证。** Core **150/150**、辅助 **13/13**，C/二进制固定点通过；完整校准 **948/0/3**，种子更新、Rust-free固定点与 seed check current。stage2 C **2,687,587 B**、二进制 **1,354,656 B**。使用既有Core分层，legacy batch=58与Full升级规则不变；未追加本机性能采样，Rust回归由必需CI执行。

**完整原稿。** 最终stage2对 **622** 份冻结原稿差分，此前接受的 **390** 份退出码、诊断和生成C字节不变，零回归、零子集越界、零异常退出。新增 **4路径/2份不同源码**：`compiler/tests/p0/run_safety_combinations.yv` 及三个历史位置的 `T-P2p.yv`。全部由冻结stage0和最终stage2分别Release构建运行，各4次执行，与冻结输出一致并通过分配检查。接受覆盖 **390→394/394**，独立源码/模块图 **222→224/224**，该冻结接受集合的剩余首错为0；5个拒绝原稿首诊断变化保留在差分记录。

**CI合同修正。** 初始实现 `89cefd8` 的 [CI 47277442154](https://github.com/msly/yavo/actions/runs/47277442154) 在规划门失败：旧Unicode路径合同仍要求2个子进程，独立后端缺口门使实际调用为3。已补第三步的编译器/报告路径断言，保留ANSI默认编码负控，本机3/3通过；编译器、种子及84项冻结输入未变。修正后的提交重新执行完整三平台CI。

**macOS门禁可移植性。** 修正提交 `c625b5f` 的 [CI 47277908349](https://github.com/msly/yavo/actions/runs/47277908349) 为6成功、1失败、4策略跳过：三平台Seed与Linux/Windows Native成功，macOS的Core、原稿扫描及948/0/3校准通过。其两项参考构建均精确命中预期退出4、C诊断和C字节一致，却各留下0字节输出文件；下载归档的SHA及两个成员字节已核实。独立门现记录output_bytes，仅允许缺失或空的普通文件，非空仍拒绝，参考产物仍从不执行。编译器与种子未变；保留原84项Core快照，资格快照仅更新这一runner哈希，另行复验该门和正负控制，再由新提交执行三平台CI。

**提交与 CI。** 实现提交 `55226c4dc325a6482b7bd89503d9462d022dcf4c` 已推送。[CI 47279803978](https://github.com/msly/yavo/actions/runs/47279803978) 绑定该提交，最终 **success**：Validation tier、Linux/macOS/Windows 三个 Seed bootstrap 与三个 Native 共 **7 项成功**；独立 ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4 项按策略跳过**。三平台新种子均已复现，Native 的原稿扫描、校准与新增参考后端缺口门全部通过。

**下一批。** 第22批 `driverjson81` 接原生 `build/run --json` 与 `--json-diagnostics`，复用check的首错、不可变源码身份和现有输出保护/清理。冻结参考及旧selfhost的8个小探针已核实：JSON位于stdout前缀，run随后追加程序原始stdout，最终退出码仍反映后端/程序结果；保留现有 `--` 参数透传。见[实施计划](docs/dyncaps80-next-driver.md)。394/394是固定原稿接受集合的覆盖，CLI与保留语义边界继续按实际代理阻塞和独立合同排程；历史首编率、修复次数与实验评分不改写。

## 59. 阶段 B 第二十二批：原生 build/run JSON（2026-12-04）

批次标签 `driverjson81`。`build/run` 接受 `--json` 与 `--json-diagnostics`，生产实现只改 `driver.yv` 和 `main.yv`（+8/-5）；Rust stage0、runtime 与语言合同清单2222项不变。[交付证据](compiler/validation/driverjson81-delivery-2026-12-04.json)、[CLI机制与边界](selfhost/README.md#native-buildrun-json-and-process-streams)。

**前端与进程流。** `BuildOptions.jsonMode` 进入原来的单次 `compile`；根词法错误、模块与codegen首错共用 check 的诊断和源快照。前端拒绝时只向stdout写一个错误JSON与LF、stderr为空、退出1，在任何后端解析、临时目录或输出修改之前返回。成功时先写成功JSON与LF，再进入原驱动；该对象表示前端通过，源码输出保护、后端、程序和清理仍可决定非零最终退出码。run随后追加程序原始stdout，stdin/stderr/argv保持原始字节，包含非UTF-8与NUL。既有process.run的flush由实时JSON前缀握手合同验证。

**参数与文件边界。** 两个JSON拼写可在输入前后，重复或混用退出2；`-o`完整消费下一路径，`run --`后的字符串完全属于程序。usage文本保留原字节。所有可达源文件的输出身份保护、锁定Zig、后端流转stderr、临时邻居与已知文件清理规则不变；未知残留仍保留并使退出4。JSON不新增后端schema、warning、多错误恢复或输出原子替换。

**独立合同与晋升。** 新合同在候选构建前冻结，61项/阶段（真实build9、真实run7、usage9、读取2、前端12、快照2、输出保护6、驱动失败5、受控probe9）；Windows执行56项，明确排除两个FIFO、一个symlink和两个POSIX信号场景。三个旧JSON拒绝case保留原ID、源码、freeze和原预期身份，实际执行新行为。完整普通驱动门另暴露一项历史float62拒绝未晋升：首次112/114，两次失败均是原45B浮点程序；旧dyncaps80和本批生成C相同，冻结stage0校准输出`1.5\n`。单列历史晋升后，原case改为真实构建并运行，原冻结文件仍不改；首次失败与修正后回执均保留。

| 最终本机门禁 | 实际结果 |
|---|---:|
| 新JSON驱动，实际stage1与stage2 | 122/122；辅助8/8；独立oracle控制15/15 |
| 普通驱动，实际stage1与stage2 | 114/114；含普通stage2重建编译器、C固定点与程序验收 |
| 结构化诊断，实际stage1与stage2 | JSON/CLI196/196、文本160/160、补充16/16 |
| Core与辅助检查 | 87/87、13/13；C/二进制固定点通过 |
| 完整子集校准 | 948通过、0失败、3跳过 |
| 独立参考C后端缺口 | 2/2；selfhost Debug/Release共4次执行 |
| 完整原稿差分 | 622份，0回归、0拒绝变化；原394份C/诊断/退出码全不变 |
| 种子 | 更新、Rust-free固定点与current检查通过 |

原稿覆盖保持394/394、独立源码/模块图224/224；本批不增加语言接受数。stage2 C为2,687,777 B、二进制1,354,480 B，种子C为2,686,710 B。Core依现策略选择87项主干；旧结构化诊断默认仍要求Full完整清单，显式`--allow-core`验证当前policy/selector/manifest/fixture身份与完整重算选集后，仍执行全部CLI合同。共享helper因历史晋升更新后，三套CLI门均用不变的最终producer重新验收并实际打包；不重复运行未改输入的Core。三平台Native的Core与Full工作流今后均执行三套CLI门及归档。

**首次CI与修正。** [CI 47294772529](https://github.com/msly/yavo/actions/runs/47294772529) 三平台Seed成功，规划作业失败；Native未启动。规划作业只做depth-1检出，新增Core资格单元控制读取历史baseline时git show退出128。用同一提交的真实浅检出复现首次失败，随后仅修测试：真实selector使用明确给定的历史manifest和变更路径，校验baseline、命令、目录与编码。普通、无Git PATH、浅检出及浅检出无Git PATH四种环境各17/17。正式Core资格、三套CLI runner、编译器、种子以及独立合同均未因该修正改变。

**提交与 CI。** 实现提交 `58639ec0fe5473e8a04486c19b5ffa57329eba3d`，CI资格提交 `11256a6fd70c07cc2d50b7efac0a94db0fe8cbbc`，均已推送。[CI 47295562738](https://github.com/msly/yavo/actions/runs/47295562738) 绑定后者，最终 **success**：Validation tier、Linux/macOS/Windows三个Seed bootstrap与三个Native共 **7项成功**；独立ASan/UBSan、配对性能、agent evaluation preparation、第五轮实验归档共 **4项按策略跳过**。三个Seed均从本批C种子复现固定点并通过应用冒烟；三个Native均完成Core、原稿扫描/校准、普通驱动、结构化诊断、新JSON驱动及三份CLI证据打包。

**下一批。** 第23批 `driveremit82` 接 `check --emit-c OUTPUT`，复用同一次编译的诊断、源身份和C，沿独立emit-c的独占创建与退出3。先冻结旧字面路径兼容、JSON成功后写失败、源码别名、C字节一致及无后端副作用；build的C/native双输出合同另行处理。[下一批计划](docs/driverjson81-next-driver.md)。未新增活受试者或重测历史24份交付，首编率、评分和修复次数保持原测量。

## 60. 阶段 B 第二十三批：check 同次导出 C（2026-12-04）

`driveremit82` 的生产改动集中在 `selfhost/main.yv`。运行 `yavo check main.yv --emit-c main.c --json` 时，一次前端编译给出首错诊断、已加载源码的 SHA-256 和生成 C。导出无需 Zig。相同输入路径拼写下，C 与独立 `emit-c` 逐字节一致。[CLI 用法](selfhost/README.md#export-c-during-check)。

| 情况 | 可观察行为 |
| --- | --- |
| 前端拒绝或根文件读取失败 | 分别退出 1、3，保全输出；JSON 模式按原有诊断合同输出。 |
| 前端通过，目标为新路径 | 独占创建 C，退出 0。 |
| 前端通过，已有文件、目录或链接占用目标 | 退出 3。JSON 模式先输出成功对象，stderr 报 `cannot write output`。若首次创建后才出现系统写错误，可能留下部分新文件。 |
| 标志与操作数 | 单独的 `check --emit-c` 仍将其作为输入文件名。扩展形式把 `--emit-c` 的下一项原样作为输出名，缺操作数退出 2。独立 `emit-c` 的同字符串源码保护继续退出 2。 |

**独立验收。** 前一批最终 stage2 产生固定 C 身份，实际 stage1 和 stage2 分别用自己的独立 `emit-c` 再作字节比较。POSIX 两个 FIFO 成功用例在编译中分别改写已加载的根文件或模块，诊断源哈希和 C 均对应旧字节，重新编译修改后的文件得到不同 C。第三个 FIFO 用例检查拒绝时的快照与目标保全。硬链接保护在三个原生平台执行。Windows 清单排除三个 FIFO 和三个符号链接用例。[冻结合同](selfhost/tests/driveremit82/CONTRACT.md)。

**本机。** 新门 110/110，原生驱动 114/114，结构化诊断及文本兼容 372/372，原生 JSON 122/122，共 718 项。五份旧清单 224 个条目，旧边界晋升 0。Core 87/87、辅助 13/13，C 和二进制固定点通过。子集校准 948 通过、0 失败、3 跳过，独立参考后端缺口 2/2，Rust-free 种子 current。622 份冻结原稿的退出、stdout、stderr 及可生成的 C 均与上批一致，其中接受 394 份，覆盖 224 个独立模块图。公开 gcd 示例的导出 C 为 1,242 字节，使用锁定 Zig 独立构建后输出 `6`。

**三平台 CI。** 实现提交 `c8e91877c441b80e616eab936e4136980df1f384` 通过 Core 策略，7 项作业成功、4 项按策略跳过。Linux、macOS、Windows 的 Seed 和 Native 全部通过。按三个 Native 完成日志逐例清点，四套 CLI 的实际 stage1、stage2 结果如下。[CI 47301226041](https://github.com/msly/yavo/actions/runs/47301226041)、[含作业与日志哈希的交付证据](compiler/validation/driveremit82-delivery-2026-12-04.json)。

| 平台 | 普通驱动 | 结构化诊断与兼容 | 原生 JSON | 检查导出 | 合计 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Linux x86_64 | 114 | 372 | 122 | 110 | 718 |
| macOS arm64 | 114 | 372 | 122 | 110 | 718 |
| Windows x86_64 | 108 | 356 | 112 | 98 | 674 |

**下一批。** 第 24 批 `buildemit83` 接 `build --emit-c`。先固定 C 与程序输出的文件身份冲突、创建顺序，以及后端失败后保留 C 的行为。[双输出计划](docs/driveremit82-next-driver.md)。

## 61. 阶段 B 第二十四批：原生构建同时导出 C（2026-12-04）

`buildemit83` 接通 `yavo build main.yv --emit-c main.c -o app --json`。生产变更集中在 `selfhost/driver.yv`。驱动把同一次前端生成的 C 独占写入请求的路径，并把同一份内容写入后端私有目录。调用者可在后端失败后保留输入 C，结合 stderr 复查构建。JSON 的成功对象只描述前端，进程退出码表示整次构建的结果。[使用合同](selfhost/README.md#export-c-during-native-build)。

| 情况 | 退出码和产物 |
| --- | --- |
| 前端拒绝、选项错误或根文件读取失败 | 分别退出 1、2、3，两个用户输出均保全。 |
| 程序与源码同一文件，或预检已知的程序与 C 身份冲突 | 退出 2，保全两个目标。 |
| 其他既有 C 目标 | 独占创建失败，退出 3。之前的程序仍可用。 |
| 创建 C 后才显现的别名 | 再次查询文件身份，冲突时退出 2，保留完整 C，不启动后端。 |
| 工具链配置、启动或编译失败 | 成功导出的 C 保留。若驱动已进入程序替换阶段，旧程序可能已被移除，链接器也可能留下部分程序。 |

**Windows 旁文件。** 上批真实原生工件和本批锁定 Zig 对照均用于确认 Debug 的 PDB 名称。双输出模式在创建 C 前检查 PDB 与源码及程序的身份，在写 C 前后均检查 PDB 与 C 的身份。Windows Release 可把 C 导出到原本会用于 PDB 的新路径。文件身份检查和独占创建分别生效，并发改名仍有时间窗口。[冻结合同](selfhost/tests/buildemit83/CONTRACT.md)。

**兼容。** 六份旧清单共 279 个条目，仅 `usage_build_emit_c_boundary` 晋升。同一 case ID、原始 argv 和原模块图现在实际构建、执行，持久 C 与同阶段的独立 `emit-c` 以及前批冻结的 C 身份均吻合。`run --emit-c` 仍退出 2，诊断现在准确指向 `build --emit-c` 和独立命令。新清单记录了唯一诊断修订的前后 SHA。[旧用例晋升](selfhost/tests/buildemit83/legacy-promotions.json)、[独立冻结记录](selfhost/tests/buildemit83/freeze.json)。

**原稿与自举。** 最终 Core 87/87、辅助 13/13，C 和二进制固定点通过。子集校准 948 通过、0 失败、3 跳过，参考后端缺口 2/2，Rust-free 种子 current。622 份原稿中 394 份接受、228 份拒绝。逐份与上一批比较，退出码、stdout、stderr 及生成的 C 均一致，独立模块图 224/224。正式 stage2 双输出构建 gcd 示例得到 1,242 字节 C 和可执行程序，程序输出 `6`。再次导出退出 3 且两个产物哈希一致。使用另一个新 C 路径时，故意设置无效后端配置得到完整 C，原程序仍在。

**三平台 CI。** 实现提交 `7e752e52fce83039992c17378d61352e56e3718b` 完成分层验收。7 项作业成功、4 项按策略跳过。下表来自三个已完成 Native 作业的逐例日志。新门另按 CI 归档逐文件复核生成 C、可执行程序、后端捕获内容及 Windows PDB。[CI 47328256442](https://github.com/msly/yavo/actions/runs/47328256442)、[交付证据](compiler/validation/buildemit83-delivery-2026-12-04.json)。

| 平台 | 旧四套 CLI | build 双输出（stage1 + stage2） | 全部通过 |
| --- | ---: | ---: | ---: |
| Linux x86_64 | 718 | 50 + 50 | 818 |
| macOS arm64 | 718 | 50 + 50 | 818 |
| Windows x86_64 | 674 | 50 + 50 | 774 |

**下一批。** `buildtarget84` 接显式 `build --target`。宿主决定使用哪一个 Zig，目标决定输出格式、机器架构、默认名和链接器旁文件。[六目标提案](docs/buildemit83-next-target.md)。

## 62. 阶段 B 第二十五批：显式构建目标（2026-12-04）

Rust-free 驱动使用宿主安装的锁定 Zig，把指定目标作为独立的 `-target` 参数传给后端。Linux musl、Windows GNU 和 macOS 均有 x86-64、arm64 两种目标。显式 Windows 目标用源文件 stem 再设置 `.exe` 扩展名，例如 `task.test.yv` 生成 `task.exe`。显式 `-o` 保留字面路径。省略目标沿用此前命名。可与 Release、JSON 和持久 C 导出组合。[命令合同](selfhost/README.md#explicit-build-targets)。

Windows Debug 的链接器会在宿主输出目录生成同名 PDB。驱动在链接前检查旁文件与程序、已加载源码的身份，有 C 导出时还在创建前后检查其身份。POSIX 上的大小写冲突按输出目录实际查找规则判定。未知、空、缺少和重复的目标在读源前退出 2。七份旧清单共 339 项，唯一涉及目标的旧边界传入省略 musl 的 `x86_64-linux`，继续按用法错误处理，晋升 0。[冻结用例](selfhost/tests/buildtarget84/CONTRACT.md)。

| Native 作业 | 原五套 | 显式目标 stage1 + stage2 | 六套总通过 |
| --- | ---: | ---: | ---: |
| Linux x86-64 | 818 | 39 + 44 | 901 |
| macOS arm64 | 818 | 39 + 39 | 896 |
| Windows x86-64 | 774 | 37 + 37 | 848 |

Linux x86-64 的 stage2 使用同一份输入生成六个真实程序，按 ELF、PE32+、Mach-O 的机器字段验证。三个 Native 作业各运行本机构建的匹配程序，覆盖 Linux x86-64、Windows x86-64、macOS arm64。Linux arm64、Windows arm64、macOS x86-64 只有构建和二进制检查。CI 共 7 项成功、4 项按策略跳过。[实现 27ffb56](https://github.com/msly/yavo/commit/27ffb56a2b0d8bd2cd32a5d94ebf1ad67e2a8cbc)、[CI 47334286248](https://github.com/msly/yavo/actions/runs/47334286248)、[交付证据](compiler/validation/buildtarget84-delivery-2026-12-04.json)。

六个产物来自同一 Linux CI 工作项的最终 stage2，导出 C 均为 1,329 字节且 SHA-256 相同。表中秒数包含该次驱动构建，作业内共享 Zig 缓存。Windows x86-64 的程序大小单列，PDB 另存。

| 目标 | 模式 | 格式 | 程序字节 | 构建秒数 |
| --- | --- | --- | ---: | ---: |
| `x86_64-linux-musl` | Release | ELF | 19,504 | 0.19 |
| `aarch64-linux-musl` | Release | ELF | 22,384 | 27.31 |
| `x86_64-windows-gnu` | Debug | PE32+ | 843,264 | 106.46 |
| `aarch64-windows-gnu` | Release | PE32+ | 18,944 | 28.75 |
| `x86_64-macos` | Release | Mach-O | 23,249 | 2.94 |
| `aarch64-macos` | Release | Mach-O | 52,776 | 3.06 |

最终本机 Core 87/87、辅助 13/13，C 与二进制固定点通过，Rust-free 种子 current。校准 948 通过、0 失败、3 跳过。622 份完整原稿的退出码、两个输出流和生成 C 与上一批一致，其中原稿接受 394/394，独立源码／模块图 224/224。公开 gcd 例通过显式 Linux 目标构建并输出 `6`，导出 C 共 1,242 字节。

**下一批** `runtarget85` 接通宿主匹配的 `run --target`。在源文件读取前拒绝异系统或异架构目标，保留 `--` 后的参数、进程流和退出码。[第 26 批提案](docs/buildtarget84-next-run.md)。

## 63. 阶段 B 第二十六批：指定宿主目标运行程序（2026-12-04）

`yavo run INPUT --target NAME -- ARG...` 使用与 build 相同的六个目标名。驱动完整解析选项，再用目标的 OS 和 CPU 与运行编译器的宿主匹配。匹配时向已安装的宿主 Zig 传递完整目标名并运行临时程序。异系统或异架构的目标在读源前退出 2，诊断给出可用的交叉构建命令。两个 JSON 选项、Debug/Release 以及程序参数分隔均可组合使用。[命令合同](selfhost/README.md#explicit-run-targets)。

| Native 作业 | 原六套 CLI | 显式运行目标 stage1 + stage2 | 七套通过 |
| --- | ---: | ---: | ---: |
| Linux x86-64 | 901 | 30 + 30 | 961 |
| macOS arm64 | 896 | 30 + 30 | 956 |
| Windows x86-64 | 848 | 29 + 29 | 906 |

每台机器的两个实际自举阶段各试六个目标名，匹配的一项编译并运行四文件程序，其余五项退出 2。真实两文件程序另外验证 Debug、Release、标准输入、Unicode 和空参数，以及子程序退出 7。三平台实际运行程序共 18 次，12 次按预期退出 0，6 次按预期退出 7。受控后端检查 Zig 的精确 argv、原始字节流、JSON 在后端运行前可读以及清理失败的返回状态。Windows 每阶段排除一条 POSIX 信号用例。CI 共 7 项成功、4 项按策略跳过。[实现 dd212ff](https://github.com/msly/yavo/commit/dd212ffbf529bb445736479f5a04731a951ee3a3) · [CI 47338508316](https://github.com/msly/yavo/actions/runs/47338508316) · [交付证据](compiler/validation/runtarget85-delivery-2026-12-04.json)。

八份旧清单的 383 个用例中，`buildtarget84/usage_run` 保留原命令和缺失的源文件。在 Linux x86-64 上匹配目标后尝试读源，退出 3。在其余两台宿主上先报告目标不匹配，退出 2。原有把 `--target` 放在分隔符后的用例继续逐个参数比对。[旧用例晋升记录](selfhost/tests/runtarget85/legacy-promotion.json)。

本机最终 Core 87/87、辅助检查 13/13，C 和二进制固定点通过。从已提交的 C 种子再独立重建，生成的 C 与种子逐字节一致，两代编译器二进制相同。用这个编译器显式运行 gcd 得到 `6`。子集校准 948 通过、0 失败、3 跳过。622 份原稿的退出码、两个输出流及生成 C 与上一批逐份一致，接受覆盖 394/394，独立源码／模块图 224/224。四模块 CSV 校验器用同一份文件与标准输入对照上批默认 run 和本批显式 run，五组的 stdout、stderr 和退出码全部相同。文件名 `--target` 原样到达应用，宽度错误、非法应用选项和空路径分别返回 1、2、3。

**下一批** 拟接源码外的三个日常入口 `help`、`--version` 和 `toolchain status`。验收覆盖当前命令清单、版本来源及真实宿主上的锁定 Zig 路径。[第 27 批提案](docs/runtarget85-next-cli.md)。

## 64. 阶段 B 第二十七批：帮助、版本和工具链状态（2026-12-04）

自举编译器新增三个不读源码的入口。`help`、`-h`、`--help` 在 stdout 列出驱动实际接受的命令和选项、六个目标名、`run --target` 必须与宿主匹配的规则、锁定 Zig 的位置、退出码，以及仍只在冻结参考里的命令（`fix`、`verify`、`allocations`、`toolchain install`）。`--version`、`-V` 输出一行 `yavo-selfhost (self-hosted compiler; zig 0.17.1; runtime 4b490ca18f81)`，末段是内嵌运行时头 SHA-256 的前 12 位。这一位由 `embed_runtime.py` 从仓库元数据生成，新增 `runtimeDigest()`。这五个入口不需要工具链、源码或 PATH，多余参数按用法错误退出 2。[命令合同](selfhost/README.md#help-version-and-toolchain-status)。

`toolchain`、`toolchain status` 直接调用 build/run 用的同一个 `backend()` 解析路径，所以规则完全一致：非空 `YAVO_CC` 退出 3，空值忽略；显式 `YAVO_HOME` 优先，空串退出 3、不回退到 `HOME`；成功时输出 `C toolchain: zig VERSION (PATH)`，PATH 就是 build/run 将要启动的字符串。状态只检查文件存在、不执行它；缺失时退出 3，给出路径和 Rust-free 安装命令 `python3 tools/seed/seed.py install-zig`。`toolchain install`、未知子命令和多余参数退出 2，不碰文件系统。原有 stderr 用法文本和全部旧命令形式不变，晋升 0。

新套件 `tools/ci/selfhost_cliinfo.py` 有 22 个冻结行（[合同](selfhost/tests/cliinfo86/CONTRACT.md)），在最小环境和空工作目录里对两个实际自举产物逐字节比对 stdout、stderr 和状态，并检查工作目录、临时根和新建 home 没有副作用。其中一行在默认 home 的报告路径放一个空的不可执行文件，status 报告存在，build 失败在同一路径上，证明两者解析一致。上一批编译器在这个套件上只过 1/22（就是行为未变的 build 行），新编译器 22/22。

本机：Core 87/87、辅助 13/13，C 与二进制固定点通过（stage2 C 2,740,043 B），种子更新、`seed.py check` current。cliinfo 正式 44/44（stage1 + stage2），子集校准 948/0/3。七套旧 CLI 在新产物上：driver 114、driverjson 122、driveremit 110、buildemit 100、buildtarget 83、runtarget 60，结构化诊断 196/196（Core 档 `--allow-core`）。622 份原稿新旧差分 0 回归、0 处拒绝变化，接受 394/394。

**CI。** [运行 47372009671](https://github.com/msly/yavo/actions/runs/47372009671)：Validation tier、三平台种子自举和三平台 Native 共 7 项成功，4 项按策略跳过；三个 Native 作业的 “Validate help, version and toolchain status” 步骤均成功。[实现 1eadcb5](https://github.com/msly/yavo/commit/1eadcb5)。

**阶段 C 回放。** 自第十批后首次重跑（`agent_replay.py`）：首编 **24/24**，公开 48/48、隐藏 288/288，均含分配检查。T06（`scope { spawn ... }`）在第十九批 threads78 之后已能编译并全对，此前 22/24 的唯一失败消失。

**磁盘。** 按用户决定清理了 `compiler/target` 里的历史批次证据（37G → 保留 `release/`、`debug/`、`ci/selfhost`），服务器空闲从 1.6G 回到 38G。各批交付证据 JSON 仍在 `compiler/validation/`。

**下一批** 拟接 `verify`，之后 `fix`，`allocations` 与 codegen.yv 拆分（独立检查遍）一起评估。这三个补齐后 stage0 才能退出对照裁判。[第 28 批提案](docs/cliinfo86-next-verify.md)。

## 65. 阶段 B 第二十八批：bootstrap 不再经过 Rust，`process.runWith`（2026-12-05）

第 28 批原计划是 `verify`，但它要捕获子进程输出、设期限、重定向 stdin、清理环境，现有自举标准库都没有；而 bootstrap 仍用冻结 stage0 编译 stage1，编译器源码不能用 stage0 不认识的接口。用户选择先去掉 bootstrap 对 Rust 的依赖（决定 34），`verify` 顺延到第 29 批。

**种子构建 stage1。** `selfhost/bootstrap.py` 先用锁定 Zig 编译已提交的 C 种子，由种子编译器 emit-c 当前源码得到 stage1，lexer 单元同样由种子编译器构建；回执新增 `inputs.seed`、`inputs.seed_compiler` 和检查项 `seed_compiler`，种子文件纳入运行期间不变的绑定。编译器产出链里不再运行 Rust；stage0 仍在 Native 作业里构建，只作 `tests/cases.json` 与示例应用的参考裁判。规则随之变成：编译器源码要用一项新能力，已提交的种子必须已经实现它。运行时头变化让旧种子编不过时，用 `bootstrap.py --seed-compiler PATH` 或 `seed.py --from-compiler PATH` 起步（本批更新种子时就是这样做的）。

**`process.runWith`。** 自举标准库第一个 stage0 没有的接口（[合同](docs/stdlib_contract.md) 第 10 节）：`process.runWith(program, args, env, stdinPath, stdoutPath, stderrPath, timeoutMs) -> process.Exit ! process.Error`。env 是完整环境，不继承父进程；三个流都是文件路径，空串为空设备，stdout/stderr 同一路径共用一个文件；子进程是自己的进程组组长（POSIX）或独占 job（Windows），期限到达和调用返回时都会终止组内剩余进程。`process.Exit` 是只读 Copy 值（`code`、`signal`、`timedOut`、`elapsedMs`），只在源码出现 `process.runWith`/`process.Exit` 时才生成布局，其余程序的生成 C 逐字节不变。运行时 `yv_process_run_with` 在三平台实现（POSIX：fork/execve、进程组、错误管道、轮询期限；Windows：显式句柄继承列表、UTF-16 环境块、job object），`process.run` 与它共用文件作用域的 spawn 锁。

**验收。** 新套件 `tools/ci/selfhost_process.py`（[合同](selfhost/tests/process87/CONTRACT.md)）：Yavo 父程序由两个自举产物分别在 Debug/Release、开分配检查下构建，C 子探针由锁定 Zig 构建；17 个场景（Windows 15 个）逐字节比对 stdout、要求 stderr 为空并固定遗留文件，7 个编译期拒绝固定首条诊断，两个产物对父程序生成相同 C。上一批编译器连 `process.Exit` 都解析不了，直接失败。进程组场景先确认不经 `runWith` 时孙进程会留下标记，经过时不会。

本机：Core 87/87、辅助 14/14（新增 `seed_compiler`），C 与二进制固定点（stage2 C 2,770,432 B）；种子更新、`seed.py check` current，`build --require-current` 不经 Rust 重建出与 `build/seed/yavo` 相同的二进制。process87 正式 82/82，cliinfo 44/44，子集校准 948/0/3，旧 CLI 套件 driver 114、driverjson 122、driveremit 110、buildemit 100、buildtarget 83、runtarget 60，结构化诊断 196/196（Core 档）。stage0 用新运行时头重编后，Rust `subset_features` 26 项与四组借用回归 9+6+6+6 通过。622 份原稿新旧差分 0 回归、0 处拒绝变化、生成 C 不变，接受 394/394。阶段 C 回放 首编 24/24，公开 48/48、隐藏 288/288。

**CI。** [运行 47468458061](https://github.com/msly/yavo/actions/runs/47468458061)：Validation tier、三平台种子自举、三平台 Native 共 7 项成功，4 项按策略跳过；三个 Native 作业的 “Validate process.runWith” 均成功，这也是 Windows（job object、UTF-16 环境块、句柄继承列表）和 macOS 实现第一次实际运行。[实现 fbcb33d](https://github.com/msly/yavo/commit/fbcb33d)。

**下一批** `verify`：本批的进程接口之外，再补读取文件字节、单层建目录、原子重命名、当前可执行文件路径四个小接口，然后在自举驱动里实现 front_end/toolchain/build/tests/audit 以及可选的 sanitizers 与 reproducibility。[第 29 批提案](docs/process87-next-verify.md)。


## 66. 阶段 B 第 29 批：自举 verify（2026-12-05）

第一步提交 `6d1bf91` 在既有种子能编译的 Yavo 源码中实现文件字节读写、单层建目录、原子重命名和当前可执行文件路径，再更新 C 种子。输入和期望输出允许任意字节，额外的 `fs.writeBytes` 用于原样保存和恢复这些快照。第二步才在编译器源码调用新接口，并再次更新种子。

`verify` 实际运行锁定 Zig 的版本探针，记录前端、构建、执行、两组 sanitizer 与可复现性证据。每次验证独占报告目录，预期输出在运行程序前读入。必需检查失败或超时返回 1，尚缺审计证据时返回 5。[命令契约](selfhost/README.md#verify)

本机回归入口为 `python3 selfhost/bootstrap.py --tier core` 与 `python3 tools/ci/selfhost_verify.py --bootstrap-output compiler/target/ci/selfhost`。流程验证 stage1 和 stage2 两个实际产物。Linux 的 `tools/ci/selfhost_verify_sanitizers.py` 另用受控后端区分“接受参数”与“探针确实检出缺陷”。阶段 B 后续按路线为诊断加入可应用的修改，再迁移 `fix`。

更新种子时发现并复现了一项并发问题。早期脚本从已复制的源码构建，却在结束时重新读取工作树写源文件摘要。现在种子清单绑定实际编译快照；若构建途中源码或运行时发生变化，更新退出 1 并保留原种子。

第 29 批原生 CI 已完成。Linux x86-64、macOS arm64、Windows x86-64 的 stage1 和 stage2 各通过 15 组 `verify`，合计 90/90。三个种子自举作业均成功。[CI 47479437780](https://github.com/msly/yavo/actions/runs/47479437780)

## 67. 阶段 B 第 30 批：自举 fix（2026-12-05）

`fix` 使用同一自举编译器的独立进程复查每份候选，自动修改须整组通过，正式写回前再检查一次最终字节。补丁坐标相对原始 UTF-8 字节；预览和实际结果各有独立哈希。多文件输入返回 U0001。实现先把文件身份快照与受保护替换加入种子，再从该种子构建命令。[命令合同](selfhost/README.md#fix)

`python3 tools/ci/selfhost_fix.py --bootstrap-output compiler/target/ci/selfhost` 对 stage1 和 stage2 逐一复算补丁地址、独立重放候选、核对文件字节和析构顺序，并检查同一份快照的两个写入者只有一个提交成功。后续的 `allocations` 需要处理直接调用、动态分派和析构的分配效应。[迁移路线](docs/cliinfo86-next-verify.md)

Linux 的冻结参考对照覆盖 622 份原稿，其中 394 份可编译、228 份原先就被拒绝。逐文件的退出码、报告 schema、自动和候选补丁地址及预览 SHA 全部相同；13 份有自动修改。自举检查器保留首个硬错误。原先被拒绝的 228 份输入中，201 份的诊断文字或数量不同，102 份的诊断代码或起始偏移不同，14 份的 `blocked_automatic` 标记不同。这 14 份均未生成可应用补丁。


三平台原生 CI 共 7 个作业成功、4 个按策略跳过。Linux x86-64 和 macOS arm64 的两个编译器阶段各通过 29 组，Windows x86-64 各通过 28 组，合计 172/172。每个编译器阶段另验文件快照保护。首轮 CI 的诊断历史测试仍预期三层变更，补入本批 6 条冻结警告后，`9d77c68` 全部通过。[CI 47481628706](https://github.com/msly/yavo/actions/runs/47481628706) · [两批原生作业与本批 Linux 验收记录](compiler/validation/fix89-delivery-2026-12-05.json)

## 68. 阶段 B 第 31 批：自举 allocations（2026-12-05）

`yavo allocations 函数名 --file main.yv --json` 在类型检查期间记录调用、内建操作和可能执行的清理。每个函数分别累积“可能分配”和“存在未知效应”，沿调用边传播到不动点。报告列出实参求值、被调方、可达函数和源码位置。泛型模板保留未知，已实例化的函数按具体类型查询。多模块报告绑定检查时的文件字节、项目哈希和逐文件位置。[命令合同](selfhost/README.md#allocations)

构建链继续采用已提交的 C 种子和锁定 Zig。验证脚本在 stage1、stage2 上分别查询递归、动态分派、部分构造的清理、保存的比较器、线程和模块图。冻结 stage0 仍用于共享用例的独立对照，`verify` 的审计项继续报告 `not_run`。[验收入口](tools/ci/selfhost_allocations.py)

Linux 从已提交种子冷启动，复现了 3,635,717 字节的 C 和同一个发布二进制。Core 87/87、辅助 14/14。与第 30 批比较，622 份原稿的接受、拒绝、诊断和生成 C 均无变化。阶段 C 的 24 份首稿全数首编通过，公开用例 48/48、隐藏用例 288/288。

与冻结 Rust 对照，551 个原稿函数的分配状态和未知标记全部一致。扩大到自举测试集，双方均接受的 1,987 个查询的状态、未知标记及具名可达目标一致。另有 25 个文件中的 40 个查询在第 30、31 批均受已有 `U0001` 限制。551 个原稿函数中，506 个的操作种类、标签及各自出现次数也一致。其余 45 个涉及隐式控制转移、适配操作或清理临时值。函数编号和自动生成的闭包名由各编译器分配。比较嵌套回调可用其调用处的源码位置。

提交 `81d957e` 的三平台原生 CI 完成，7 个作业成功、4 个按策略跳过。Linux x86-64、Windows x86-64、macOS arm64 各用 stage1 和 stage2 实跑 37 组分配查询，合计 222/222。三个平台均从 C 种子独立重建了编译器。[CI 47486195046](https://github.com/msly/yavo/actions/runs/47486195046) · [本批验收记录](compiler/validation/allocations90-delivery-2026-12-05.json)

## 69. 阶段 B 第 32 批：日常 Core 独立于 Rust（2026-12-05）

`python3 selfhost/bootstrap.py --tier core` 由 C 种子和锁定 Zig 构建编译器，直接读取用例预期。拒绝用例核对首个诊断码及已固定的位置和文字，运行用例逐字节核对输出和退出状态，panic 用例核对类别和退出码。stage1、stage2 还需通过同一批前端检查并生成逐字节相同的 C。后续用 `tools/ci/subset_core.py` 检查真实 stage2 在冻结原稿及正例上的行为。[本机命令](selfhost/README.md#build-and-validate)

独立的三平台 Rust 差分作业使用 `--stage0 PATH` 检查同一批用例，保留原稿双编译器对照、子集分析器校准和两项已知 C 后端差异的复现。里程碑 Full 仍运行冻结 Rust 参考和完整清单。

在 2,222 条用例中，30 条旧拒绝用例补入双方一致的首个诊断码，其中 17 条也固定了同一行列。另有 3 条历史“不支持”用例在此前编译器上已经能运行，分别覆盖整数键 Map 遍历、独立词法块和导入 `std/sync`。保留原始源码和用例 ID，期望输出经冻结 Rust 和上批自举编译器的 Debug、Release 四种产物确认。

Linux 用锁定 Zig 从 C 种子冷启动成功。默认 Core 通过 114/114 条用例和 14/14 项辅助检查，835 条命令记录中未调用参考编译器。最终 stage2 在 622 份冻结原稿上重现 394 份接受、228 份拒绝；954 条正例（含 3 条由源码前缀组装的用例）全部通过前端检查。

首轮三平台 CI 中，macOS 的 stage1 通过全部 29 组 `fix`，stage2 在第 7 组 `function-local-fresh-name` 的 dry run 启动子检查器时退出 4。原诊断丢弃了系统错误码。在 Linux 分别限制文件描述符和进程数，均能复现同一旧错误文本；首轮 macOS 的实际系统错误无从追溯。后续提交让 `fix` 保留 `process.Error` 的载荷，并用受限子进程检查实际 `EMFILE`、退出码及源文件字节。[首轮失败步骤](https://github.com/msly/yavo/actions/runs/47514286884/job/145656289391)

修订后的 Linux stage2 对 2,222 条夹具逐一验收。881 个普通程序和 73 个 panic 程序的 Debug、Release 均独立编译执行，共 1,908/1,908。1,268 个拒绝或暂不支持的输入逐一通过诊断检查，向缺失目标和已有目标分别请求 `emit-c` 时，均保持对应文件状态。12 套下游验收共 1,075/1,075。修正前后对 622 份原稿的 C 导出逐份比对，394 份获接受的原稿生成完全相同的 C，另 228 份的退出码和诊断字节也一致。

提交 `551e11a` 的三平台 CI 完成，10 个作业成功、4 个按策略跳过。Linux x86-64、Windows x86-64 和 macOS arm64 的无 Rust Native Core 与独立 Rust 差分作业各通过 114/114 条用例、14/14 项辅助检查，六份用例选择摘要一致。三平台分别验证 622 份原稿和 954 条正例。修正版 `fix` 在 Linux、macOS 各通过 60/60，在 Windows 通过 56/56；六个编译器阶段的源文件替换保护均通过。[最终 CI](https://github.com/msly/yavo/actions/runs/47515939853) · [逐平台验收与首轮记录](compiler/validation/core91-delivery-2026-12-05.json)

## 70. 阶段 B 第 33 批里程碑 Full（2026-12-07）

本批为切换 C 种子、原生 CLI 和日常 Core 后的第一次实时 Rust 对照 Full。此前最近一次是 11 月 30 日的第 55 批，各平台 1,245/1,245 条。[上次 Full](https://github.com/msly/yavo/actions/runs/46408092382)

| 提交 | 验收 | 实际结果 |
| --- | --- | --- |
| `a2949da` | [Full](https://github.com/msly/yavo/actions/runs/47738371414) | 后续提交替代了首次运行。本机复现两个历史检查器仍引用已删除的诊断位置匹配器，现统一使用 bootstrap 的首个诊断判定。 |
| `c04ce8c` | [Full](https://github.com/msly/yavo/actions/runs/47739094713) | Linux 的两份 `io.readLine` 原稿仍登记为不支持。原稿和标准输入输出经 Rust、第 32 批和本批编译器的 Debug/Release 共 12 次运行验证，改为可执行用例。同时将既有 ASan/UBSan 设置链接到测试编译器，使干净环境下的修复子检查器也能生成六条冻结的 `W0001` 与补丁。 |
| `b71332c` | [Full](https://github.com/msly/yavo/actions/runs/47742323499) | 三平台通过，10 作业成功、2 项按策略跳过，9/9 份归档核验通过。 |
| `74b2a51` | [恢复 Core](https://github.com/msly/yavo/actions/runs/47755750716/job/146418730729) | macOS 的 stage1 通过全部 30 项 `fix`，同一二进制作为 stage2 在第 21 项 `owned-field-choices` 的 apply 遇到 `EPERM`，预期退出 1、实际退出 4。三台独立 Rust 作业及 Linux 原生作业通过，Windows 原生作业被后续提交替代。 |
| `528c9fd` | [修订后 Full](https://github.com/msly/yavo/actions/runs/47757786664) | 三平台再次通过，10 作业成功、2 项按策略跳过。9/9 份归档均复核到成员，含 225,300 个 ZIP 成员和 96,583 个内层 TAR 成员。 |
| `a6c550d` | [恢复普通 Core](https://github.com/msly/yavo/actions/runs/47779505987) | Linux、Windows、macOS 的无 Rust 原生验收各通过 88/88 条用例、14/14 项辅助检查。三台独立 Rust 差分逐平台与原生结果一致，10 作业成功、4 项按策略跳过。 |

macOS 的失败回执记录了系统错误码。对同一原稿模拟父子并发设组，旧版逐字复现错误。仅由子进程设组后，报告三个预期的修复候选，源文件字节保持完整。POSIX 父进程会先读启动管道，子进程在 exec 前完成设组，启动失败会将 errno 传回。本批删除父进程重复的 `setpgid`，保留真正设组失败与超时清理。该次 macOS 日志没有记录具体系统调用。用修订后的 C 种子和锁定 Zig 冷启动，在 622 份原稿上逐字节比较，新旧编译器的退出码和两路输出全部相同，394 份被接受原稿的生成 C 也全部相同。[源码修订](https://github.com/msly/yavo/commit/528c9fdcb952f89816d4efed42df5f5dbb82681c) · [Darwin 并发设组的独立复现](https://www.mail-archive.com/bug-bash%40gnu.org/msg36424.html)

修订后 Full 的 Linux x86-64、Windows x86-64、macOS arm64 各通过 2,222/2,222 条用例和 21/21 项辅助检查，stage2、stage3 的 C 和二进制逐字节一致。每个平台实跑 954 个用例的 Rust 参考与自举产物，各分 Debug 和 Release，共 3,816 次。另有 1,268 项拒绝或暂不支持的输入逐项核对诊断和输出文件保护。622 份原稿均为 394 接受、228 拒绝，子集校准为 951 通过、0 失败、3 跳过。

Linux 的独立 GCC ASan/UBSan 通过 955/955 个程序（含 lexer），插桩编译器通过 2,222 项检查、954 项 C 导出、8 项压力用例和自编译固定点。Linux 与 macOS 的原生进程组探针均观察到父端 0 次、子端 1 次设组，正常目标 PID 等于 PGID。内核拒绝时为 EPERM，目标未执行。

决定 35 将退役顺序确定为原生 Full 改用冻结预期、实时 Rust 差分改为手动、归档历史 Rust 实现。下一批优先解决入门指南 `rhs_borrow` 的诊断差异。两份 Core 目标合同仍读 Rust 源文件哈希，须在归档前迁到历史快照。`verify` 的源码和依赖审计仍报告 `not_run`。[迁移清单](docs/full92-stage0-retirement.md) · [逐平台回执与修订历史](compiler/validation/full92-delivery-2026-12-07.json)

## 71. 阶段 B 第 34 批：下标赋值借用与入门指南（2026-12-08）

计算 `views[index(&text)] = text.trim()` 时，右侧产生的视图在下标求值期间仍借用 `text`。自举编译器此前过早将这项借用记入 `views`，因而把冲突归为接收者预留。现在等下标检查通过才登记元素的借用，指南首错从 `8:17 E0403` 改为与 Rust 一致的 `8:18 E0102`。下标直接修改已预留容器时仍报 `E0403`。向切片元素写入向量或已存在的切片时，元素继续保留对原所有者的借用。

| 本批检查 | 结果 |
| --- | --- |
| 新增语义用例 | 19/19，上批种子 9/19。6 个程序通过 Debug、Release 共 12 次运行，13 项拒绝各检查不创建新 C 文件和保全已有 C 文件，共 26/26。6 个右值借用冲突与参考实现的首码和起始位置一致。 |
| 既有用例与原稿 | 2,222 项中，954 项新旧导出 C 逐字节相同，1,268 项退出码及两路诊断输出相同。622 份原稿的 JSON 检查退出码及两路输出逐字节相同，其中 394 份的 C 也逐字节相同。当前全清单前端分类 2,241/2,241。 |
| 入门指南 | 保留原来的指南和 12 项预期。Native Core 与 Full 新增 stage1、stage2 双阶段验收，分别记录实际产物及输入输出。 |
| 构建、运行目标合同 | 在不检出 `compiler/src` 的原生 Core 中校验全部行为夹具。独立参考作业从两次原始提交读取 3 条源文件记录。分别篡改两份冻结清单和两份行为清单，4 次校验均拒绝。 |

本批纠正的是下标求值期间的借用。另有 4 个非该情形的控制用例，两种编译器的首码相同，列号仍有差异。两项接收者预留诊断分别指向 `&` 和变量，两项赋值后修改所有者的诊断分别指向方法和接收者。逐例位置见[交付索引](compiler/validation/rhs93-delivery-2026-12-08.json)。

首轮独立 Rust 作业的 `batch58` 校准在三个新正例上失败。冻结能力模型对两份源码中的三个向量切片位置报告 `sequence_slices`，对另一份源码的 `join` 调用报告 `extra_methods`。修订 `0a8ad7a` 按三份源码 SHA-256 核对这四个旧模型标记的位置、类型和数量，自举编译器必须接受源码。其余 957 行保持原判据，其中 3 行为既有源码前缀拼接跳过项。[首轮 Linux 回执作业](https://github.com/msly/yavo/actions/runs/47861067607/job/146775222063)

校准修订提交的三个原生作业、三个实时差分作业、Linux 和 Windows 种子作业均通过。macOS 独立种子作业因托管容量未获分配，运行了 0 步。当前凭据无法单独重跑该作业。提交 `bc1be7f` 将两份冻结合同的联动篡改负对照加入常规 Core，通过正常推送重新验收。[未获分配的作业](https://github.com/msly/yavo/actions/runs/47862680569/job/146781408887)

最终 Linux x86-64、Windows x86-64、macOS arm64 原生 Core 和独立 Rust 作业各通过 107/107、辅助 14/14。三台原生作业的前后快照均确认缺少 Rust 工具、stage0 二进制和源码目录；两代编译器分别通过指南 12/12。三台独立 Rust 作业各通过能力校准 957 项、失败 0 项、沿用 3 项跳过。9/9 份归档与 SHA-256 已核对，10 个作业成功，4 项按策略跳过。[三平台 CI](https://github.com/msly/yavo/actions/runs/47870641925) · [按平台的验收记录](compiler/validation/rhs93-delivery-2026-12-08.json)

按决定 35，下一批将原生 Full 的完整语义夹具接到冻结预期，覆盖 960 个可执行用例和 1,281 个拒绝或暂不支持用例。实时 Full、独立 Rust 差分和主线 `compiler/src` 仍保留。[迁移顺序](docs/full92-stage0-retirement.md)

## 72. 阶段 B 第 35 批的完整冻结语义验收（2026-12-08）

`bootstrap.py --tier full-fixtures` 从已提交的 C 种子构建编译器，用清单中的冻结预期逐条判定。Yavo 编译器源码、运行时、种子和语义清单沿用第 34 批。上批入口在同样缺少 stage0 的检出中无法运行完整清单。新回执复核 2,241 项的身份、顺序、输入、两代编译器、原始命令和产物。187 份非入口 Yavo 源文件以及三个组合输入参与身份校验。下游拒收了只跑完 925 条的中间回执。从完整回执派生的九个反例也全部被拒，包括遗漏 Release、对调编译阶段、破坏已有输出或改写导入模块。[回执读取器](tools/ci/full_fixture_receipt.py) · [复跑命令](docs/validation-tiers.md)

| 验收范围 | 实际结果 |
| --- | --- |
| 三平台完整语义 | 各 2,241/2,241。887 个正常和 73 个 panic 程序各对比三份生成 C，Debug 和 Release 实跑共 1,920 次。1,281 个编译期拒绝或暂不支持用例各在两代编译器实测两种输出文件状态，共 5,124 次。 |
| 自举与指南 | 三平台 stage2 与 stage3 的 C 和二进制各自逐字节一致。验收前后均找不到 Rust 工具、stage0 二进制及源码目录。各平台使用这份完整语义回执运行指南，两代编译器各通过 12/12。 |
| 本机 Linux 的 GCC ASan/UBSan | 960 个候选程序和 lexer 单测共 961/961。插桩后的 stage2 检查 2,241 条输入，导出 960 份 C，通过 8 项压力用例及自编译固定点。 |
| 三平台常规 Core 与 Rust 差分 | 各平台两路均 88/88，622 份原稿分类一致。三个独立 Rust 作业的能力校准各为 957 通过、0 失败、3 跳过。 |

提交 `c12ee9c` 的 CI 有 10 项成功、4 项按策略跳过。12 份归档共核对 179,958 个外层 ZIP 成员和 40,764 个内层 TAR 成员。三份完整语义归档保留了原始命令、两路输出、生成的 C、可执行文件和检验输出保全的哨兵文件。[三平台 CI](https://github.com/msly/yavo/actions/runs/47977131953) · [按平台的回执与归档 SHA-256](compiler/validation/fullfixtures94-delivery-2026-12-08.json)

按决定 35，下一批将七个自举应用接到冻结输入输出，保留各自的编译阶段、构建模式、独立重建和退出清理检查。独立应用、P0、标准错误和 SHA-256 的实时参考依赖列在[退役清单](docs/full92-stage0-retirement.md)。

## 73. 阶段 B 第 36 批的七个冻结自举应用（2026-12-08）

应用入口先复验全部 2,241 条语义用例和两代编译器，再复用原有应用规范与平台清单。上批七个应用在缺少 stage0 时全部失败。本批在 Linux、Windows、macOS 三个无 Rust 的检出中都能独立运行。[命令与归档说明](docs/validation-tiers.md)

| 应用 | 编译阶段 | Linux、macOS 各自适用 / 场景数 | Windows 适用 / 场景数 | 实跑次数（每个 POSIX 平台 / Windows） |
| --- | --- | ---: | ---: | ---: |
| `test-summary` | stage1 | 71 / 72 | 71 / 72 | 142 / 142 |
| `unit-conversion` | stage2 | 20 / 20 | 20 / 20 | 40 / 40 |
| `text-diff` | stage2 | 35 / 35 | 35 / 35 | 70 / 70 |
| `sliding-median` | stage2 | 28 / 28 | 28 / 28 | 56 / 56 |
| `atomic-ledger` | stage2 | 32 / 32 | 32 / 32 | 64 / 64 |
| `csv-check` | stage2 | 138 / 139 | 137 / 139 | 414 / 411 |
| `dep-index` | stage2 | 112 / 113 | 107 / 113 | 336 / 321 |

每个适用场景运行 Debug 和 Release。`csv-check`、`dep-index` 各多跑一份带退出清理检查的 Release，并从两个独立目录和空缓存重建 Release，核对两份生成 C 及二进制。清理正负对照另外运行。对于规格只约束错误码、路径等字段的三个应用，验收再逐例检查整段 stderr 的 SHA-256，取自上次实时 Full 的三平台实测。只提供普通 Core 回执、漏跑 Release、替换产物或修改文件后维持相同退出码的反例均被拒收。[独立回执复验](tools/ci/full_application_receipt.py)

首轮的 macOS 常规 Core 在等待托管机器 15 分钟后被取消，执行步骤为 0。同时复核 CI 选例规则，发现 76 份已绑定文件中有 13 份单独改动时不会触发应用验收，其中包括 6 份 Markdown 规格。修订 `da08664` 补全触发规则，并逐项验证所有绑定文件。[首轮未获分配的作业](https://github.com/msly/yavo/actions/runs/48031299892/job/147356944828)

第二轮在 Linux 和 Windows 通过，三个 macOS 作业均因机器容量取消，实际执行步骤为零。提交 `eeafcc0` 将同一轮的三个 macOS 15 arm64 作业排队。最终三个作业分别获分配独立机器并依次完成。[第二轮 CI](https://github.com/msly/yavo/actions/runs/48037298911)

验收提交 `eeafcc0` 在三平台通过 2,241/2,241 条完整语义、14/14 项辅助检查及上述七项应用。原生 Core 和独立 Rust 作业各为 88/88。独立 Linux 检出另对应用实现提交 `83fcb5d` 运行旧版实时比较路径，436 个适用场景共 2,244 次应用执行全部通过。CI 共 10 项成功、4 项按策略跳过。15 份归档共复核 193,911 个外层 ZIP 成员、40,764 个内层 TAR 成员。[三平台 CI](https://github.com/msly/yavo/actions/runs/48045750244) · [交付记录及原始归档 SHA-256](compiler/validation/fullapps95-delivery-2026-12-08.json)

下一批先迁移独立 `test-summary` 交付门。独立 CSV 和依赖索引门要求在同一目录观测三次缓存结果，本批用实际 stage2 对 CSV 的预检记录了现有输出保护的影响。[剩余工作与预检](docs/full92-stage0-retirement.md)

## 74. 阶段 B 第 44 批 full103：正式产品 Full 已切换至无 Rust（2026-12-10）

实施提交 `415faae8a563affb0be0e222987b5d691c2e36bd` 的 [CI 48527428018](https://github.com/msly/yavo/actions/runs/48527428018) 已完成：**13项成功，1项策略跳过**，无失败、取消或意外跳过。唯一跳过为未触发的隔离性能资格。本批不改变语言、运行时、种子和冻结语义原稿；实施后的交付提交只增加文档、审计记录及复核脚本。[正式交付索引](compiler/validation/full103-delivery-2026-12-10.json) · [官方完整元数据](compiler/validation/full103-ci-metadata-2026-12-10.json)

| 平台 | Native Core | Source-free Full | Rust reference | 完整语义 / 辅助检查 |
| --- | --- | --- | --- | --- |
| Linux x86_64 | 通过 | 通过 | 通过 | 2241/2241、14/14 |
| Windows x86_64 | 通过 | 通过 | 通过 | 2241/2241、14/14 |
| macOS arm64 | 通过 | 通过 | 通过 | 2241/2241、14/14 |

Source-free Full 共用一份完整冻结 bootstrap，执行七应用、三个独立CLI、五组原稿、两个析构时点观察器、十二个普通CLI、SHA-256、标准错误和缓存门。每平台复核4482次前端检查、2880份C、5124次拒绝输出保护和1920次Debug/Release执行；C与二进制固定点通过。产品检出在前后检查中均无 `compiler/src`、Rust stage0二进制或PATH可见Rust工具。同提交Core独立运行，显式附加Core仍标记core-only，不代替Full。

Linux正式GCC资格完成系统15项及三控制、生成程序961项及三控制，实际编译器2241检查、960导出、8压力、186诊断和C固定点；两份插桩归档独立重放与最终环境证明通过。CSV/依赖索引完整独立交付在三平台通过，原生执行合计2232次、Linux双前端插桩500次。第41批缓存与Windows Debug PDB资格也已收齐。[当前Linux插桩载荷核验](compiler/validation/full103-linux-sanitizer-archive-2026-12-10.json) · [本机全量GCC记录](compiler/validation/full103-local-sourcefree-2026-12-10.json)

第42/43批旧累计CI48311435399保留失败结论。其实际插桩生产已完成，独立reader错误地要求诊断执行原编译器路径；本批改为验证真实副本路径、字节身份及186条命令/冻结输出。冻结Agent实验包按原94项SHA重建，原检查器从历史字节归档恢复；原manifest和哈希不变，没有启动受试者。[旧CI原始状态](compiler/validation/full103-prior-ci-2026-12-10.json) · [旧插桩归档诊断](compiler/validation/system102-archive-audit-2026-12-10.json) · [73项合同预验收](compiler/validation/full103-preflight-2026-12-10.json)

官方37份归档的元数据与实际下载的载荷审计范围在交付索引分列。本批实际下载7份ZIP、2965538146字节，官方SHA/大小/CRC匹配；三平台Full合计核对53289份原始命令，Linux插桩另3464份。完整语义、九个CLI包、原稿/析构观察器按原始输入和实际字节判定；verify/fix/allocations为摘要证据，已删除的process临时日志、历史inode/时序和外部Zig本体保留为未重验。实际读器版本与固定源码依赖已[归档](compiler/validation/full103-audit-tools/README.md)。第41批缓存ZIP、旧独立数据CLI专项及缺档边界另存原始记录。[缓存审计](compiler/validation/cache100-archive-audit-2026-12-10.json) · [独立数据审计](compiler/validation/data101-archive-audit-2026-12-10.json)

完整Cargo Debug/Release和实时Full仍在独立Rust reference中自动执行，Rust源码仍在主线；历史 `bootstrap.py --tier full` 仍是参考入口。下一批先迁移运行时并发I/O、故障写入和Arena专门判据，再补齐原始复杂工作负载的跨目标矩阵及执行器协议。必要产品覆盖闭环后再将实时差分手动化并归档Rust工程。[具体覆盖清单](docs/full103-reference-coverage.md) · [六目标逐项映射](docs/full103-target-coverage.md)
