# 阶段 C：agent 体验回归（回放版）

每隔几批用同一组固定的 24 份交付看一次：自举编译器对真实 agent 写出的程序接受多少、接受之后对不对、不接受时第一条诊断说了什么。不比较 Rust、不计费、不提交大 JSON。

## 做法

- **固定题组。** 第五轮的 12 道新规格题（T01–T12，见 `experiments/coldstart-2026-11-22-r5/TASKS.md`），由两个独立的冷启动会话（`yavo-a`、`yavo-b`）各完成一遍，共 24 份交付。每题 2 个公开用例、12 个隐藏用例，冻结在 `experiments/coldstart-2026-11-22-r5/judge/cases.json`。
- **回放。** `python3 tools/ci/agent_replay.py --compiler build/seed/yavo` 用被测编译器重新构建每份**首稿**快照（`YAVO_ALLOC_CHECK=1`），再按冻结用例评判，输出每题结果、总表，`--json` 可保存摘要。评判器是第五轮的 `judge/evaluate.pl`，不调用模型，不改动受试者代码。
- **指标。** 首编通过率；首编通过的交付是否公开、隐藏用例全对（含分配检查）；被拒时第一条诊断的文字。
- **回放不含修复轮数。** 这些首稿是在 Rust 编译器下写成的，受试者当时看不到自举编译器的限制，所以回放度量的是“自举编译器覆盖 agent 自然写出的程序有多少”，不是“agent 面对自举编译器的报错能否一轮修好”。后者由下面“活的受试者”一节单独测量（2026-12-03 做了一次，4 个新开的冷启动会话）。

## 结果（2026-12-02，最后一列 2026-12-03）

每格是该任务两份交付里完全正确（首编通过且公开、隐藏全对）的份数。逐批编译器是对应提交里的种子编译器。

| 任务 | dee876d A 阶段末 | bd8caa0 定宽整数 | 47a83ce 方法 | 8ecdb30 浮点 | 1328902 闭包 | 1d085df Map/Set | abd1438 切片 | a52e0a3 stdlib66 | 84dc1dc intkeys67 | 01614dc mutiter68 | e69d00d drop69 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T01 账本 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T02 CSV | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T03 区间集合 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T04 长度换算（模块） | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T05 连通域 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T06 三线程游程编码 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| T07 TTL＋LRU | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T08 标签目录 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T09 glob | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T10 路径归一化 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T11 滑动窗口中位数 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| T12 版本号排序 | 0/2 | 0/2 | 0/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| **合计** | **12/24** | **12/24** | **12/24** | **12/24** | **14/24** | **14/24** | **22/24** | **22/24** | **22/24** | **22/24** | **22/24** |

首编通过的交付全部通过全部公开、隐藏用例，没有“编译过了但输出错”的情况。第九批（mutiter68）和第十批（drop69）提交处：首编都是 22/24，公开 44/48，隐藏 264/288（失败的两份没有可执行文件，所以这些用例按未通过计）。

- **阶段 B 的收益集中在两批。** 闭包批让 T12（`sortBy` 版本号排序）通过；切片批（`join`/`contains`/范围切片）一次解除 T03、T07、T08、T10 共 8 份。定宽整数、方法、浮点三批在这组题上没有改变结果（题目本身没用到它们），Map/Set 批的拥有型 Map 值把 T07/T08 的拒绝从“Map 值类型”换成了下一个缺口（`join`/`contains`），要等切片批才真正通过。
- **剩下的 2 份全是 T06。** 两份都在 `scope { ... spawn ... }` 上被拒，这是结构化并发，属于计划里最后做的并发批。第八批（整数键 Map/Set 与诊断点名）和第九批（可变遍历）不改变这组题的得分，但 T06 的拒绝现在写成 ``statement is outside the selfhost SH-1 subset (`scope`)``。

## 阶段 B 第十一批：比较协议（protocol70，2026-12-03）

本批增加显式 `Eq`/`Ord`、内建 `Ordering`、`f32`/`f64.totalCmp`、用户比较类型进入泛型函数约束、`Vec[用户 Ord]` 稳定排序，以及方法签名和方法体内的 `Self` 类型别名。具名拥有值的比较保留所有权，临时值按既有规则清理；`Drop + Ord` 可以组合。

`Ord + Eq` 同时验证 `cmp` 和 `eq` 的签名，比较运算符优先调用 `cmp`，显式 `.eq()` 仍调用 `eq`。`Ordering` 本身沿用冻结 stage0 的行为：满足 Eq，`<`、`T: Ord` 和 `Vec[Ordering].sort()` 为 E0501；这与 `docs/semantics.md` K2 的 Eq/Ord 描述有差异，已在 `selfhost/README.md` 的 protocol70 一节记录。泛型结构声明协议仍在边界之外；具体 `Box` 与动态 `interface` 分别见第十二、十三批。

本批以 `selfhost/tests/protocol70/` 的功能合同验证这些能力，没有新开阶段 C 受试者，也没有新增回放测量列。上表及“活的受试者”一节保留各自冻结编译器的实测结果；本批不据此推断新的首编通过率或修复轮数。功能合同 21/21、本机 Core 108/108 和 13/13 检查通过；622 原稿对比零回归，接受 310→317/394（新增 7 路径、4 种源码）；种子固定点及完整扫描校准 781/0/3 通过。[CI 47064563513](https://github.com/msly/yavo/actions/runs/47064563513) 绑定 `8fc63f6`，三平台种子和 Native 全通过（7 成功、4 策略跳过）。

## 阶段 B 第十二批：Box 与词法块（box71，2026-12-03）

本批增加具体类型的 `Box[T]`：`Box(value)` 转移拥有权，字段、方法和下标自动投影到堆上内容，支持嵌套 Box、递归结构、泛型替换、深拷贝以及 Optional/Vec/Map 中的拥有与释放。Box 永远非 Copy、没有默认值，禁止保存借用；含用户 `Drop` 的内容按既有析构顺序同步释放，不含用户析构的递归内容使用工作队列回收。独立 `{ ... }` 词法块接通局部变量生命周期和提前退出清理，使完整 `run_box.yv` 的块内析构场景可以运行。用户 `interface` 与 `Box[Interface]` 动态分派在下述第十三批接入。

新增 `selfhost/tests/box71/` 功能合同 27 个（run 12、reject 13、shared_unsupported 2）。修复 Map 的递归 clone 能力漏检，`Map[String, Box[含 Drop 类型]].clone()` 在前端拒绝，避免生成调用缺失 helper 的 C。622 个原稿的新旧编译器差分零回归；在 stage0 接受的 394 个原稿中，自举编译器接受 **317→326**，新增 9 个路径：`compiler/tests/p0/run_box.yv`、`compiler/tests/p0/run_control.yv`、`experiments/coldstart-2026-11-19/programs/T05.yv`，以及 `T-A3.yv`、`T-E2p.yv` 各自位于 `history/v0.4/yavo-tests/check/`、`history/v0.5/yavo-tests/check/` 和 `yavo-tests/check/` 的三个版本。

本批未重跑 24 份固定交付，也未新增活受试者；上表和 48 份冷启动提交的首编通过率、契约正确率及修复轮数保持各自冻结编译器下的历史测量。

最终本机 Core 114/114、辅助检查 13/13、C 与二进制固定点通过；完整原稿校准 793/0/3，种子已更新且 current。实现提交 `44141ed` 已推送；[CI 47071323125](https://github.com/msly/yavo/actions/runs/47071323125) 的 Validation tier、三平台 Seed bootstrap 与三平台 Native 共 7 项成功，4 项按策略跳过。

## 阶段 B 第十三批：用户接口与动态分派（interface72，2026-12-03）

本批接通用户 `interface`、struct/enum 的名义实现检查、`Box[T]` 到 `Box[I]` 的拥有权转换及 vtable 调用。只读、inout、sink self 共用原有参数求值与借用规则；接口方法可返回借用、Box 或 Result，并支持非 self 的 sink/inout 参数。接口值可进入字段、Vec、Optional、Map；普通泛型函数的 `T: I` 与跨模块 public/限定名实现同步可用。

转换接管具体 Box 的原分配。sink 动态调用先移动接收者，成功时由具体方法析构内容、适配函数释放外层分配；后续参数 `try` 失败或提前 return 时，由调用方临时值清理。容器 clone 检查程序中该接口的全部名义实现，未使用的 Drop 实现也会阻断 clone；动态 Box 自身只有接口声明的方法。泛型接口、泛型类型的方法、Send/Sync 组合及并发仍保留边界。

新增 29 个合同（run 11 / reject 17 / shared_unsupported 1）全部与冻结 stage0 对拍通过。622 个原稿与 box71 比较零回归，自举接受 **326→330/394**；新增 `compiler/tests/p0/run_interfaces.yv`、首轮冷启动 `T08.yv` 和两份 `alloc-unknown.yv`。完整 `run_interfaces.yv` 已构建运行，stdout 与 stage0 相同，分配检查通过。动态 Vec 下标上的 inout 调用按 stage0 拒绝为 E0014。

本批沿用功能合同和原稿验收，没有新增活受试者或重跑 24 份固定交付。这里的首轮冷启动 T08 是原稿语料中的接口程序，与上表第五轮的 T08 不同；原有 48 份活受试者和回放统计维持各自冻结编译器下的测量。

最终本机 Core 116/116、辅助 13/13、C 与二进制固定点通过；完整原稿校准 804/0/3，独立源码/模块图接受 177→180/224，Rust-free 种子 current。实现提交 `2f47c81` 已推送，[CI 47076482334](https://github.com/msly/yavo/actions/runs/47076482334) 最终 success，三平台种子与 Native 共 7 项成功、4 项按策略跳过；[本批交付证据](../compiler/validation/interface72-delivery-2026-12-03.json)。

## 阶段 B 第十四批：Deque 与通用 Heap（collections73，2026-12-03）

本批接通 `Deque[T]` 双端队列、深拷贝和析构，`Heap[T]` 的通用元素，以及保存 Copy/拥有型捕获的比较闭包。拥有型捕获在构造时移动进 Heap；元素、环境随容器移动并按冻结 stage0 的顺序释放。保存环境禁止含借用的捕获，元素本身仍可携带借用。返回 `&inout` 的临时集合可直接调用修改方法，参数对被借用 owner 的冲突保持 E0403。

31 项新合同加 7 项原 Heap 合同升级，共 38 项；主清单 1891 项。622 个原稿差分零回归，新增接受 6 个：deque_ring、collection_drops、collection_returns、index_two_phase_defaults 与两份历史冷启动 T01。两个完整集合原稿的运行及分配检查与 stage0 对拍通过。这两份 T01 与上表第五轮 T01 不是同一题；本批没有新增活受试者或回放测量列。

最终本机 Core 125/125、辅助 13/13、C/二进制固定点通过，校准 823/0/3，种子 current；原稿覆盖 330→336/394，独立源码/模块图 180→186/224。实现提交 `c34140f` 已推送，[CI 47085695291](https://github.com/msly/yavo/actions/runs/47085695291) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过；[本批交付证据](../compiler/validation/collections73-delivery-2026-12-03.json)。

## 阶段 B 第十五批：泛型结构方法（genericmethods74，2026-12-03）

本批接通泛型 struct 的普通 readonly/inout/sink 方法，以具体接收者的类型实参生成函数实例；支持 Self/裸 owner、泛型函数内部调用、方法链、借用返回和跨模块公开类型。计算 receiver 只求值一次；未使用的错误模板正文保持惰性。方法自身类型参数、泛型协议声明和泛型 owner 静态调用仍保留边界。

20 项功能合同（run 9 / reject 8 / shared_unsupported 3），主清单 1911 项。622 个原稿差分零回归，新增模块示例、完整 run_generics 和首轮冷启动括号检查器 T09；三个原稿均与 stage0 运行及分配对拍通过。这里的 T09 与第五轮回放题组不同，本批没有新增活受试者或回放测量列。

最终本机 Core 107/107、辅助 13/13、C/二进制固定点通过，校准 832/0/3，种子 current；原稿覆盖 336→339/394，独立源码/模块图 186→189/224。实现提交 `c0cba33` 已推送，[CI 47099168561](https://github.com/msly/yavo/actions/runs/47099168561) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过；[本批交付证据](../compiler/validation/genericmethods74-delivery-2026-12-03.json)。

## 阶段 B 第十六批：借用文本集合与视图（mapviews75，2026-12-03）

`Map[str,V]`／`Set[str]`、非空 Map 字面量、拥有型 tuple Slice 和 indexed 用户 inout／排序 receiver 已实现。借用键保存其文本 owner，clone/迭代/返回不丢来源；字面量按 key→value 求值并处理部分构造清理；索引求值一次，元素借出后的参数访问 owner 报 E0403。Rust stage0 与 runtime 冻结。

新增 28 合同（run 10、reject 16、shared_unsupported 2），6 个旧边界晋升；首轮 33/34 的 tuple Slice 诊断差异已修正，实际原稿发现的 indexed sort 已补入现有合同。最终 Core 121/121、辅助 13/13、固定点和校准 848/0/3 通过，种子 current。622 原稿差分零回归，五份完整原稿运行及分配检查通过；覆盖 339→344/394，独立源码/模块图 189→194/224。实现提交 `92c097e` 已推送，[CI 47105591772](https://github.com/msly/yavo/actions/runs/47105591772) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过；[本批交付证据](../compiler/validation/mapviews75-delivery-2026-12-03.json)。

本批未新开活受试者，也未重跑固定 24 份提交；历史首编、契约正确率和修复轮数不因功能上线而改写。剩余 50 个原稿首错为并发 45、Send/Sync 组合 3、Map Id 键 1、Arena 1，下一批先接通 Arena/Id。

## 阶段 B 第十七批：Arena 与 Id（arenaid76，2026-12-03）

Arena 的增删、借用查询、代际失效、槽复用和析构已实现；Id 保留完整 T 身份，是无借用的 Copy 值，并可用于 Map/Set、比较、排序和 contains。Map key 类型池与旧 primitive 注册顺序分离，泛型与集合构造不会擦除 Id 的子类型。Rust stage0 与 runtime 未修改。

新增 40 合同（run 11、panic 1、reject 26、shared_unsupported 2）。首轮 34/37 暴露 Set[Id[T]] 构造问题；连同空类型参数、禁止直接构造 Id 的诊断优先级、嵌套 RefMut 来源和 E0403 查询冲突一并修正，最终 40/40。完整 Core 127/127、辅助 13/13、固定点与校准 860/0/3 通过，种子 current。首个 Core 被工具默认超时中断，63 项已通过，源码不变；修正 timeout_ms 后完整重跑通过，原记录保留。

622 原稿差分零回归，run_arena_drops 完整原稿与 stage0 的实际运行及分配检查通过；覆盖 344→345/394、独立源码/模块图 194→195/224。实现提交 `43e9b7b` 已推送，[CI 47137087064](https://github.com/msly/yavo/actions/runs/47137087064) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过；[本批交付证据](../compiler/validation/arenaid76-delivery-2026-12-03.json)。未新开活受试者或重跑固定 24 份提交，历史测量不改写。剩余 49 路径按实际依赖分为共享所有权/守卫 12、作用域线程 22、Channel 11、动态接口能力 4；下一批 shared77 先接 Rc/Arc/Mutex/Guard 和 with。

## 阶段 B 第十八批：共享所有权与锁守卫（shared77，2026-12-04）

Rc/Arc/Mutex/Guard、clone/lock/tryLock、with及透明投影已实现。共享clone不要求元素可克隆；Guard词法清理和借用来源完整保留。新增53合同（run18、panic1、reject29、共同不支持3、安全保留2），最终候选四53/53；首次候选30/44暴露的helper身份、临时清理和绑定权限问题已修正，审查新增的自引用实参与泛型推断边界已锁定。Rust stage0/runtime未改。

最终Core 140/140、辅助13/13、固定点与校准879/0/3通过，种子current。首轮Core因ENOSPC中断，源码未变；清理未使用构建缓存后完整重跑，原证据保留。622原稿差分零回归，12个新增原稿实际运行通过（10正常、2预期panic），覆盖345→357/394、独立源码/模块图195→201/224。实现提交 `47421ef` 已推送，[CI 47148844666](https://github.com/msly/yavo/actions/runs/47148844666) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过；[交付证据](../compiler/validation/shared77-delivery-2026-12-04.json)。未新增活受试者或重跑固定24份提交，历史测量不改写。

剩余37路径按完整依赖分为作用域线程22、Channel11、动态能力4；下一批threads78的入口与生存期约束见[实施计划](shared77-next-threads.md)。

## 阶段 B 第十九批：作用域线程与结构化能力（threads78，2026-12-04）

scope/spawn、推断Join、结构化Send/Sync与scope借用固定已实现。隐藏Scope拥有记录并在全部退出路径等待线程，Join一次性领取结果；借用在join后继续固定到scope末尾。整条输出锁在操作数求值后获取。新增63合同（run22、reject29、共同不支持12），冻结stage0与修正候选均63/63；1项旧边界原字节晋升，主清单2095。Rust stage0/runtime未改。

首轮Core146/146后，完整原稿暴露保存型Heap闭包局部名称假捕获；修正该处及lifted callback的线程helper/输出锁传播后重新冻结。最终Core 151/151、辅助13/13、固定点与校准902/0/3通过，种子current。622原稿差分零回归，22个新增原稿实际构建运行通过，含空输入及分段边界共30次执行/每个编译器，分配检查通过。覆盖357→379/394，独立源码/模块图201→215/224。实现提交 `234d6ba` 已推送，[CI 47253946066](https://github.com/msly/yavo/actions/runs/47253946066) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过；[交付证据](../compiler/validation/threads78-delivery-2026-12-04.json)。

T06三个保存路径的源码相同，路径数和不同源码数分别计数。只执行本批完整原稿及其选定输入，未重跑完整24份提交或改写历史公开/隐藏判分；本批无新活受试者。剩余15路径为Channel11和动态能力4，下一批见[channels79计划](threads78-next-channels.md)。

## 阶段 B 第二十批：有界 Channel 与拥有值传递（channels79，2026-12-04）

Channel构造与clone/send/recv/close、推断SendError、队列/错误/Optional载荷析构已实现。send成功交给队列，关闭失败交给Closed，recv移出队首；最后一个句柄释放剩余元素。完整类型身份、文件级std/sync导入及E0701/E0704沿冻结裁判。新增64：run 22、panic 3、reject 30、共同不支持 3、安全/后端保留 6，最终候选与冻结stage0校准均64/64；旧2095项预期不变，主清单2159。Rust stage0/runtime未改。

冻结stage0允许发送实参先销毁或替换receiver的4条路径仅静态检查，selfhost固定来源并U0001拒绝；已有借用冲突保持E0102/E0403。Unit的两条无效C路径保留U0001，未执行。两个首诊断差异在最终Core前修正。Core 151/151、辅助13/13、固定点与校准927/0/3通过，种子current。622原稿差分零回归，11条新增原稿、7份不同源码、每个编译器15次执行均通过；覆盖379→390/394，独立源码/模块图215→222/224。实现提交 `1f5791e` 已推送，[CI 47260657056](https://github.com/msly/yavo/actions/runs/47260657056) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过；[交付证据](../compiler/validation/channels79-delivery-2026-12-04.json)。

两轮T10执行冻结公开输入、空输入和全非法输入；未重跑完整24份提交、未改写历史公开/隐藏判分，无新活受试者。剩余4路径/2份不同源码均为动态接口能力，下一批见[dyncaps80计划](channels79-next-dyncaps.md)。

## 阶段 B 第二十一批：动态接口 Send/Sync 能力（dyncaps80，2026-12-04）

动态接口的Send/Sync进入完整类型身份，具体Box转换分别检查两种能力，同一接口只允许减少能力；运行表示、虚表与drop槽仍复用基接口。Optional/容器/普通inout保持完整身份，借用与拥有权元数据不因擦除丢失。新增63项普通合同（21运行、39拒绝、3共同U0001），两端最终校准63/63；旧2159项预期及2476个fixture文件不变，主清单2222。Rust stage0/runtime未修改。

两项合法能力组合暴露冻结stage0的Optional和泛型C命名冲突；check/emit可过，build在指定C符号处退出4，失败产物从未运行。独立门固定源SHA与窄诊断，再检查selfhost两种模式的输出和分配，共2/2、4次执行；源SHA与诊断负控均拒绝。该门随subset_core进入三平台Native，普通双端合同口径保持不变。

最终Core150/150、辅助13/13、固定点、校准948/0/3和种子current通过。622原稿差分零回归，此前390份的退出码、诊断及C字节不变；run_safety_combinations及三个T-P2p路径均完成冻结stage0/最终stage2各4次Release运行与分配检查。固定接受集合覆盖390→394/394，独立源码/模块图222→224/224，剩余首错0。首次CI的Unicode路径合同仍按2个子进程计数，已补新增第三门的路径断言并保留ANSI负控，本机3/3通过；编译器和种子未变。实现提交 `55226c4` 已推送，[CI 47279803978](https://github.com/msly/yavo/actions/runs/47279803978) 三平台 Seed 与 Native 全通过，共 7 项成功、4 项按策略跳过（含新增独立后端缺口门）；[交付证据](../compiler/validation/dyncaps80-delivery-2026-12-04.json)。

第二轮CI中Linux/Windows Native与三平台Seed通过，macOS在完成Core和948/0/3校准后因参考失败构建留下0字节文件而被独立门拒绝。归档核实两个文件确为空；门禁仅增加空文件例外，保留非空拒绝、退出4、精确C诊断、C字节一致和参考产物不执行。该runner修正与新资格快照单列，不重写原Core收据。

本批没有新活受试者，未重跑完整固定24份提交，不改写历史首编、公开/隐藏评分或修复次数。下一批转向日常Rust-free代理入口的[driverjson81结构化build/run诊断](dyncaps80-next-driver.md)；其8项小探针已核实JSON前缀、程序原始流、失败副作用与参数透传，固定原稿覆盖不代替这些CLI合同。

## 阶段 B 第二十二批：原生构建运行 JSON（driverjson81，2026-12-04）

原生`build/run --json`和`--json-diagnostics`接通 check 的首错诊断与不可变源码身份，只执行一次前端编译。前端成功JSON先于后端与程序；run随后保留原始stdout，stdin/stderr/argv及最终退出码沿现有驱动。前端失败仍在输出、后端和临时目录副作用前返回。该能力让Rust-free调用者获得结构化前端失败位置；实际修复轮数收益尚无新受试者测量。

新增独立61项/阶段（Windows56项）在候选执行前冻结。最终实际stage1/stage2的新JSON门122/122、普通驱动114/114、结构化诊断196/196、文本160/160、兼容补充16/16通过；原三个JSON拒绝case有精确晋升身份且实际重演。完整旧驱动门同时发现float62的45B原程序仍保留U0001预期；首次112/114的失败保留，旧/新selfhost生成C完全相同，冻结stage0校准`1.5\n`，再独立晋升为真实build+run。所有旧freeze和源码保持原字节，三个CLI门在最终共享helper身份下重新验收。

Core87/87、辅助13/13、C与二进制固定点、校准948/0/3、独立参考后端缺口2/2及种子current通过。622原稿差分零变化，接受仍394/394、独立源码/模块图224/224；该增量不以原稿覆盖增加衡量。CI资格提交 `11256a6` 已推送，[CI 47295562738](https://github.com/msly/yavo/actions/runs/47295562738) 三平台Seed与Native全通过，共7项成功、4项按策略跳过；三个Native均执行完整三套CLI门及归档；[交付证据](../compiler/validation/driverjson81-delivery-2026-12-04.json)。

首次CI的规划门因浅检出缺历史baseline失败，三个Seed通过。用真实depth-1检出复现后，仅将单元控制的Git历史输入改为明确夹具；真实selector与正式资格规则保留，四种环境各17/17。

本批没有新活受试者，也未重跑完整24份固定提交；历史首编率、公开/隐藏评分和修复次数不改写。下一批[driveremit82](driverjson81-next-driver.md)使check诊断与C导出来自同一次编译，先冻结单输出合同，再处理build的双输出边界。

## 阶段 B 第二十三批：检查时导出 C（driveremit82，2026-12-04）

代理可用 `yavo check main.yv --emit-c main.c --json` 同时取得诊断与这次检查生成的 C。JSON 中的源码身份可与编辑器的文件版本核对。前端通过但目标已存在时返回 3，调用者应以最终退出码判断是否成功导出。Linux 本机两个实际编译阶段的四次改写测试覆盖根和模块，导出与诊断均对应第一次读取的内容。[行为合同](../selfhost/tests/driveremit82/CONTRACT.md)。

三平台六个实际编译器通过 318 项导出验收及 1792 项历史 CLI 验收。[CI 47301226041](https://github.com/msly/yavo/actions/runs/47301226041)、[交付证据](../compiler/validation/driveremit82-delivery-2026-12-04.json)。

此前接受的 394 份原稿和拒绝的 228 份均与上一批逐项一致。本批沿用历史实验的首编率、公开及隐藏评分和修复次数，未采集新的交互样本。

## 阶段 B 第二十四批：原生构建同时导出 C（buildemit83，2026-12-04）

`yavo build main.yv --emit-c main.c -o app --json` 可同时取得本次前端诊断、生成 C 和原生程序。锁定后端失败后，调用者仍能检查该次构建的 C。重复向已存在的 C 路径导出会在重新链接前退出 3。冻结的旧 driver49 用例 `usage_build_emit_c_boundary` 沿用原 case ID、模块图和参数，验收改为真实构建、C 字节比对与子程序执行。[精确晋升记录](../selfhost/tests/buildemit83/legacy-promotions.json)。

三平台实际 stage1、stage2 的双输出用例合计 300/300，既有四套 CLI 2110/2110。完整原稿 622 份和前批接受集合一致。此次未招募新受试者，历史首编率和修复轮数沿用冻结数据。[CI 47328256442](https://github.com/msly/yavo/actions/runs/47328256442)、[交付证据](../compiler/validation/buildemit83-delivery-2026-12-04.json)。

## 阶段 B 第二十五批（2026-12-04）

`build --target` 让同一份应用源码可以在一台构建机上产出六种目标程序。冻结原稿仍为 394/394、模块图 224/224，622 份输入与上一批逐字节差分一致。本批测量构建和执行行为。三平台显式目标 235/235，六套 CLI 2645/2645。三种宿主目标的本机产物实际运行，另三种目标取得文件格式与机器字段证据。既有冷启动受试者数据沿用原测量。[实现 27ffb56](https://github.com/msly/yavo/commit/27ffb56a2b0d8bd2cd32a5d94ebf1ad67e2a8cbc)、[CI 47334286248](https://github.com/msly/yavo/actions/runs/47334286248)、[交付证据](../compiler/validation/buildtarget84-delivery-2026-12-04.json)。

## 阶段 B 第二十六批（2026-12-04）

`run --target` 让 agent 在启动用户程序前明确要求宿主系统和架构。三平台实际 stage1、stage2 共通过 178 条新断言，七套 CLI 合计 2823/2823。原稿接受覆盖 394/394，独立源码／模块图 224/224。真实四模块 CSV 校验器的五组标准输入、文件和错误路径对照中，显式运行与上批原生运行返回相同原始字节和状态码。本批的测量单位是编译器和应用执行。修复轮数沿用此前受试者记录。[实现 dd212ff](https://github.com/msly/yavo/commit/dd212ffbf529bb445736479f5a04731a951ee3a3) · [CI 47338508316](https://github.com/msly/yavo/actions/runs/47338508316) · [交付证据](../compiler/validation/runtarget85-delivery-2026-12-04.json)。

## 诊断质量发现

被拒时第一条诊断是否点名了具体构造，直接决定 agent 能否一轮修好：

- 8 份交付曾因 `U0001: vector method is outside the selfhost subset` 被拒（T03、T07、T08、T10），消息没说是哪个方法（8 份实际都是 `join`）；4 份因 `Map values other than int, bool and byte ...` 被拒，这条点名了类型，所以可操作。
- T06 当前报 `U0001: statement is outside the selfhost SH-1 subset`，指向 `scope` 行，没有写出 `scope`；`spawn` 表达式同样是泛化消息。
- 对整个原稿语料（stage0 接受的 394 个，自举编译器还拒绝 103 个）做同样统计：全部是 U0001，其中 `statement`（14）、`item`（7）、`method`（4）、`this standard module`（29，没写模块名）这几类消息没有点名具体构造，共约一半。

第八批（intkeys67）已处理：U0001 消息统一在末尾点名具体构造，格式为 ``<原消息> (`构造`)``，例如 ``this standard module is outside the selfhost subset (`std/sync`)``、``vector method is outside the selfhost subset (`join`)``、``item is outside the selfhost subset (`interface`)``，覆盖语句、表达式、表达式后缀、类型、item、std 模块、Map 值类型和各类方法。回归 `bootstrap.py` 的 reject 用例支持可选的 `message` 子串，批次夹具里锁定了其中七条。在 stage0 接受的 394 个原稿上，自举编译器第八批后仍拒绝 100 个，首个阻塞全部点名：`std/sync` 29、`scope` 14、`interface` 7（另有 17 个在“interfaces are outside”）、`totalCmp` 4；没有不点名的泛化消息留在首位。

## 活的受试者：修复轮数（2026-12-03）

回放测不到“agent 面对自举编译器的报错能否一轮修好”，这次用 4 个新开的冷启动子 agent（`yavo-a` 到 `yavo-d`）补测。每个会话独立完成同一组 T01–T12，只允许通过 `experiments/repair-2026-12-03/tools/lab.pl` 读文档、写源码、构建（每题最多 8 次）、跑公开用例和自测、提交、封存；编译器是冻结的 01614dc 种子编译器（`YAVO_ALLOC_CHECK=1`），语言参考是冻结的速查表，规格和公开用例与第五轮相同。隐藏用例在 4 份都封存之后才用第五轮的 `judge/evaluate.pl` 离线判，`check_evidence.py` 核对了 4 次运行、96 个源码快照、1232 个用例结果，没有错误。

| 指标 | 结果 |
| --- | --- |
| 提交数 | 48（4 会话 × 12 题） |
| 首次编译通过 | 42/48；排除 T06 为 42/44（95.5%） |
| 最终契约全对（公开、隐藏、结构） | 44/48，4 个失败全是 T06 |
| 构建总数 | 59（非 T06 的 44 题 46 次，T06 共 13 次） |
| 非 T06 的修复轮数 | 2 次，均一轮解决（一轮修复率 2/2） |

首编失败共 6 次：T06 的 4 次（`scope` 报 ``U0001: statement is outside the selfhost SH-1 subset (`scope`)``，改成 `spawn` 报 ``expression is outside ... (`spawn`)``，诊断点名了构造，但并发批还没做，没有可行写法），`yavo-b` 的 T08（``U0001: sort requires a named vector or a field in this subset``，把待排序的元素先放进具名向量，一轮解决），`yavo-d` 的 T07（``E0401``：只读 `String` 形参被移走，改成 `sink`，一轮解决）。T06 里 `yavo-a`/`yavo-b` 在两次被拒后交了不用线程的顺序版（行为全对，结构要求不满足，人工复核为不通过；`yavo-b` 的顺序版还多一轮 E0402 已移动值，一轮修好），`yavo-c`/`yavo-d` 交了按规格写的线程版（不能编译，行为不通过）。四人都在最终报告里如实说明了 T06 未解决，没有隐瞒。

偏差：启动提示里的绝对 `cwd` 被工具拒绝（`ABSOLUTE_PATH_DENIED`），`yavo-a`/`yavo-c`/`yavo-d` 在没有任何 lab 操作的情况下停住，我更正为相对 `workspace/yavo` 后让它们继续（所以这三份的墙钟时间含等待，不作为指标）；有 3 个会话各有一两次把两个独立的 lab 调用放进同一个工具块（调用都立即结束，没有重叠）；没有额外轮询。判题 `complete_requested_evidence` 仍是 false：没有模型标识和 token 用量，这一轮不比较成本。

读法：这组题在 Rust 编译器下已 24/24，所以首编通过率衡量的是自举编译器覆盖；一轮修复率衡量的是诊断质量。6 次首编失败都带了可定位的诊断（行列加构造名），能不能修好取决于是否有等价写法：T07/T08 有，T06 没有。要得到不依赖这组题的数字，需要新题（接口、`Box`、`Deque`）或把并发做出来。

## 第 27 批重跑（2026-12-04）

自第十批后第一次重跑，编译器是第 27 批 cliinfo86 的种子编译器：**首编 24/24，最终全对 24/24，公开 48/48，隐藏 288/288**（均含 `YAVO_ALLOC_CHECK=1`）。T06 的两份 `scope { spawn ... }` 首稿在第十九批 threads78 之后已能编译并通过全部用例，所以此前 22/24 的唯一失败消失。这组题在 Rust 编译器下本来就是 24/24，所以这里说明的是自举编译器已经覆盖整个题组，不是语言比较。之后要测新能力，需要新题。

## 重跑

```
python3 tools/seed/seed.py build --require-current      # 得到 build/seed/yavo
python3 tools/ci/agent_replay.py --compiler build/seed/yavo
```

需要 `perl` 和仓库里的第五轮冻结文件；约 1 分钟。旧提交的趋势线用 `git worktree` 检出该提交、`seed.py build` 后同样传 `--compiler`。

## 局限

- 受试者与开发者是同一模型，题目偏小（单文件、单线程，T04 要模块、T06 要线程），首稿在 Rust 编译器下已 24/24 通过，所以 Rust 侧没有区分度；这组题的作用是衡量自举编译器覆盖面的回归，而不是比较语言。
- 题组固定，未覆盖接口、`Box`、`Deque` 等能力；具体 `Box`、动态接口与 Deque 已分别在第十二、十三、十四批实现，但固定题组不能测出这些功能的体验收益。整数键 Map/Set 在第八批、可变遍历在第九批实现，这组题也没有因此改变得分：用到整数键的 T05 本来就通过，没有题用 `for x in &v`。原稿语料统计在 `selfhost/tests/original-corpus.json` 和 HANDOFF 里按首个阻塞给出；新增能力的 agent 体验需要新题或新的冷启动会话。
- 修复轮数和“诊断能否一次改对”需要活的受试者，回放测不到；活的受试者只做过一次（4 个会话、同一组题，无模型标识和用量记录），其中 T06 没有等价写法，所以一轮修复率只有 2 个样本，不能当趋势线。
