# Yavo 最小标准库契约 v0.5

本文件把 v0.4 测试中的假设改成明确的设计决定，不表示库已实现。签名中的 `self`、`inout self`、`sink self` 分别表示借用、可变借用、消费接收者；构造器行是内建构造签名，不是新增的用户函数声明语法。`()` 是单位类型，没有返回箭头的函数等价于返回 `()`。

## 1. 导入、基础类型和默认值

prelude 提供 `Vec`、`Map`、`Set`、`String`、`Box`、`Rc`、`Arc`、`Arena`、`Id`、`Ordering`、`Utf8Error`，以及 `Copy`、`Eq`、`Ord`、`Drop`、`Send`、`Sync`。这些是类型和协议，不是自动分配操作。

`use std/m` 引入模块名 `m` 和它公开的类型名；模块函数仍写限定名。两个导入产生同名类型时，不自动选择，必须使用模块限定名。`use std/sync` 的类型包括 `Mutex`、`Guard`、`Channel`、`SendError`、`Join`；`use std/collections` 提供 `Heap`、`Deque`。

`int` 与 `i64` 是同一个类型，`byte` 与 `u8` 是同一个类型。`T.min/T.max` 是整数固有常量；类型定型支持上下文数值字面量，已有数值的类型转换必须显式。

`take` 的默认值是编译器认可的封闭集合：整数 0、浮点 +0、bool false、可选 none、空 String/Vec/Map/Set，以及各分量均有默认值的元组。用户类型不因字段有初始化表达式而自动拥有 `take` 所需默认值；Box、Rc、Arc、Mutex、Guard、Join 没有默认值。普通结构体未填写的可选字段默认为 none，其余字段必须有显式字段默认值或构造实参。

`take(&place)` 把旧值整体取出并原子地留下默认值；`replace(&place, value)` 返回旧值，保留位置始终有效；`swap(&a, &b)` 交换两个不重叠的可写位置。三者不绕过 A3/O4，不隐式克隆。容量为零的空容器可以不分配；集合字面量是“可能分配的显式构造”，不是要求空字面量必须向分配器申请内存。

## 2. Vec、切片和读取

```text
Vec[T]{}
fn len(self) -> int
fn push(inout self, value: sink T)
fn pop(inout self) -> ?T
fn reserve(inout self, capacity: int)
```

以上是接口概要。T 携带借用时，内建 `push/pop` 通过编译器来源契约保留相应来源；不能把这些概要当作用户函数绕过 `of`。`reserve` 保证总容量至少为 capacity，不改变长度；负数、容量乘法/指针跨度超界触发 P-CAPACITY，分配器失败触发 P-OOM。

`Vec[T]` 传给只读 `[]T` 形参时自动形成切片，不复制元素、不分配。`let s = v[0..v.len()]` 是显式形成局部切片的写法。v1 不支持可变切片；`[]T` 的 var 绑定不会增加修改数据的权限。切片传参复制描述符，不借用描述符槽位。

只读遍历 `for x in v` 取得只读元素访问；可写遍历 `for x in &v` 取得排他元素访问。其余权限及循环借用边界见 A2/A8。`[]T.toVec()` 在 v1 要求 `T: Copy`，复制元素，不自动深拷贝；非 Copy 元素显式逐项 `.clone()`。如果元素是 `str`，新容器仍借用文本。

## 3. Map、Set 和更新

以 `Map[String,V]` 为例：

```text
fn get(self, key: str) -> ?&V of self
fn getMut(inout self, key: str) -> ?&inout V of self
fn getCopy(self, key: str) -> ?V of self      // V: Copy；V 不带借用时来源约束消失
fn has(self, key: str) -> bool
fn len(self) -> int
fn set(inout self, key: sink String, value: sink V)
fn remove(inout self, key: str) -> ?V of self // 来源仅对 V 含借用时生效；不借住已移出的槽位
```

`set` 插入新键和值；已有键时保留原键和插入位置，释放传入的重复键及旧值，然后保存新值。`remove` 删除条目，释放条目拥有的键，返回拥有的值；不存在返回 none。返回值本身持有的外部借用来源保留，但不能返回已删除槽位的引用。`get` 返回的槽位借用和 `getCopy` 复制出的描述符来源不是同一层关系，由内建来源契约区分。

`Map[str,V]` 允许作为局部视图容器存在，写入合并键和值来源；仍不允许进入普通长期字段。`Set[String]` 查询接受 str；`add` 消费拥有键，`remove` 返回 bool。插入顺序固定，删除再插入位于末尾。

v1 的 `update` 限于不携带借用的 `V: Copy`：

```text
fn update(inout self, key: sink K, initial: V, f: fn(V) -> V)
```

回调不逃逸、恰好调用一次：已有键传旧值副本，否则传 initial。计算结果后保存；`initial` 是普通实参，总会按求值顺序计算，并不是惰性默认值。键为 String 时必须显式取得拥有的 String；不能把 str 隐式分配成 String。回调执行期间不得再次访问已经可变借用的 Map。

Map/Set v1 的键限于编译器内建 Hash+Eq 集合：整数、bool、byte、str、String、Id 和由支持元素组成的元组。String 与 str 的哈希按相同 UTF-8 字节计算。用户 Ord 不自动提供 Hash；float 不作为键。用户可扩展哈希协议不进入本轮。

## 4. 比较和排序

```text
enum Ordering {
    Less
    Equal
    Greater
}
```

`Ordering` 是 prelude 类型，支持 Eq/Ord，顺序为 Less < Equal < Greater。显式实现 Ord 的用户类型提供 `fn cmp(self, other: &Self) -> Ordering`；Eq 由 cmp==Equal 产生。只实现 Eq 时提供 `fn eq(self, other: &Self) -> bool`。普通比较不会为不同数值类型自动转换。

`sort()` 要求 Ord，`sortBy((a,b)=>bool)` 的 true 表示 a 应在 b 前，要求严格弱序。两种排序都稳定；错误比较器只能导致错误的排列、保留原序或 P-COMPARATOR，不得越界、破坏元素所有权或无限循环。验收检查元素多重集合保持、Sanitizer 和超时；不从“一个错误比较器未崩溃”推导一般安全证明。

浮点直接比较仍为 IEEE 语义，不实现 Eq/Ord。`totalCmp` 对同类型的所有位模式给出确定全序（负 NaN、负无穷、负有限数、-0、+0、正有限数、正无穷、正 NaN；同组 NaN 的符号/有效载荷按固定的位模式顺序区分），v1 用符号位翻转/取反后的无符号键实现；不启用 fast-math。

## 5. UTF-8、文件和系统输入

```text
struct Utf8Error {
    offset: int
}
String.fromUtf8(bytes: sink Vec[byte]) -> String ! Utf8Error
```

offset 是从 0 开始的第一个非法编码序列起点；结尾不完整序列报告该序列起点。成功可复用缓冲区，失败释放输入字节并返回错误；需要保留原字节时先显式 clone。调用被标记“可能分配”，不承诺无分配。

```text
enum fs.Error {
    Utf8(offset: int)
    Io(code: int)
    InvalidPath
}
fn fs.readText(path: str) -> String ! fs.Error
fn fs.writeText(path: str, text: str) -> () ! fs.Error
fn fs.writeNewText(path: str, text: str) -> () ! fs.Error
```

这是模块中的公开类型/API 展示法。匹配写 `err(.Utf8(offset))`，构造可写 `err(fs.Error.Utf8(offset: n))`。io.Error 具有对应 Utf8/Io 变体。内含 NUL 的路径返回 InvalidPath，不能截断后访问另一个路径。原生非 Unicode 路径 v1 暂不支持；文本输入编码错误不做替换。Windows 路径转换可能分配，读写均标记“可能分配”。

`writeNewText`（2026-11-22 自举驱动补充）独占创建新文件：目标已存在时返回 `Io`，
不截断已有文件，也不沿已存在的符号链接写入；硬链接指向的文件同样受保护。
创建与“必须不存在”的检查在 OS 打开操作中完成。它不提供整个写入过程的事务性：
创建成功后发生写入或关闭失败，返回错误，可能留下部分写入的新文件。`writeText` 保持覆盖语义。

```text
fn os.args() -> []str of static
```

启动时一次转换并验证，不能转换的参数在执行 main 之前输出启动错误并非零退出；每次调用 args 不分配。Unix 的原始字节参数和 Windows UTF-16 异常输入分别在其原生 runner 注入，不能把一平台的参数格式强塞给另一平台。

## 6. 析构和错误丢弃

`struct T: Drop` 的唯一方法为 `fn drop(inout self)`。用户不能调用该方法，也不能用它返回错误；先本体 drop，后字段自动清理，细则见 V10/V11。Rc/Arc 的 clone 只增加显式共享计数，不深拷贝对象；String/Vec 等的 clone 按对应类型深拷贝。没有自动循环收集，不保证共享环被释放。

`catch _` 丢弃拥有错误后再进入处理体；`catch _e` 保留到体结束。`let _` 明确消费并立即释放整个拥有结果；`let _name` 只抑制未使用警告。修复工具不能把这两种情况混同。

## 7. 并发最小接口

构造与签名：

```text
Rc[T](value: sink T) -> Rc[T]
Arc[T](value: sink T) -> Arc[T]
Mutex[T](value: sink T) -> Mutex[T]
fn Mutex.lock(self) -> Guard[T] of self
fn Mutex.tryLock(self) -> ?Guard[T] of self
Channel[T]{cap: positiveInt}
fn Channel.send(self, value: sink T) -> () ! SendError[T]
fn Channel.recv(self) -> ?T
fn Channel.close(self)
fn Channel.clone(self) -> Channel[T]
fn Join.join(sink self) -> T

enum SendError[T] {
    Closed(value: T)
}
```

Mutex 不是 Copy，也不 clone；当 T:Send 时 Mutex[T] 可 Send/Sync。Guard 不 Copy、不 Clone、不 Send、不 Sync，携带 Mutex 来源和锁许可；可在同线程传给 sink 参数，但不能进入普通持久字段。`lock` 阻塞，当前线程再次获取同一把锁触发 P-LOCK-REENTRANT；`tryLock` 不等待，锁被任何线程持有时返回 none。底层系统错误触发 P-SYSTEM，不伪装成正常竞争。

`with g = m.lock()` 将 Guard 的拥有权绑定到块；守卫内的字段/标量可写，但借用只在许可有效期间可用。`let _ = m.lock()` 立即释放，`let _g = m.lock()` 保留到作用域结束。Guard 的源 Mutex 在守卫活跃期间不能被移动或释放。

Channel[T] 的 T 必须 Send 且不携带借用；cap 必须大于 0，否则 P-CHANNEL-CAP。send 在缓冲区满时阻塞；关闭时返还原值 `err(.Closed(value))`。close 幂等，唤醒等待者；recv 先排空缓冲区，关闭且空时 none。Channel 是内部同步的拥有句柄，显式 clone 共享队列，Send/Sync 受 T:Send 约束；最后一个句柄释放后，队列中尚未取出的对象恰好释放一次。

spawn 的实际参数在父线程中按 V1 求值，移动的拥有值要 Send，默认借用要 Sync，inout 的排他借用要求目标可 Send。只读视图描述符可以直接复制，但底层拥有数据必须覆盖 scope。Join 由 scope 管理，不能逃逸；join 最多一次并消费句柄，丢弃句柄不使线程脱离。线程返回值要求 Send 且不携带借用。线程创建失败 P-THREAD-SPAWN；任一线程 panic 终止整个进程。

## 8. 诊断和分配查询

`yavo check --json <file>` 的主诊断用 code/severity/primary.line/primary.column；有关来源和冲突的位置放 secondary，不能因为测试只标主行而漏报关联位置。根因产生的级联错误标记 suppressed，不作为额外主错误。`yavo fix` 的每个候选包含稳定 id、完整编辑集合、影响说明、适用条件；应用任一候选后单独重跑 check。

`yavo allocations <function> --file <source> --json` 返回 `subject`、`status`、`operations`。status 是 `no_alloc`、`may_alloc`、`unknown` 之一；发现任何已知可能分配操作则 may_alloc，否则存在未知调用则 unknown，否则 no_alloc。parameters 和 callee 的操作分别记录。动态接口实现未知不能因接口方法体不可见就判 no_alloc。

查询和 verify 用例的 setup 是运行器场景要求，不是已经运行的日志。C 运行时锁定但未审计时标 trusted_pinned，不可改成 audited。

## 9. 系统接口：环境、文件身份、临时目录与同步子进程（2026-11-27）

以下是第49批新增公开接口，均由 std/os、std/fs 或 std/process 显式导入。字符串与参数切片均只读借用，不消费调用者的所有权。系统接口可能分配；os.host() 返回静态视图且不分配。

~~~text
enum os.Error { Utf8(offset: int), Io(code: int), InvalidArgument }
enum process.Error { Utf8(offset: int), Io(code: int), InvalidArgument }
fn os.env(name: str, fallback: str) -> String ! os.Error
fn os.host() -> str of static
fn fs.tempDir(parent: str, prefix: str) -> String ! fs.Error
fn fs.removeFile(path: str) -> () ! fs.Error
fn fs.removeDir(path: str) -> () ! fs.Error
fn fs.sameFile(first: str, second: str) -> bool ! fs.Error
fn process.run(program: str, args: []String, stderrOnly: bool) -> int ! process.Error
~~~

os.env 返回环境值的独立 String；只有变量不存在才复制 fallback，存在的空值保持为空。fallback 可含 NUL。变量名必须非空、不得包含 = 或 NUL，否则 InvalidArgument。POSIX 值中的无效 UTF-8 返回 Utf8 及首个无效字节偏移；Windows 使用 UTF-16 环境接口，无效 UTF-16 转换返回 Io 及原生错误码。该接口不修改环境；子进程继承调用时的环境。

os.host 按程序的编译目标返回 x86_64-linux、aarch64-linux、x86_64-macos、aarch64-macos、x86_64-windows 或 aarch64-windows。未知架构或系统对应分量为 unsupported。它不探测另一架构的模拟器，也不选择交叉编译目标。

fs.tempDir 在显式 parent 下原子创建一个唯一空目录，返回路径；不创建父目录，不选系统默认临时位置。parent 必须非空且不含 NUL；prefix 必须为 1–64 个 ASCII 字母、数字、_ 或 -，否则 InvalidPath。POSIX 创建权限为 0700；Windows 继承父目录的 ACL。名称唯一性由原子创建及冲突重试保证，不承诺名字不可预测。目录的生命周期由调用者管理，返回 String 的析构不删除目录。

fs.removeFile 删除文件目录项，不递归；POSIX 文件符号链接删除链接本身，Windows 使用 DeleteFileW 的原生文件链接语义。fs.removeDir 只删除空目录，不删除其内容；Windows 目录链接遵循 RemoveDirectoryW 的原生语义。目标不存在返回 Io，不会伪装成删除成功。路径内 NUL 返回 InvalidPath；其他失败保留原生系统错误码。

fs.sameFile 跟随符号链接比较文件身份（POSIX device/inode；Windows volume/file index），相同内容不代表相同文件。先验证两条路径不含 NUL，再按 first、second 顺序查询；某一步遇到不存在或中间路径不是目录立即返回 false，其他查询失败返回 Io。目录也可比较。该接口只观察当时的身份，不锁定路径，也不承诺随后写入与检查之间的并发原子性。

process.run 同步启动一个本地可执行文件，并等待退出。program 是明确的绝对或相对路径，不搜索 PATH、不调用 shell；Windows 不自动补 .exe。args 不含 argv[0]，每个元素是一个完整参数，空串、空格、引号、反斜杠和 Unicode 均保留。program 为空、program/args 含 NUL，或 Windows 转换后的命令行超过 32,767 个 UTF-16 单元（含终止 NUL）返回 InvalidArgument。Windows 参数编码对应 Microsoft C/CommandLineToArgvW 的引号与反斜杠规则；自行采用其他命令行解析规则的程序需要遵从该程序的参数约定。

子进程继承工作目录、环境与原生标准输入句柄；stderrOnly=false 时继承 stdout/stderr，true 时两种输出都直接写父进程的 stderr。父进程缓冲 stdout 在启动前刷新。没有输出捕获、大小限制、超时、异步任务、shell 展开或环境覆盖；调用者应在外层决定这些策略。Windows 仅继承本次显式列出的三个标准句柄，父进程不存在有效标准句柄时返回系统错误。POSIX 使用 fork/execve，启动错误经 close-on-exec 管道返回，子进程正常退出 127 不会被误判为启动失败。

成功返回值是原始正常退出码（POSIX 0–255，Windows 无符号 32 位值）；POSIX 被信号终止时成功返回 -signalNumber。创建或等待失败返回 Io，非零正常退出仍为成功 Result。参数借用持续到同步调用完成。所有路径转换、参数缓冲、进程/线程句柄和错误管道由运行时释放。

平台行为依据：[CreateProcessW](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessw)、[Windows 参数解析](https://learn.microsoft.com/en-us/cpp/c-language/parsing-c-command-line-arguments)、[显式继承句柄列表](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute)、[GetEnvironmentVariableW](https://learn.microsoft.com/en-us/windows/win32/api/processenv/nf-processenv-getenvironmentvariablew)。

## 10. 带环境、文件流与期限的子进程（2026-12-05，第 28 批）

这是自举编译器第一个 stage0 没有的标准库接口，由 `use std/process` 导入，验收见 [process87](../selfhost/tests/process87/CONTRACT.md)。

~~~text
fn process.runWith(program: str, args: []String, env: []String, stdinPath: str, stdoutPath: str,
                   stderrPath: str, timeoutMs: int) -> process.Exit ! process.Error
// process.Exit 是只读的 Copy 值：
//   code: int        正常退出状态；没有正常退出（信号、超时）时为 -1
//   signal: int      POSIX 终止信号；否则为 0
//   timedOut: bool   期限到达，子进程组已被终止
//   elapsedMs: int   从启动到收回子进程的单调时钟毫秒数
~~~

program 与 args 的规则同 `process.run`：明确路径，不搜索 PATH，不经过 shell，args 不含 argv[0]，每个元素原样成为一个参数。env 是子进程的完整环境：每项形如 `NAME=VALUE`，名字非空，值可以为空；父进程的环境一项也不继承，包括 PATH。Windows 上的程序通常需要 `SYSTEMROOT`，调用者应自己放进 env。

三个流都是文件路径。stdinPath 只读打开；stdoutPath、stderrPath 创建或截断。空串表示空设备（读到即 EOF，写入丢弃，不创建文件）。stdoutPath 与 stderrPath 是同一个非空字符串时共用一个打开的文件，两路输出按写入顺序交错。打开顺序是 stdin、stdout、stderr，任一失败返回 Io，不启动进程：stdin 失败不会创建任何输出文件；程序启动失败时，已打开的输出文件保留为空文件。

timeoutMs 为 0 表示不设期限，必须非负。子进程是自己的进程组组长（POSIX）或独占一个 job（Windows）。期限到达时整个组/job 被终止，返回 timedOut=true、code=-1、signal=0；调用返回前，组/job 里仍在运行的进程（例如子进程留下的孙进程）也会被终止，所以调用不会留下后台进程。子进程以默认 SIGPIPE 处置和空信号屏蔽启动。

InvalidArgument：program 为空或含 NUL；任何参数、环境项或路径含 NUL；环境项为空、没有 `=` 或名字为空；timeoutMs 为负；Windows 命令行超过 32,767 个 UTF-16 单元或参数无法转成 UTF-16。Io 携带原生错误码：打开流文件、建立进程/作业、启动或等待失败。非零退出、信号和超时都不是错误，而是成功返回的 Exit。

process.Exit 不能构造、不能赋值字段、不能比较，也不能作 Map 值；`process.Exit` 作为类型名需要导入 std/process。

## 11. 二进制文件、单层目录、替换与当前可执行文件（第 29 批）

~~~text
fn fs.readBytes(path: str) -> Vec[byte] ! fs.Error
fn fs.writeBytes(path: str, data: []byte) -> () ! fs.Error
fn fs.createDir(path: str) -> () ! fs.Error
fn fs.rename(from: str, to: str) -> () ! fs.Error
fn os.currentExe() -> String ! os.Error
~~~

`readBytes` 返回拥有的字节向量，保留 NUL、任意非 UTF-8 字节和行结束符，空文件对应空向量。`writeBytes` 借用字节切片并按原样写入，打开、覆盖及写入失败语义与 `writeText` 相同。两个接口都支持空文件。

`createDir` 要求父目录已存在，目标名已存在时返回 Io；POSIX 权限为 0700（受 umask 约束），Windows 继承父目录 ACL。`rename` 通过单次原生重命名把源移动到目标，同一文件系统内可以替换已有普通文件（POSIX rename、Windows MoveFileExW + MOVEFILE_REPLACE_EXISTING）。不做跨卷拷贝，文件系统或权限拒绝时返回 Io。重命名提供目录项替换，不提供断电持久性。以上四个 fs 接口先检查路径内 NUL，遇到 NUL 返回 InvalidPath。

`currentExe` 返回当前运行映像的绝对 Unicode 路径，由操作系统提供，独立于调用者给的 argv[0]。Linux 读取 /proc/self/exe，macOS 使用 _NSGetExecutablePath 与 realpath，Windows 使用 GetModuleFileNameW。路径查询失败返回 Io，POSIX 路径的非法 UTF-8 返回 Utf8 及首个错误偏移。

### Checked replacement of a regular text file

`fs.fileStamp(path: str) -> String ! fs.Error` returns an opaque identity and metadata stamp for a regular file. A symbolic link, directory or special file fails. Keep the stamp and the original bytes together. Stamps are host-specific and only meaningful for comparisons on that filesystem.

`fs.replaceChecked(path: str, stamp: str, expected: str, replacement: str) -> () ! fs.Error` compares the stamp and the exact original bytes, refuses read-only and multiply linked files, writes and flushes an exclusive sibling, rechecks the directory entry and atomically replaces it. POSIX preserves the permission bits. Windows uses ReplaceFileW. A failed validation leaves the source untouched. The last identity check and rename are separate OS operations; callers sharing a directory with an uncoordinated renamer must serialize those directory-entry changes themselves.
