# 下一阶段：共享所有权、锁守卫与作用域线程

只读规划；依据 `arenaid76` 完成 Core 的最终 stage2 差分（new compiler SHA256 `66f13aee1021b65e32d0dc1feffe8f1ea757d5642a27730625c84eded1b6a421`，交付索引 `compiler/validation/arenaid76-delivery-2026-12-03.json`）、冻结 Rust checker/codegen/runtime 和原稿全文。没有改编译器、测试或 runtime。以下增量是按完整原稿依赖分组的实施目标，需实现后扫描确认。

## 1. 先做 shared77，再做线程生存期

最终 stage2 接受 **345/394**，剩余 **49 路径 / 29 份不同源码字节**。首错包括 std/sync、scope 和 Box 能力后缀，但“并发”不是一个同质任务。去掉注释后按实际依赖可分成四个互斥组：

| 建议批次 | 功能闭环 | 候选路径 / 不同源码 | 完整原稿目标 |
|---|---|---:|---|
| **shared77（下一批）** | Rc/Arc/Mutex/Guard、clone/lock/tryLock、with、指针投影与守卫来源 | **12 / 6** | `run_sync_local`；T-P4p、T-P6p、T-V5、T-GP5 及历史副本 |
| threads78 | scope/spawn/Join、结构化 Send/Sync 判定、借用固定到 scope 末尾 | **22 / 14** | `run_arena`、`run_arena_resources`、`modules/arena/main`、`run_collections`、`run_arena_sync`、`run_threads`、各轮 T06、T-P1p/T-P3/T-GP1 |
| channels79 | 有界阻塞 Channel、send/recv/close、SendError[T]、队列析构 | **11 / 7** | `run_channels`、`panic_channel_cap`、第三/四轮 T10、T-P5p/T-GP3/T-GP4 |
| dyncaps80（可并入 threads78） | `Box[I + Send (+ Sync)]` 类型身份、构造校验、嵌套能力传播 | **4 / 2** | T-P2p 三副本、`run_safety_combinations` |

以上 12+22+11+4=49；不同源码计数不能替代模块图口径。shared77 只涉及确定性的引用计数与锁生存期，先交付可减少线程调度与借用来源同时出错的调试成本。若希望一次推进多批，可连续完成 shared77 与 threads78，但各有独立冻结点和门禁。仅增加语法解析无法交付这 34 个目标。

## 2. shared77 的类型与所有权合同

runtime 无需新设计：`compiler/runtime/yavo_rt.h` 的 `yv_hdr_alloc/free`、`yv_rc_retain/release`、`yv_arc_retain/release`、`yv_mutex_lock/try_lock/unlock` 已包含 POSIX pthread 与 Windows SRWLOCK 分支。Rc/Arc/Mutex 都是指向内容的指针，前面共用一个 yv_hdr；Guard 是锁住期间的同一内容指针。

| 类型 | Copy / cleanup / clone | 读取和修改 |
|---|---|---|
| Rc[T] | 非 Copy；最后一个引用 drop T 再 free header；clone 只增加非原子计数 | 字段/索引/普通方法透明解引用；任何写入 E0101 |
| Arc[T] | 非 Copy；原子计数；最后一个引用 drop T；clone 不要求 T 可克隆 | 同 Rc；Arc 本身不提供写权限 |
| Mutex[T] | 非 Copy、独占 owner、无 clone；drop T 并销毁锁 | 不透明投影为 T；只能 lock/tryLock |
| Guard[T] | 非 Copy；drop 只 unlock，不 drop T；无 clone | 本地拥有 Guard 可修改；普通借用参数与只读 pattern/loop binding 不传递写权限；inout 参数可修改 |

`Rc(v)`、`Arc(v)`、`Mutex(v)` 消费 v；unit 是 E0001，含借用的内容是 E0301。Rc/Arc 无需 import，Mutex/Guard 必须在该源文件 `use std/sync`。构造与普通用户同名声明的 precedence 按现有 `constructor-guard-annotation.yv` 合同保留，不能笼统把 Guard 名称全部保留为内建。

Guard 必须满足 `Guard[T] of mutex`：`lock` 返回的借用来源是实际 Mutex/Arc 的 owner；`tryLock` 返回 ?Guard 同样保存。`with g = m.lock()` 增加词法绑定，退出块必须释放，包括 return/try/break/continue。把由 g 取得的 str/元素地址保存到块外是 **E0703**；移动 mutex 时仍有 Guard 是 **E0102**。普通 `let g = m.lock()` 也持锁直到其作用域结束；`let _ = m.lock()` 立即解锁。不要将最后一次名称使用当成解锁时间。

运行边界：同线程第二次 lock 必须 `P-LOCK-REENTRANT`，tryLock 在任何竞争（含同线程）下返回 none；不能靠测试超时当作锁错误处理。

### shared77 的代码入口

- `model.yv`：追加 Rc/Arc/Mutex/Guard 的 BasicType；`SourceFile.importsSync`；With statement。完整 child 复用 `types.unary`，Id 的 leaf 规则不变。
- `parser.yv`：State/importItem/parseFile 补逐文件 importsSync；typeAtom/collectionType 解析四种类型；primary/call 沿普通 Rc/Arc/Mutex 调用进入 constructor lowering；parseStatement 接 `with name = init { ... }`。
- `types.yv`：resolveInner + resolveNamed 的 import/arity 校验；isCopy、needsDrop、cloneable、cloneBlocker、carriesBorrow、containsRefMut、describe、cType。**Rc/Arc 的 clone 不递归检查 T 的 Drop 或 cloneable**；Guard 自身 carriesBorrow=true。透明指针布局不引入 by-value 类型环。
- `codegen.yv`：借用和位置入口 `memberType/derefValue/receiverType/placeOf/receiverPlace/checkPlaceAccess` 需要同一套 pointer-kind 判别，不应到处把 Box 条件直接放宽；Rc/Arc 是只读，Guard 是拥有的独占权限但有锁来源。`callValue/methodValue/methodResultType` 接构造/clone/lock/tryLock，`declarations/lifecyclePrototype/dropName` 接类型化 helper，`emitStatement/emitBlock/cleanLocals/storeBorrow` 接 with。
- 裁判：`check.rs::sync_new`、`with_stmt`、`read_only_ptr/unbox`、`method_call` 的 SyncClone/Lock 分支、`ref_mut_writable`、`store_loans` 的 E0703；`codegen.rs` all_syncs lifecycle 与 SyncNew/Lock/SyncClone。

优先使用现成 negative 原稿拆出第一错误合同：`errors_sync_local.yv`、T-P4（Guard 借用逃逸）、T-P6（Guard 跨线程，在线程批保留 U0001 直到可检查）、T-V5/T-GP5。正向合同覆盖同一 Rc/Arc 的最后引用析构、guard sink 转移、提前退出 unlock、Arc[Mutex[aggregate]]、经 Guard 修改 Arena/Vec 的完整来源链。

## 3. threads78 的关键机制

runtime 的 `yv_spawn/yv_join_wait/yv_drop_Scope` 已完成线程、等待和 join record 释放。编译器必须补上三个独立状态：

1. **Scope owner。** 进入 scope 首先声明隐藏拥有值 yv_scope，使逆序清理时它最后析构。所有未显式 join 的线程在正常结束、return、try、break、continue 都先等待，然后 drop 未领取结果并释放 records。线程借用的外层数据在 scope 外，因而比隐藏 owner 更晚释放。
2. **Join 线性句柄。** Join[T] 非 Copy 但不拥有 record；record 属于 scope，Join 本身无 drop。`h.join()` 标记 local moved，第二次 E0402；领取结果设置 record.taken，不重复析构。stage0 仍禁止移动/返回/装入容器一个既有 Join，报 U0001；不要开放这个缺少 lifetime 的语法。
3. **固定的 scope 借用。** spawn 的 borrowed 参数需 Sync、sink 参数需 Send；result 必须 Send 且不含任何 borrowed view。把借用来源存入隐藏 scope local，**join 后仍不解除**。读取非 Copy 参数保留 storageBorrow；Copy descriptor 或 sink Vec[str] 只保留其实际文本来源，不固定已移入线程的原容器槽。临时 owner、scope 内才声明的 owner 都 E0705；scope 内修改/移动已借出的外层值 E0102。

`Local` 新增 pinned/作用域身份，`Generator` 新增 threadScopes/worker definitions；隐藏 local 的来源复用 `sourceState/restoreSources/joinSources/sourcesGrew/recordExit/replayBody`，必须在 replay 的手工 Generator 构造处一起复制。普通 NLL 的 `lastNameUse` 不能终止 scope loan。模块函数 `spawn graph.transfer(g)` 需要沿现有模块解析成为具体 function instance；stage0 不支持任意方法/闭包/函数值 spawn。

发射先解析/实例化目标函数，再复用 `checkedCall` 的参数求值/临时 owner 保持规则；不能为了得到参数再真的发射一次普通调用。每个 spawn 点生成 typed args + worker thunk；每个结果类型生成 join record。worker 写 result、清理形参、free args；result 清理由 join 领取或 Scope drop 二选一。无返回值 record 用占位字节。

### 必须同步落地的 Send/Sync 判定

| 类型 | Send / Sync 结构规则 |
|---|---|
| scalar、String、Id[T] | 都可；Id 不查看 T |
| Vec/Deque/Arena、Box、Optional/Result、tuple、struct/enum | 递归内容；Map 同时查完整 key 与 value |
| []T、&T | 两种能力均要求 T:Sync |
| &inout T | stage0 理论按能力递归，但 spawn 遇到任意嵌套 mutable reference 都先 U0001 |
| Rc、Guard、Join、Scope | 两者都 false |
| Arc[T] | 两者都要求 T:Send 且 T:Sync |
| Mutex[T]、Channel[T] | 两者都要求 T:Send |
| Box[interface] | 只看显式 erased capability flags，默认都没有 |

递归 visited 必须是 `(完整 Type, 检查 Send 还是 Sync)`；同一次 Arc 检查里 Send 的已访问记录不能替代 Sync 证明。Heap 的 comparator captures 没有公开能力参数，冻结 stage0 对任何嵌套 Heap 跨线程先给 **U0001**，不能只检查元素后放行，也不要把它变成永久 !Send 的 E0701。

源码裁判 `check.rs::scope_stmt_inner/spawn_expr/cap_ok/heap_thread_gap/check_not_borrowed/consume`，runtime thread section。既有 `errors_spawn_views.yv`（7 个 lifetime 边界）、`errors_thread_mutable_borrow.yv`（泛型 tuple 不能绕过独占借用）、`errors_threads.yv`、`errors_thread_caps_nested.yv` 应作为裁判。

### 线程批还有一个现成缺口

selfhost 的输出 lowering 当前由 `messageWrites` 把一条 println 拆成多次 `yv_out_*`，没有 `yv_out_lock/unlock` 外层包围。runtime 虽对每次 write 加锁，仍允许同一条插值输出的片段与别的线程交错。按 stage0：先计算所有表达式，再获取输出锁，输出完整一条语句后解锁。保留旧接受程序 C 不变时，可按程序实际包含 spawn 的注册标记启用。不能先锁输出再运行用户表达式（用户函数、锁、I/O 都可能阻塞）。现有 driver/bootstrap 没有 -pthread 特殊分支；沿用冻结工具链和 stage0 参数，三平台原生运行验证实际链接，无需猜测新增链接标志。

## 4. 后续两组不要混进第一批

Channel 是单独的所有权协议：send 成功把 T 交给队列，关闭后返回拥有 T 的 `SendError[T].Closed`；recv 为 ?T，close 唤醒双方，最后一个 handle 析构需丢队列中剩余所有值。现有 runtime 已有 `yv_chan_*`，但编译器需要合成 nominal SendError enum、Result[(),E]、drop callback 与 `.clone` handle 语义。T10 才会因此完整通过。

动态能力不是泛型 bound 的普遍放开。`Box[I+Send]` 与 `Box[I+Send+Sync]` 必须在 Type 身份中可区分、构造时检查具体实现；可擦除承诺，不能无依据升级。当前 Type.Dyn.decl 只有 interface id，same 和转换路径需要额外 flags；legacy `Box[I]` 的 helper 名称保持稳定。`types.checkBounds` 中的泛型 `T: Send/Sync` **冻结 stage0 自身仍 U0001**，不应在此批改变语言合同。`Atomic` 目前同样只是 stage0 的保留但未支持内建名，不在这 49 份原稿需求里。

## 5. 门禁收口

shared77 先锁定 12 原稿和上述生命周期合同，继续 Core + subset + 622 原稿旧接受 C/诊断差分 + 三平台 Seed/Native。threads78 增加真实多线程完整原稿运行，重点是 auto-join/未领取拥有结果/提前退出/guard 同线程析构/输出语句完整性，使用固定输出或排序后的集合验证，不把未规定的线程调度顺序写成 golden。runtime 不变时不需要把整批扩大成 runtime 重写或性能实验；并发语义变更是否触发 Full 按仓库现有升级规则决定。
