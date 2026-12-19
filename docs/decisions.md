# Yavo v0.5：缺口关闭决议与交付说明

## 结果

基于本轮上传的 v0.4《规划》《语义表》《速查卡》和 76 项测试，形成 v0.5 冻结候选。原始文件未覆盖；本版改动均可在 patches 中查看。README 与语义表的清单合并后有 11 个不同事项；其中“线程临时切片”已在 v0.4 速查卡改正，是 README 的过时记录，本轮主要补回归测试。

新增 53 项测试，共 129 项；清单/路径/诊断行/夹具/期望文件已做结构校验。没有 Yavo 编译器，因此所有 Yavo 解析、check、fix 和运行均为 not_run；本版是实现依据，不是已经实现或证明安全的语言。

## 一、两份清单逐项决定

| 项 | v0.5 决定 | 定位与测试 |
| --- | --- | --- |
| 1 标量借用写入 | 用 `*p = v` / `*p += v`；`p = q` 只重新绑定引用。`inout` 形参是位置别名，无需额外解引用 | A6/A7；T-G01—T-G04 |
| 2 可选模式 | `some(x)` / `none`，显式构造 some；`match take(&opt)` 消费，直接 match 已有位置只借用 | C5/C7；T-G05—T-G07 |
| 3 Vec 到切片 | 允许在只读切片形参位置自动 `Vec[T] → []T`，不分配、不复制元素；来源跟底层数据，不跟临时描述符槽位 | O6、白名单；T-G08/T-G09 |
| 4 用户析构 | `struct X: Drop` + `fn drop(inout self)`；先用户 drop，再字段声明逆序清理。禁止手调 drop、整体替换 self；有 Drop 不 Copy | V10/V11；T-G10—T-G13、T-GR2 |
| 5 并发库 | 固定 Mutex/Guard/Channel/SendError/Join 的所有权、来源、关闭、失败和线程能力契约 | 库契约第 7 节；T-GP1—T-GP7 |
| 6 库细节 | remove 返回拥有的 ?V；update 消费键且回调恰好一次，限不带借用的 Copy 值；i64.min/max；Ordering.Less/Equal/Greater；fs.Error.Utf8(offset) | 库契约第 1/3/4/5 节；T-G25/T-G26、T-GR3/T-GR4/T-GR10 |
| 7 临时切片线程参数 | `spawn f(v[a..b])` 可用，前提是 v 活过 scope；`spawn f(makeVec()[...])` 拒绝。删除旧清单误报 | P7；T-GP1/T-GP2；原 T-P3f 保留 |
| 8 Box/字段部分移动 | 对非 Copy 字段与 Box 内容一律禁止直接部分移动；用 take/replace/swap。仅完整拥有临时值的可选/结果/枚举/元组解包按 C5 允许 | C8；T-G14/T-G15；原 T-F2 补完整候选要求 |
| 9 常量可知失败 | 已定为有效表达式的失败仍在其执行路径 panic；可折叠为 panic，不可改成默认编译错误。字面量本身无法定型仍编译报错 | N1/N2；T-G22/T-G23、T-GR5/T-GR6/T-GR12 |
| 10 catch 不用错误 | `catch _` 合法，处理体开始前丢弃错误；`catch _e` 保留到处理体结束。自动修复不把 `_e` 改 `_` | V12；T-G16、T-GR1 |
| 11 fix 临时变量命名 | `vLen`；冲突取 `vLen2`、`vLen3`。未使用变量取 `_name`、`_name2`；不能捕获现有名字，重复运行幂等 | V13；T-GF2/T-GF3 |

## 二、同步关闭的规划问题

### 遍历的默认权限

固定为 `for x in xs` 只读，`for x in &xs` 可变，不因为 xs 被声明为 var 而自动借成可写。Map 的键始终只读。这个决定改变了 v0.4 的 A2，已同步修改语义表、速查卡和 T-C7/T-A4；if let/match 对已有位置的权限规则没有顺带改掉。

这样普通读循环可以调用集合的只读方法；需要写入的循环把排他性写在入口。新增 T-G17—T-G21 和 T-GR11。

### C 方言与支持策略

默认 C17，独立 Clang 下限 16、GCC 下限 12。发布仍使用完整且固定的 Zig 工具链；Apple Clang、Zig、SDK、CRT 按实际版本/内容锁和能力探针认证，不能仅凭名称推断。debug -O0、release -O2，关闭 fast-math 和浮点收缩；保持溢出检查和安全检查。默认参数及平台例外见 TOOLCHAIN-POLICY.json。

本轮只实际运行了 Linux x86-64 的 Clang 17、GCC 14.2，各 O0/O2，共四项 C17 能力探针，均通过；没有验证最低版本 16/12，也没有执行 Windows/macOS 探针。release_zig_lock 和 sdk_locks 保留 null，不能伪造下载哈希。

### 评测题量

设计流程固定：先用不参与正式评测的 60 道配对任务估计不一致率；正式独立任务数按功效公式、预实验上界和所选区间方法重新确认，规划起点不低于 400 道。默认例子 q=0.15 为假设而非测量。配对任务是统计单位，重复 seed 不膨胀独立样本数；开正式实验前锁定样本和分析规则。工具只给近似题量，不宣称实测功效。

## 三、测试与验证机制修正

- 129 项分布：check 76、fix 7、run 21、concurrency 21、report 4；P1 83、P2 21、P3 25。
- MANIFEST 不再只列“期望诊断码”，还带主诊断行、预期 stdout、panic、固定文件、候选、夹具及源码哈希。
- 原 T-F2 中 let Box 的 take 候选只有同时修改为合法可写位置才成立；borrow 候选也必须包含被调函数及调用处的完整修改。候选分别应用后重新 check，不能只返回三个好听的名字。
- 原 `sanitize: address, thread` 改为两个独立配置：`address+undefined; thread`。Linux Sanitizer 工件允许采用动态 libc 验证配置，但不能冒充 musl 静态发布工件。
- P-OOM 与 P-CAPACITY 分开；OOM 测试采用仅限测试运行器的可控故障注入，注入器未实现就 not_run，不能消耗宿主全部内存来测。
- 新增 run-allowed，仅用于规范允许“有效排列或指定比较器 panic”的测试；未知崩溃、超时和 Sanitizer 报错一律失败。
- package 校验器做过 8 项破坏性自检：重复 ID、过时行号、缺固定文件、夹具损坏、未知错误码、混用 Sanitizer、孤儿源文件、伪造执行通过；8 项均被拒绝。

## 四、没有沿用的无来源断言

旧规划中“当前 Rust stable 为 1.99.1”的时效性断言未带可核验发布证据。本轮没有把它写成新事实，也没有擅自换成另一个版本号；保留原 1.75 试点数据，正式对照改为开测前核验并锁定的 stable。历史 Gojo/性能数值仍作为用户提供的试点记录，不作为本轮复测结果。

## 五、交付与运行

```bash
python3 tools/check_package.py
python3 tools/selftest_package.py
python3 tools/probe_c_toolchains.py --compiler clang --compiler gcc
python3 tools/plan_evaluation.py
# 已有预实验数据时：
python3 tools/plan_evaluation.py --pilot-total 60 --pilot-discordant 9
```

前三个工具各自验证元数据、校验器、C 能力；它们都不是 Yavo 编译器。真正的验收仍须运行 yavo check/fix/build/test/verify。报告已经区分 passed/not_run，不能把结构自检的 passed 抄成语言测试通过。

P0 继续完成真实工具链锁和三平台最小链路；P1 使用本版语义和 check/fix 清单实现。不再把上述 11 项作为待定语法来回选择。实现若发现反例，新增编号和回归测试后做版本化修正，不声称本版穷尽所有未来缺陷。

## 六、2026-11-21 第三轮 agent 实验后的语言决定

依据：`experiments/coldstart-2026-11-21/README.md`（Yavo 组 8 次有效编译失败中，下列规则直接或间接造成 5 次）。用户同意按开发者建议执行；冻结测试包不改，被推翻的旧期望在 `compiler/tests/conformance_superseded.txt` 中逐条登记。

| 项 | 决定 | 定位 |
| --- | --- | --- |
| 12 两阶段借用 | 修改接收者（变量或其字段）的调用和下标赋值中，接收者在实参求值期间只被预留：实参可读，不可修改、移动，值不能在调用开始后仍指向它（E0403）。推翻 v0.5 的“不做两阶段借用”；T-V1、T-GF2 登记为 superseded | V2、V13；`errors_two_phase_defaults.yv` |
| 13 `String`/`str` 比较 | 比较运算符两侧可以分别是 `String` 和 `str`，按文本比较；不改变类型、泛型约束和 Map 键 | K1 |
| 14 字段默认值 | `field: T = 常量`，限数值、布尔、字节、无插值字符串字面量（`String` 字段）、`none`、`[]`、`[:]`；每次构造重新求得 | V6a |
| 15 栈溢出 | 新 panic 类别 P-STACK，行列 `0:0`，尽力写出缓冲输出；不运行用户代码的 `Box` 内容按工作列表释放，不随嵌套深度消耗栈 | V14；ERRORS.md 补记 |
| 16 下标赋值 | 规范 C2 早已允许，这次补齐实现：先求新值，再求下标与越界检查，再析构旧元素并写入 | C2、V5 |

## 七、2026-11-22 第四轮 agent 实验后的决定

依据：`experiments/coldstart-2026-11-21-r4/README.md`（Yavo 首编正确 8/11，剩余 3 个失败分别是非 Copy 元素读出即借用、`${` 未转义、元素上的修改方法）。用户授权由开发者决定。

| 项 | 决定 | 定位 |
| --- | --- | --- |
| 17 元素上的修改方法 | `v[i].push(x)`、`v[i].f.set(k, x)`、`v[i].moveBy(1)` 等：先定位元素（下标求值、越界检查）并可变借用，再求实参；实参不能再使用该容器（E0403，与 Rust 对 `v[i].push(v.len())` 的处理一致）。只读方法不受影响 | V2a；`run_index_methods.yv`、`errors_index_methods.yv` |
| 18 非 Copy 元素读出即借用 | 保持不变（`let t = v[i]` 是借用，不隐式复制）；只改诊断：E0102 增加 `.clone()` 提示，速查卡规则 7 写明 | 规则 7 |
| 19 `${` 转义 | 保持 `"\${"`；E0020 增加转义提示，速查卡把这条提到显眼位置 | 词法 |

## 八、2026-11-23 自举路线：先以引导子集证明固定点

依据：第二十六批之前，自举按“原样编译现有编译器源码”推进，每批只增加一项语言能力和一两个函数片段，按依赖估算到 stage2 还需要二三十批。用户选择先快速证明自举闭环。

| 项 | 决定 | 定位 |
| --- | --- | --- |
| 20 自举源码可以改写 | `selfhost/` 的编译器源码不再要求原样；源码改写为引导子集（bootstrap dialect），用 stage1 → stage2 → stage3 固定点证明闭环。原样编译完整源码不再是 SH-2 的退出条件 | docs/self-hosting.md |
| 21 引导子集的边界 | 只读默认参数加 `inout` 参数（实参写 `&变量` 或 `&变量.字段`）；`take(&place)` 限 String/Vec；表达式内文本切片 `s[a..b]`；`use std/{fs, os}`、`os.args()`、`os.exit`；`fs.readText`、`fs.writeNewText`、`String.fromUtf8` 只配 `catch _ { 不落空的块 }`。没有结果类型、optional、for、插值、模块、方法和泛型 | selfhost/README.md |
| 22 错误处理 | 编译器内部用“首个诊断即退出”代替结果传播：词法器把失败记录在返回结构中，解析、检查与代码生成直接写诊断并以 1 退出。原前端为对齐 stage0 而在循环重检中忽略的非 E0402 错误，现在直接报告；全部 335 个外部用例没有出现行为差异 | selfhost/support.yv、lexer.yv |
| 23 多文件 | 不实现模块；bootstrap.py 按固定顺序逐字节拼接 `COMPILER_PARTS`，拼接结果同时交给 stage0 和各阶段 Yavo 编译器。拼接只做串联，不改写任何字节 | selfhost/bootstrap.py |
| 24 接受范围以 stage0 为准 | 引导子集是 stage0 语言的严格子集：新增能力的拒绝码与 stage0 一致（如 inout 后续实参 E0102、`catch` 块可落空 E0601）；stage0 接受而子集不支持的写法报 U0001 | selfhost/tests |

原样组件与函数片段的历史用例保留：model.yv、diagnostic.yv 在改写前的字节冻结在 `selfhost/tests/prefixes/`，原有 prefix 工作负载继续以这些冻结文件为前缀运行。

## 九、2026-11-25 收敛每批验收流程

依据：第二十八至第三十二批中，每个实现提交之后都跟一个约 9 千行的证据提交（逐命令 base64 输出流、独立 oracle 包、CI 归档下载后重哈希数万文件的离线审计），证据量远超编译器代码本身的增量（selfhost 全部约 4,800 行）。用户在第八节选择的是“先快速证明”；用户授权本会话纠正偏差。

| 项 | 决定 | 定位 |
| --- | --- | --- |
| 25 每批验收的必需项 | ① `selfhost/tests/cases.json` 登记的用例，每个拒绝码/输出先用 stage0 实测；② 本机 `bootstrap.py` 全量通过（固定点、stage1/stage2 全用例一致、真实 lexer）；③ Rust Debug/Release 全量与冻结规格棘轮无退步；④ 推送后三平台 CI 成功，在 HANDOFF 记录 run 链接。四项都满足即可进入下一批 | HANDOFF 第 10 节 |
| 26 不再默认产出的材料 | 每批的独立 oracle 包、逐命令输出流存档、CI 归档下载后的离线重哈希审计、单独的“记录原生验收”文档提交。已有材料原样保留。只有出现可疑结果（平台差异、疑似 stage0 缺陷、固定点不稳定）时，才针对该问题留存最小复现与证据 | compiler/validation、selfhost/tests/evidence |
| 27 Rust 侧缺陷 | 仍按原则在 `compiler/` 独立修复并加 P0 回归，不降低自举目标或改冻结用例 | docs/self-hosting.md |

## 十、2026-11-25 编译器源码改为模块

依据：第三十三批 selfhost 支持了源模块，决定 23 的“驱动逐字节拼接”已无必要。

| 项 | 决定 | 定位 |
| --- | --- | --- |
| 28 编译器源码改为模块（取代决定 23） | 第三十三批 selfhost 实现源模块后，编译器自身改为以 `main.yv` 为入口的 `use` 多文件：跨文件调用写 `模块.函数(...)`，跨文件使用的项加 `pub`。bootstrap.py 只把这些文件原样复制到运行目录，并只交入口文件给各阶段编译器；lexer 单元以 `lexer_test.yv` 为入口。改写由脚本机械完成，除限定名、`pub`、`use` 行和 main.yv 中局部变量 `parser` 改名为 `state`（避免遮蔽模块名）外不改代码 | selfhost/bootstrap.py |

## 十一、2026-12-02 路线调整：先切换，再扩充

依据：自举固定点早已完成（2026-11-23）。SH-3 原定义“selfhost 覆盖 stage0 全部语义后才接替”使每个能力都要在 Rust 与 Yavo 各实现一遍并逐位对齐，近 16 批覆盖仅 125→181/394，且批次精力主要花在证据材料上。用户决定：目标是摆脱 Rust 依赖；先切换，之后在 Yavo 里扩充语言；“比 Rust 便宜”不再作为目标或门槛（Yavo 的优势还包括中间编译过程等，不止价格）。

| 项 | 决定 | 定位 |
| --- | --- | --- |
| 29 取代 SH-3 的“先追平再接替” | 接替改为立即切换：构建与日常开发不再需要 Rust，之后能力在 Yavo 里按需扩充。394 个原稿的覆盖率降为副产品统计，不再是验收目标；SH-3 的 8 个工作包作废，未完成项并入后续能力清单 | HANDOFF.md 第 36 节 |
| 30 C 种子 | `selfhost/seed/yavo-selfhost.c`（selfhost 编译器对自身源码生成的 C）与锁定 Zig 即可构建整个编译器；`tools/seed/seed.py` 做校验、构建、固定点检查与种子更新。生成 C 嵌入命令行给出的源码路径，所以固定在源码目录内执行 `emit-c main.yv`。编译器源码、运行时头文件或 Zig 版本变化后须 `update` 并同提交种子；新特性先实现、不在编译器自身源码里使用，更新种子后才可使用 | selfhost/seed/README.md |
| 31 冻结 Rust stage0 | `compiler/src` 不再新增语言能力，只修会误导对照的缺陷与安全问题。语义以 docs/semantics.md 为准，不再以 stage0 行为为准。stage0 降级为对照裁判：既有的“selfhost 接受 ⊆ stage0 接受”扫描与运行输出对照保留，待相应能力在 Yavo 中完成并有独立 fixture 后逐项撤出，最终整体退役 | HANDOFF.md 第 36 节 |
| 32 成本实验 | 不作为门槛。已有 12 题协议与记录保留；agent 体验改用不计费指标（首次编译通过率、修复轮数、诊断能否一次改对）定期回归 | docs/plan.md 的相关门槛不再约束实现 |
| 33 每批验收 | 功能测试通过、固定点一致、三平台 CI 绿。回执留在 CI artifacts，不再逐批提交大 JSON；Full 验证只在里程碑做 | HANDOFF.md 第 36 节 |

## 十二、2026-12-05 bootstrap 不再经过 Rust；自举标准库可以超出 stage0

依据：第 28 批要给标准库加进程捕获接口，第 29 批的 `verify` 要在编译器源码里用它。只要 bootstrap 还用冻结的 stage0 编译 stage1，编译器源码就永远只能用 stage0 认识的能力。用户选择先去掉这层依赖（2026-12-05）。

| 项 | 决定 | 定位 |
| --- | --- | --- |
| 34 种子构建 stage1；新能力可超出 stage0 | `selfhost/bootstrap.py` 先用锁定 Zig 编译已提交的 C 种子，由种子编译器 emit-c 当前源码得到 stage1，lexer 单元同样由种子编译器构建；编译器产出链里不再运行 Rust。stage0 只保留对照裁判角色：`tests/cases.json` 的参考检查、参考构建与示例应用对照照旧。编译器源码要用一项新能力，前提是已提交的种子已经实现它（先实现、更新种子，下一批再用）；运行时头变化让旧种子编不过时，用 `bootstrap.py --seed-compiler` 或 `seed.py --from-compiler` 从现有编译器起步。stage0 没有的标准库能力（从 `process.runWith` 开始）不进 `tests/cases.json`，由独立套件和冻结用例验收，语义以 docs/stdlib_contract.md 为准；“selfhost 接受 ⊆ stage0 接受”的扫描只对 622 份原稿和既有用例保留 | HANDOFF.md 第 65 节、selfhost/tests/process87 |

## 十三、2026-12-07 先迁移 Full，再退役冻结 Rust 参考

| 项 | 决定 | 验收 |
| --- | --- | --- |
| 35 stage0 退役顺序 | 用三平台 Full 的实时 Rust 对照结果建立退役基线。先把原生 Full 的语义、应用、诊断和 sanitizer 检查迁到冻结预期，再将实时 Rust 差分改为手动触发，最后把历史 Rust 源码移出主线。 | 同一提交在三平台从 C 种子和锁定 Zig 构建编译器，原生 Core 和 Full 均在无 Rust 环境中通过。手动差分可从固定提交重建参考，原稿、诊断及独立负对照可复核。详见 [Full 迁移清单](full92-stage0-retirement.md)。 |

## 十四、2026-12-19 设计目标与组合能力优先级

用户确认继续以 Go 的工程简洁性、Rust 的所有权与资源安全、Zig 的成本控制和跨平台能力为组合目标。
当前权威说明见[设计目标与演进原则](design-goals.md)：节省 token 不属于语言目标，CLI 是早期验证载体，0.7 发布收口不作为语言工作的前置任务。
先修复现有机制的组合断点，再由中等规模程序决定扩展；[第一批](composition01-call-resolution.md)统一调用目标选择。
历史成本协议、冻结输入、实验原件及发布身份保持原样。
