# 下一批：作用域线程与结构化 Send/Sync

`shared77` 已接通 Rc/Arc/Mutex/Guard 与词法解锁。当前完整原稿接受 **357/394**，剩余 **37 路径 / 23 份不同源码字节**；最终编译器身份与复扫数字见[交付证据](../compiler/validation/shared77-delivery-2026-12-04.json)。下面的增量是完整源码依赖目标，实现后需复扫确认。

| 后续批次 | 完整功能范围 | 候选路径 / 不同源码 |
|---|---|---:|
| **threads78** | scope/spawn/Join、结构化 Send/Sync、scope 借用固定、整条输出锁 | **22 / 14** |
| channels79 | 有界 Channel、send/recv/close、SendError、队列与结果析构 | 11 / 7 |
| dyncaps80 | Box 接口对象的 Send/Sync 能力身份、构造校验与擦除 | 4 / 2 |

首错为 scope **25**、Channel **8**、能力后缀 `+` **4**。其中三个 Channel 原稿先遇到 scope，所以首错不能直接作为下一批收益。

## threads78 的直接目标

| 来源 | 路径数 | 完整原稿 |
|---|---:|---|
| 编译器原稿 | 6 | `modules/arena/main`；`run_arena`、`run_arena_resources`、`run_arena_sync`、`run_collections`、`run_threads` |
| 冷启动实验 | 8 | 第三、四轮 T06；第五轮 yavo-a/yavo-b 的 T06 final、首次快照与 work |
| 并发合同历史与当前副本 | 8 | T-P1p、T-P3、T-GP1 |

Arena、Id、共享句柄与锁已经具备，`run_arena` 的剩余依赖集中到作用域线程。原稿及模块图必须保持原字节；固定实验的历史首编与修复次数不因编译器升级重写。

## 三个必须分开的生命周期

**Scope 拥有线程记录。** 进入 scope 时先声明隐藏 owner，逆序清理时最后析构。正常结束、return、try、break、continue 都要等待线程，析构未领取结果并释放记录。线程借用的外层拥有值必须晚于 scope 清理。

**Join 是线性领取句柄。** `join()` 标记句柄已移动，第二次使用 E0402；领取结果设置记录的 taken 状态。Join 本身不释放记录，记录仍由 Scope 拥有。沿冻结 stage0 保留既有 Join 再移动、返回或存入容器的 U0001 边界。

**借用固定到 scope 结束。** spawn 的借用实参要求 Sync，sink 实参与返回值要求 Send，返回值不能携带借用。显式 join 后仍不解除 scope 的来源固定。临时拥有值与 scope 内新声明的来源报 E0705；已借出的外层值在 scope 内被移动或修改报 E0102。Copy 描述符和移入线程的 `Vec[str]` 保留实际文本来源，不错误固定已移动的容器槽。

生成每个 spawn 点的 typed args 与 worker thunk，参数只求值一次。worker 清理形参并释放参数包，结果由 Join 领取或 Scope 析构，二者只能发生一次。目标函数按现有函数实例化路径解析；任意方法、闭包和函数值 spawn 沿冻结边界处理。

## Send/Sync 判定

| 类型 | 结构要求 |
|---|---|
| 标量、String、Id[T] | Send 与 Sync；Id 不递归检查 T |
| Vec/Deque/Arena、Box、Optional/Result、tuple、struct/enum、Map/Set | 按能力递归内容；Map/Set 同时检查完整 key 与 value（Set 的 value 为 bool） |
| Slice、`&T` | Send 与 Sync 都要求 T:Sync |
| Rc、Guard、Join、Scope | 两者均不具备 |
| Arc[T] | 两者均要求 T:Send 且 T:Sync |
| Mutex[T]、Channel[T] | 两者均要求 T:Send |
| 动态接口 Box | 只承认显式擦除后的能力标记，留待动态能力批 |

递归 visited 键必须包含完整 Type 和正在检查的能力，不能用一次 Send 的访问记录替代 Sync 证明。冻结 stage0 对 spawn 中任意嵌套可变引用以及嵌套 Heap 先报 U0001；不把尚未表达的借用或 comparator capture 能力误判成永久 !Send。泛型 `T:Send/Sync` bound 与 Atomic 仍属于冻结 stage0 的未支持边界。

## 输出与验证

现有 selfhost 将一条插值 println 分成多次 write。线程批需先求值所有用户表达式，再用 `yv_out_lock/unlock` 包围完整输出；不能持有输出锁运行用户代码。可按程序是否实际包含 spawn 启用新路径，以保留旧接受源码的生成 C。

继续执行 Core、固定点、子集校准、622 原稿差分、三平台 Seed/Native；新增实际多线程原稿运行，覆盖自动等待、未领取拥有结果、提前退出、Guard 在线程内释放和输出语句完整性。只比较语言规定的输出顺序；调度顺序未规定时比较结果集合。是否升级 Full 按现有验证策略中的所有权模型、ABI、runtime 或后端大改规则判断。

实现裁判位于 [check.rs](../compiler/src/check.rs) 的 `scope_stmt_inner`、`spawn_expr`、`cap_ok`、`heap_thread_gap`、`consume`，[codegen.rs](../compiler/src/codegen.rs) 的 Scope/Spawn/Join lowering，以及 [yavo_rt.h](../compiler/runtime/yavo_rt.h) 的线程记录管理。优先复用 `errors_spawn_views`、`errors_thread_mutable_borrow`、`errors_threads`、`errors_thread_caps_nested` 的边界；runtime 已有底层接口。

## 本批发现对下一批的约束

Guard 的解锁时间是词法清理，不能用普通名称最后一次使用替代。冻结 stage0 对“Guard 尚未解锁却提前移动 Mutex”的个别路径检查过宽，shared77 保留 U0001；线程批不能绕开这条边界。共享类型参数也保留冻结推断限制，显式类型参数可用，能力检查不应顺带扩大泛型推断语义。
