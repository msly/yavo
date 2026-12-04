# 下一批：有界 Channel 与拥有值传递

`threads78` 已接受 **379/394** 原稿，独立源码／模块图 **215/224**；剩余 **15 路径 / 9 份不同源码**。下一批 `channels79` 的完整源码依赖目标是 **11 路径 / 7 份不同入口源码**，其后 `dyncaps80` 为 **4 路径 / 2 份不同入口源码**。分组、来源哈希、最终编译器身份与复扫结果见 [threads78 交付证据](../compiler/validation/threads78-delivery-2026-12-04.json) 的 `next_batch_plan.remaining_dependency_groups`。后续批次的实际接受增量须实现后复扫确认。

| 批次 | 完整功能范围 | 目标路径 / 不同入口源码 |
|---|---|---:|
| **channels79** | 有界 Channel、共享句柄、send/recv/close、SendError、队列及结果析构 | **11 / 7** |
| dyncaps80 | Box 接口对象的 Send/Sync 类型身份、构造校验、能力擦除与线程组合 | **4 / 2** |

## channels79 的直接原稿

| 原稿及同字节副本 | 路径数 | 入口哈希前 12 位 | 需要实际覆盖的行为 |
|---|---:|---|---|
| [panic_channel_cap](../compiler/tests/p0/panic_channel_cap.yv) | 1 | `8315efbc1316` | 容量为零的运行期 `P-CHANNEL-CAP`，保留位置 |
| [run_channels](../compiler/tests/p0/run_channels.yv) | 1 | `d4cdd466cc62` | 容量 4 的生产消费、String 传递、剩余 Vec 析构、`Arc[Channel[int]]` 透明方法 |
| [第三轮 T10](../experiments/coldstart-2026-11-21/yavo/T10.yv) | 1 | `c8f6957c8068` | 借用 Channel 的多 worker、拥有 Job、结果汇总与排序 |
| [第四轮 T10](../experiments/coldstart-2026-11-21-r4/yavo/T10.yv) | 1 | `6e4d4980cb15` | 双 Channel 工作队列、按原输入位置收集结果、显式关闭与 join |
| T-P5p：[v0.4](../history/v0.4/yavo-tests/concurrency/T-P5p.yv)、[v0.5](../history/v0.5/yavo-tests/concurrency/T-P5p.yv)、[当前](../yavo-tests/concurrency/T-P5p.yv) | 3 | `8a4b6d6297f8` | `recv` 得到拥有的 `Vec[String]`，可再次移交 |
| T-GP3：[v0.5](../history/v0.5/yavo-tests/concurrency/T-GP3.yv)、[当前](../yavo-tests/concurrency/T-GP3.yv) | 2 | `1b3290f3318d` | 关闭后的 send 返回 `err(.Closed(value))`，原拥有值可取回 |
| T-GP4：[v0.5](../history/v0.5/yavo-tests/concurrency/T-GP4.yv)、[当前](../yavo-tests/concurrency/T-GP4.yv) | 2 | `8d560f140eb1` | 重复 close 幂等，关闭后先排空已有队列再返回 none |

这些入口及其模块图保留原字节。历史实验的首编、修复次数与原始结果继续冻结。`shared77` 时本组有 3 路径先报 scope、8 路径先报 Channel；下一批收益按完整源码依赖与最终复扫确认。

## 一个共享队列，三次所有权转移

冻结 runtime 的 `yv_chan` 是带引用计数的有界环形队列，包含一把锁、`nonempty/nonfull` 两个条件变量、关闭标志、元素大小和元素析构回调。`Channel[T]` 是非 Copy 的拥有型句柄；`clone()` 只增加同一队列的引用计数，不复制排队元素，也不要求 T 可克隆。[runtime](../compiler/runtime/yavo_rt.h) 的 `yv_chan_new/send/recv/close/clone/drop` 已提供底层接口。

| 操作 | 返回类型与阻塞条件 | T 的所有权 |
|---|---|---|
| `Channel[T]{cap: n}` | 容量必须为 int；`n <= 0` 在运行时 panic | 新建空队列，保存 T 的大小与必要的 drop 回调 |
| `ch.send(value)` | `() ! SendError[T]`；队列满且未关闭时等待 | 先消费 value；成功后队列拥有它，失败后 `Closed(value)` 拥有它 |
| `ch.recv()` | `?T`；队列空且未关闭时等待 | 从队首移出完整 T，`some` 的接收者拥有它 |
| `ch.close()` | `()`；重复调用有效 | 禁止后续入队，保留已有元素，唤醒所有发送与接收等待者 |
| 句柄析构 | 原子减少引用计数 | 最后一个句柄析构时，依队列顺序析构尚未接收的元素并释放缓冲区和同步对象 |

send 的 C lowering 先求值借用 receiver，再把拥有型实参放入临时 T。`yv_chan_send` 成功时将表示字节搬入队列；关闭失败时同一个临时 T 被装入错误枚举。两条分支都不能再析构已交接的临时。recv 从队列搬出 T 后推进 head/len，生成 `some(T)`；旧槽不再拥有该值，后续队列析构只遍历仍在队列中的元素。对应实现是 [codegen.rs](../compiler/src/codegen.rs) 的 `ChanSend/ChanRecv`。

**close 与句柄析构具有不同作用。** close 不清空队列，关闭后 recv 仍按 FIFO 取出已有值，直到关闭且为空才返回 none。生产者函数结束、丢弃某个 clone 都不会自动 close；使用 `while let value = ch.recv()` 的消费程序必须有明确的关闭路径。测试不能靠线程调度、睡眠或“最后一个生产者返回”推断接收结束。

## 编译器需要补齐的部分

`threads78` 已提供 scope、线程参数包、Join 和结构化 Send/Sync；Channel 复用这些能力与现有 Result、Optional、枚举和清理生成。Rust stage0 与 runtime 保持冻结。

1. **完整类型身份及布局。** `Channel[T]` 保留完整 T，归入共享句柄类型；生成 clone/drop 包装。T 需要析构时生成按 T 身份去重的 `yv_chdrop_T(void *)` 回调，供最后一个句柄清理剩余元素。嵌套拥有型容器、泛型结构及 Channel 自身作为元素都沿现有布局依赖图处理。
2. **有界构造。** 对齐 `chan_new`：仅接受一次 `cap` 初始化，缺失、重复、其他字段或错误类型沿冻结诊断；容量表达式只求值一次。正数检查与容量溢出继续调用 runtime，保留源位置。
3. **借用 receiver 上的方法。** `send/recv/close` 借用句柄，允许 `let ch`、`&Channel[T]` 形参及 `Arc[Channel[T]]` 的透明访问；send 消费 T，不消费 Channel。参数数量错误为 E0012；类型错误与未处理的 send Result 按冻结 E0001。
4. **合成 SendError。** 首次 send 生成 `enum SendError[T] { Closed(value: T) }`，再生成 `Result[(),SendError[T]]`。枚举身份、tag、字段布局、析构与 clone 能力来自完整 T；多次 send 复用类型。`match err(.Closed(value))`、`catch`、`try`、提前退出以及忽略错误载荷都接入现有消费与清理机制。Rust `finish_late_structs` 明确保留已经完成的合成枚举，selfhost 的声明排序也需避免遗漏或重复完成。
5. **结果与错误清理。** 成功发送、关闭返还、收到后再次移动、直接丢弃 Optional/Result、错误分支部分消费、退出时队列仍非空都必须只析构一次。操作数中的 try 在进入 runtime 之前退出时，已求值拥有型临时按现有规则清理。

机制裁判位于 [check.rs](../compiler/src/check.rs) 的 `resolve_ty/chan_new/send_error_ty/method/cap_ok/heap_thread_gap`，以及 [codegen.rs](../compiler/src/codegen.rs) 的 `SyncClone/ChanNew/ChanSend/ChanRecv/ChanClose`。其中显式写出的 `SendError[T]` 仍列在冻结 `UNSUPPORTED_TYPES`：本批接通 send 推断出的合成错误及其模式匹配，显式类型注解沿冻结 U0001 边界处理。

## 能力、来源和 import 边界

| 边界 | 冻结规则与实现位置 |
|---|---|
| 导入 | `Channel` 来自 `std/sync`；`need_sync` 按使用位置所属源文件检查，缺少 import 报 E0010。模块入口的 import 不自动授予其他文件。 |
| 类型实参 | `Channel` 需要恰好一个类型实参；保持完整 T 的身份与既有泛型推断限制。 |
| 携带借用 | 在解析 `Channel[T]` 时先检查 `T.carries_borrow()`；`str`、`Vec[str]`、Slice、引用，以及携带这些借用的容器组合报 E0704，即使源码中的文本来自静态字面量也不按单个值放宽类型。 |
| Send | 构造 Channel 时验证 T:Send；Rc 或含 Rc 的结构组合报 E0701。`Channel[T]` 的 Send 与 Sync 都取决于 T:Send，复用 threads78 的结构递归。 |
| Heap | 构造前通过 `heap_thread_gap` 搜索任意嵌套 Heap，报 U0001。保存的 comparator 拥有擦除后的捕获环境，不能只根据 Heap 元素推导能力。 |
| Id | `Id[T]` 是不携带借用的 Copy 叶子，能力不递归 T；`Channel[Id[Rc[int]]]` 一类完整身份应保留。 |
| Guard | Guard 携带 Mutex 借用且必须在加锁线程释放；不能经 Channel 转交。检查顺序保持冻结类型解析与能力边界。 |
| 以后批次 | 动态接口能力后缀、泛型 `T:Send/Sync` bound、Atomic 继续保留各自冻结边界。 |

E0704 与 scope 的 E0705 处理不同生命周期。scope 可以固定外层文本来源直到所有线程退出；Channel 的队列元素不携带这种来源证明，必须满足自身不借用外部存储的类型要求。不能因 send 发生在 scope 内，就让 `Vec[str]` 进入队列。

现有拒绝裁判优先使用 [errors_channels](../compiler/tests/p0/errors_channels.yv)、[T-P5](../yavo-tests/concurrency/T-P5.yv) 及 [errors_saved_collections](../compiler/tests/p0/errors_saved_collections.yv) 的 nestedChannel。SendError 显式注解、导入文件归属及组合诊断在新增合同时先用冻结 stage0 校准，不把实现限制改写为永久能力结论。

## channels79 验证重点

| 合同组 | 必须建立的证据 |
|---|---|
| 容量与 FIFO | cap=1 的多轮收发与环形回绕；正数构造；零及负数 panic；容量表达式只求值一次 |
| 阻塞和关闭 | 满队列发送等待、空队列接收等待、close 唤醒两类等待者；重复 close；关闭后先排空再 none |
| 成功与失败所有权 | String、Vec[String]、带 Drop 的结构体；send 成功、`Closed(value)` 取回后再次移动、错误载荷被丢弃；不重复析构 |
| 剩余队列清理 | 有元素时丢弃一个 clone 不析构队列；最后句柄析构剩余元素；接收过的元素不再由队列清理 |
| Result/Optional 组合 | `match`、`catch`、`try`、提前 return/break/continue、操作数求值中途退出、合成错误类型跨泛型实例复用 |
| 线程与句柄 | 借用 `&Channel[T]`、sink clone、多个生产消费任务、`Arc[Channel[T]]`、scope 的正常及提前退出清理 |
| 拒绝与保留 | E0701、E0704、缺 import、参数数量/类型、未处理 Result；嵌套 Heap、SendError 注解等 U0001；完整 Id 叶子与类型身份 |
| 原稿与回归 | 11 条原路径及模块图；两个 T10 使用固定输入比较确定结果；622 原稿差分、Core、自举固定点、种子与三平台 Seed/Native |

并发运行只断言 FIFO 对已确定入队序列的保证；多生产者的整体调度次序没有额外约定时，比较 ID 集合、数量与最终状态。阻塞测试通过受控通信建立先后关系并设置进程超时，避免睡眠决定成败。拥有值路径启用分配检查，记录 Drop 次数及语言规定的顺序。门禁强度沿既有策略；若实现触及所有权模型、ABI、runtime 或后端大改，再按 [分层验证规则](validation-tiers.md) 决定是否升级 Full。

## dyncaps80：能力属于擦除后的类型

后续直接目标为 [run_safety_combinations](../compiler/tests/p0/run_safety_combinations.yv)（哈希 `67d7bcc2804e`）以及 T-P2p 的 [v0.4](../history/v0.4/yavo-tests/concurrency/T-P2p.yv)、[v0.5](../history/v0.5/yavo-tests/concurrency/T-P2p.yv)、[当前](../yavo-tests/concurrency/T-P2p.yv) 三份同字节副本（哈希 `4eee0787b188`），合计 **4 / 2**。

[types.rs](../compiler/src/types.rs) 的 `dyn_with_caps/dyn_base/dyn_caps` 将接口本体与 Send、Sync 两个标记分别保存；能力不同的 Box 是不同类型，复用同一接口 C 布局与虚表。[check.rs](../compiler/src/check.rs) 的 `to_dyn` 在具体 Box 擦除为接口 Box 时验证实现关系与所要求能力：具体类型不满足 Send 报 E0701，不满足 Sync 报 E0702；包含 Heap 的能力证明仍为 U0001。能力后缀只能跟在接口名后，未知能力为 E0001。

已擦除值可去掉能力标记，不能凭运行时曾经装入的具体类型补回标记。`Box[I + Send + Sync]` 可降为单能力或无能力；`Box[I + Send]` 只证明 Send。Arc 的两个能力都要求内部同时 Send 与 Sync，因此 `Arc[含 Box[I + Send] 的结构]` 仍不能跨线程借用或移动；Mutex 与 Channel 则要求内部 Send。递归 visited 必须继续使用“完整类型、当前能力”二元键。

此批需保留接口虚调用、拥有指针、析构虚表和能力擦除后的单次释放，并补齐 Box/Optional/Result/Vec/struct/enum 与 Arc/Mutex/Channel 的组合合同。负面裁判使用 [errors_threads](../compiler/tests/p0/errors_threads.yv) 的 boxNotSend/unknownCap 及 [errors_thread_caps_nested](../compiler/tests/p0/errors_thread_caps_nested.yv)；其 Arc 的 Send 证明与 Sync 证明不能共用一次递归访问结果。

