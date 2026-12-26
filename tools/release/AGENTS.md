# Yavo 语言参考 · 离线版 / Agent guide

要写一个小型命令行程序，先创建 `main.yv`，写 `fn main() { println("Hello, Yavo!") }`，然后检查、运行、对照期望输出。以压缩包中 `VERSION` 的版本和提交为准。本文不需要仓库、在线文档或包管理器。

**查标准库**：在本文件末尾的 [Embedded std API](#embedded-std-api) 按 `### std/模块名` 搜索。该索引来自这版编译器嵌入的普通 Yavo 源码，不是支持承诺，也不适用于所有旧包。只需导入，不要复制库源码。

## 从 0.6.0-rc.2 迁移

- 并排安装到新的 `YAVO_HOME`；将它的 `bin` 放在 PATH 前面。回退时恢复旧的两项设置；不覆盖旧包。无网络时可提供与锁定哈希匹配的 Zig 原始归档。
- 新版支持原生 `test` 和只读 `fmt`；老包不支持。不要用 `yavo fmt main.yv > main.yv`，shell 会先清空输入。测试会运行项目中的程序，不是沙箱。
- 流式输入请通过 `input.open` / `input.stdin` 构造；处理读取错误、短读和 EOF，不访问内部字段。回环 HTTP 使用类型化对象，不交换裸句柄。这些是候选接口，不是既往 RC2 的兼容承诺。

## 先跑通一条路径

- **只检查源码**：在解压目录执行 `./yavo check hello.yv`（Windows PowerShell：`.\yavo.exe check hello.yv`）。检查不需要 Zig，也不会运行程序。
- **构建和运行**：需要配套的 Zig。先校验下载包，在解压目录执行 `sh install.sh` 或 PowerShell 的 `.\install.ps1`。安装器会复用已校验的 Zig，否则默认联网下载。不要把“参考文档可离线读”理解成压缩包内含 Zig。
- **定位命令**：默认安装后在 shell 执行 `export PATH="$HOME/.yavo/bin:$PATH"`；PowerShell 使用 `$env:Path = "$env:USERPROFILE\.yavo\bin;$env:Path"`。自定义安装目录时，在新终端也要设置同一绝对路径的 `YAVO_HOME`，并把它的 `bin` 加到 PATH。安装器拒绝覆盖已有编译器。
- **确认环境**：`yavo --version`、`yavo toolchain status`、`yavo run hello.yv`。最后一条应输出 `Hello, Yavo!`。`status` 只检查工具路径，不等于成功编译。

下面在自己的项目目录执行，假设 `yavo` 已在 PATH。每组示例的 `example=` 是建议保存的相对路径，不是源码的一部分。只编译入口，导入的文件会自动加入。

| 目的 | 命令 |
| --- | --- |
| 检查，供 Agent 解析 | `yavo check main.yv --json` |
| 构建并运行 | `yavo run main.yv`，程序参数放在 `--` 后，例如 `yavo run main.yv -- input.txt` |
| 生成优化后的可执行文件 | `yavo build main.yv --release -o app`（Windows 输出用 `app.exe`） |
| 仅输出 C 源码 | `yavo emit-c main.yv -o main.c` |
| 运行项目自测（支持该命令的版本） | `yavo test`，当前目录下的 `*_test.yv` 写成普通 `fn main()`；`--json` 输出每项结果 |
| 排版（支持该命令的版本） | `yavo fmt main.yv` 只输出到 stdout；`yavo fmt --check main.yv helper.yv` 只查看格式差异 |
| 查本版本选项和目标平台 | `yavo --help`；公开命令名是 `yavo`；`--version` 报告内部编译器、Zig 与运行时标识，不是发行标签。包版本与源码提交看已校验的 `VERSION` |

## 1. 语法与输入输出

- 换行结束语句，不写分号；块必须有 `{}`；注释只有 `//`。`let` 不可重新赋值，`var` 可赋值。
- 入口固定 `fn main()`。有返回值的函数、方法和块体闭包必须显式 `return`；`if` 是语句，按条件取值用 `match`。单表达式闭包写 `(a, b) => a < b`。
- `int` 是 i64；`byte` 是 u8。转换显式写 `int(x)`、`f64(n)`。整数溢出、除零、越界会 panic；回绕加减乘为 `+%`、`-%`、`*%`。
- `for i in 0..n`、`while cond`、`loop`，配合 `break`/`continue`。`for x in xs` 只读；`for x in &xs` 才可写，循环体不能再直接访问被可变遍历的容器。
- 字面量是 `str`；拥有字符串用 `"text".toString()`。插值写 `"${x}"`；**字面的 `${` 必须写 `"\${"`**。`\n`、`\t`、`\\`、`\"` 是转义。
- 插值仅直接传给 `print/println/eprintln/panic/assert/format`；输出直接写，构造字符串用 `format("${x}")`，会分配。`"${x:.2}"` 要求浮点值。

**示例 A：读入数字。** 保存后执行 `yavo run numbers/main.yv`，从标准输入读到 EOF。输入 `3 1 2` 加换行，输出 `6 3`（总和、数量）。空输入输出 `0 0`。示例用 `?? return` 提前结束，遇到非整数不会报错；需要拒绝非法输入的工具应明确报错并返回非零状态。

```yv example=numbers/main.yv
use std/{io, os}

fn main() {
    let text = io.readAll() catch e {
        eprintln("${e}")
        os.exit(1)
    }
    var nums: Vec[int] = []
    for word in text.fields() {
        let n = word.parseInt() ?? return
        nums.push(n)
    }
    nums.sort()
    var sum = 0
    for n in nums { sum += n }
    println("${sum} ${nums.len()}")
}
```

## 2. 类型、集合和错误

- 类型参数用 `[]`：`Vec[T]`、`Map[K, V]`；元组为 `(int, String)`，用 `.0/.1`。结构体构造 `Point{x: 1}`；方法写在结构体内，修改方法声明 `inout self`。
- 字段默认值 `field: T = 常量`，限数字、布尔、字节、无插值字符串字面量（String 字段）、`none`、`[]`、`[:]`。省略可选字段默认为 `none`；其他字段须显式给值或声明默认值。
- `?T`：`some(x)`/`none`，用 `if let`、`while let`、`??` 或穷尽 `match` 处理；没有 `unwrap`。`??` 只在缺失时求右侧。
- `T ! E`：成功直接 `return value`，失败 `return err(error)`。调用处用 `try f()`、`f() catch e => value`、`f() catch e { return }`，或 `match` 的 `ok(v)/err(e)`。块式 catch 必须离开。`try` 仅用于返回相同错误类型的函数，不能在 `main` 用。

| 常用操作 | 当前写法 |
| --- | --- |
| Vec | `var v: Vec[int] = []`；`push`、`pop -> ?T`、`len`、`v[i]`、`v[i] = x`、`v[a..b]`、`contains`、稳定 `sort/sortBy` |
| Map | `var m: Map[String, int] = [:]`；`get -> ?&V`、`getMut -> ?&inout V`、`getCopy -> ?V`（V: Copy）、`has`、`set`、`remove -> ?V` |
| Map 键 | `get/has/remove` 等查询直接收 `str`；`set/update` 消费拥有的 `String` 键；`m.update(key, 0, (n) => n + 1)` |
| Set | `var s = Set[int]{}`；`add` 消费元素、`has`、`remove -> bool`、`len`；按插入顺序只读遍历 |
| 文本 | `lines/fields/split` 返回 `Vec[str]`；`trim` 返回视图；`parseInt -> ?int`、`parseFloat -> ?f64`；`toLower/toUpper` 返回 String |
| 字节转文本（实验候选） | `String.tryTakeUtf8(&bytes)` 成功接管缓冲、清空向量；失败保留原向量并返回首错偏移。旧 `String.fromUtf8(bytes)` 仍在成功和失败时都消费输入。 |
| 拼接 | `var out = String{}`；`out.push(text)` 只读实参；字符串集合 `join(",")`，数字先 `format` |

`s.len()`、`s[i]`、`s[a..b]` 按 UTF-8 字节；切片边界必须是字符边界。字节 `'a'` 打印为数字 97，要输出一个 ASCII 字符用单字节切片。`String` 可直接与 `str` 比较。整数和字符串支持 Ord；浮点不满足 Ord，排序用 `v.sortBy((a, b) => a.totalCmp(b) == .Less)`。

### 比较元组（E0501）

- **泛型约束**：如果所有成员都满足协议，元组可满足 `Eq/Ord`。
- **运算符**：当前版本不支持元组的 `==`、`!=` 或排序比较。在泛型实例中也一样。
- **Map 键和 Set 元素**：需内建哈希支持，有符号与无符号整数（含 `byte/u8`）、`str`、`String`、`Id[T]` 可以；元组、布尔、浮点不行，给类型加 `Eq/Ord` 不会开启哈希。双列键可用 `Map[String, Map[String, int]]`，分别查询两列，避免分隔符拼接碰撞；另存顺序列表可以按首见顺序输出。

把左右表达式各求值一次，保存后再逐项比较。以下程序保存为 `tuple-compare/main.yv`，执行 `yavo run tuple-compare/main.yv`，依次输出 `left`、`right`、`true`。每行出现一次；`&&` 只在第一项相等时比较第二项。

```yv
fn readKey(label: str) -> (int, String) {
    println(label)
    return (7, "east".toString())
}

fn main() {
    let left = readKey("left")
    let right = readKey("right")
    println(left.0 == right.0 && left.1 == right.1)
}
```

### 常用组合

- `use std/{fs, io, os}` 后，`let args = os.args()` 的下标 0 是程序名。先检查 `args.len()`，第一个用户参数才是 `args[1]`。需要保存时用 `args[1].toString()`。
- `let text = fs.readText(path) catch _ { return }` 读 UTF-8 文本。非法 UTF-8 返回读错误，不会自动替换为 U+FFFD；UTF-8 BOM 会保留，若你的文件格式禁止 BOM，需自行检查。按字节识别 CR/LF 时可比较 13/10。`fs.writeNewText(path, text)` 只创建新文件；`fs.writeText(path, text)` 可以替换已有内容。两种写入都要处理错误。`io.readLine()` 也可能失败，处理错误后还要区分读到一行和 EOF（`none`）。
- **限长读取（实验版）**：`use std/{fs, io}` 后，用 `fs.readTextLimited(path, 1048576)` 读最多 1 MiB 的 UTF-8 文件、`fs.readBytesLimited(path, 1048576)` 读原始字节、`io.readAllLimited(1048576)` 读 UTF-8 标准输入。上限按字节计，恰好到上限且已到 EOF 可成功；上限为 0 时只接受空输入。
- **复用读行缓冲（YV-D1 实验）**：标准输入可用 `io.readLineInto(&line)`，成功有行返回 `true`，EOF 返回 `false`，错误仍须处理。LF 结束一行，仅去掉 LF 前的 CR，保留无末换行的最后一行。缓冲区重复使用并按需扩容，错误或 EOF 后为空；上一行的借用必须在下次读取前结束。
- 文件读取的错误类型是 `fs.ReadError`，标准输入是 `io.ReadError`。用 `match` 区分 `err(.TooLarge)`（超限，不返回截断内容）和 `err(.InvalidLimit)`（负上限）。文本超限优先于 `err(.Utf8(offset))`；后者的偏移从 0 开始。另用 `err(_)` 处理其余错误。
- **计数**：`var counts: Map[String, int] = [:]`。每读到一个 `str` 类型的 `word`，调用 `counts.update(word.toString(), 0, (n) => n + 1)`；缺失时先取 0 再加 1。查询用 `counts.getCopy("key") ?? 0`；遍历用 `for key, count in counts { println("${key} ${count}") }`。
- **自定义错误**：声明 `enum Issue { Bad }`。函数 `fn parse(s: str) -> int ! Issue` 中，先写 `let n = s.parseInt() ?? return err(.Bad)`，下一行 `return n`。调用者可用 `let fallback = parse("x") catch _ => 0`，或者在同类错误返回函数中用 `let n = try parse(s)`。
- `use std/collections` 提供 `Deque[int]{}`（`pushBack`、`popFront` 等）和 `Heap[int].by((a, b) => a < b)`（`push`、`pop`；这个比较器会先弹出最小值）。`pop` 类操作可能返回 `none`。闭包只用于支持它的调用，如 `sortBy`、`update`、`Heap.by`；不要假定任意函数都能接收闭包。
- **词法路径（实验版）**：`use std/path` 后，`path.baseName(p)`、`path.parent(p)`、`path.extension(p)` 都返回借用自 `p` 的 `str`；扩展名不带点，`.env` 没有扩展名。三平台只把 `/` 当分隔符，不解析 Windows 原生路径，不规范化 `..`，也不验证文件系统路径。
- **移除字面前后缀（实验版）**：`use std/strings` 后，用 `strings.stripPrefix(text, prefix)` 或 `strings.stripSuffix(text, suffix)`。只移除一次且区分大小写；不匹配返回 `none`，整个字符串被移除时返回 `some("")`。结果只借用 `text`，需要独立存放时用 `.toString()`。
- **惰性文本游标（YV-D1 实验）**：用 `std/iter` 的 `Cursor{}`，再调用 `strings.nextLine(text, &pos)` 或 `strings.nextSplit(text, sep, &pos)`。返回借用的 `?str`，不建临时列表；一个游标只用于同一输入和分隔符。旧 `lines()`、`split()` 保持原行为。
- **JSON 字符串（YV-D1 实验）**：`use std/json` 后，`json.encodeString(text)` 生成带引号的字符串 token，`json.decodeString(token)` 解一个 token；错误含从 0 开始的字节偏移。不是通用 JSON 文档解析器。
- **流式标准输出（YV-D2 实验）**：`io.writeAll(text)` 立即写到标准输出，保留此前输出的顺序，返回 `() ! io.Error`。写失败前的字节可能已到达接收端；不要从头重试同一记录。
- **JSON 值（YV-D2 实验）**：`json.parseValue(text, maxDepth)` 验证恰好一个值，返回输入中的半开字节范围；`json.selectObject(text, fields, maxDepth)` 严格验证整个对象，按字段顺序返回范围，缺失为 `(-1, -1)`，同名键取最后一次。深度 0–128，根容器算一层，错误偏移从 0 开始。数字保留原文，不转浮点；字符串可再用 `decodeString` 解码。
- **CSV 写出（YV-D2 实验）**：`use std/csv` 后，`csv.encodeRow(cells)` 生成带 LF 的一行，`csv.writeRow(cells)` 通过 `io.writeAll` 写出并传递错误。引号按 CSV 规则转义，字段内容不改写；不要把不可信文本的 CSV 转义等同于电子表格公式防护。
- **同名字段简写（YV-D2 实验）**：`Point{x, y: 0}` 等同于 `Point{x: x, y: 0}`。简写需要作用域内有同名值，表达式仍须写冒号，所有权和借用检查不变。
- **文件分块（YV-D3 实验）**：`fs.readTextChunk(path, offset, maxBytes)` 返回从字节偏移开始的完整 UTF-8 前缀，最多 `min(maxBytes, 65536)` 字节；每次用实际字节数推进，空字符串表示 EOF。偏移非负、上限至少 4；非法 UTF-8 报文件绝对字节偏移。每次独立打开普通文件，不跟随最终路径组件的符号链接，不提供变动文件快照。
- **目录遍历（YV-D3 实验）**：`use std/walk` 后用 `var state = walk.start(root)` 和 `while let entry = walk.next(&state)`。按同层 UTF-8 字节序深度优先，跳过软链与特殊文件。失败项保留路径、`failed` 和错误 `code`，调用方决定是否继续。每层最多保留一个 1024 名称的分页，不收集整棵树。请给出已解析、不经过符号链接的根路径；这不是隔离沙箱，也不提供树快照。
- **有界子进程捕获（YV-D4 实验）**：`process.runCapture(program, argv, env, timeoutMs, limitBytes, &stdout, &stderr, &outTruncated, &errTruncated)` 直接执行明确路径，不经 shell、不查 PATH、不继承环境，stdin 接空设备。时间上限 1–2,147,483,647 毫秒，每路保留 0–8 MiB 字节前缀，超过上限继续排空并设置对应标记。四个可变参数用独立变量。Windows 需要包含目录的 `.exe` 路径。失败时输出为空；启动/设置失败的 `Io` 代码为正，监督、排空或回收失败为负。正常、非零、信号、超时都用原 `process.Exit` 表达；停止在受管进程组或作业边界，不能保证主动脱离的后代。
- **有界进程窗口（YV-D4 实验）**：`use std/procbatch` 后，`procbatch.runWindow(commands, env, timeoutMs, limitBytes)` 最多接收 16 个直接 argv 任务，两路合计最多保留 16 MiB 字节前缀。按输入顺序返回，非零退出与启动失败分开。用完当前窗口再提交下一批；保留的字节可能截在 UTF-8 字符中间。
- **可信本地 C 拥有资源（Linux 实验）**：`native-build ... --resource <yavo_native_group> --object <relative .o/.a>` 显式授权同组创建、操作与销毁；`native.openResource(group, input, &slot)` 只接受空 `?native.Resource` 槽，`native.applyResource(group, &owner, input, &output, limit)` 独占资源及输出且拒绝错组，错误为独立 `native.ResourceError`。不透明资源非 Copy/clone/Send/Sync，成功才转移，正常／早退／错误自动 Drop；可信 C 必须遵守同组固定宽度 ABI 与部分构造清理合同。未定稳定 ABI；OpenSSL TLS 回环只是独立实验，不宣称公开 TLS 库。
- **可信本地 C 字节转换（Linux 实验）**：只有显式 `yavo native-build <input.yv> -o <new relative executable> --bind <yavo_native_symbol> --object <relative .o/.a>` 可授予符号，普通命令不授权。
  `native.transform("yavo_native_example", input, &output, limit) -> int ! native.Error` 借用 `[]byte` 输入、独占 `Vec[byte]` 输出；成功返回长度，失败可见输出为空。输入/limit 不超过 16 MiB，允许零长度。C ABI 是 `int32_t (const uint8_t *, uint64_t, uint8_t *, uint64_t, uint64_t *)`；只允许显式可信对象、同步调用；C 不得越界、保存/释放借用指针。无沙箱、无任意 FFI、无稳定 ABI 或 TLS 承诺。
  `fs.readDirBytes(dir, path, limit) -> Vec[byte] ! fs.ReadError` 只借用固定 `fs.Dir`，Linux 有界二进制读取（0..16 MiB），同原目录读的路径/链接约束；不改变文本读取限制。
- **旧回环 TCP 入口（YV-D5 实验）**：`use std/tcp`。旧入口只连 `127.0.0.1`；`tcp.listen()` 仅绑定回环临时端口，`tcp.port(listener)` 取端口。连接、接受、读和写用显式毫秒超时；`tcp.read` 返回字节，空向量表示 EOF。成功打开的令牌要显式 `tcp.close`；过期令牌返回 `.Closed`，不会关掉新连接。
- **表单查询（`std/url.parseQuery`）**：`use std/url` 后调用 `url.parseQuery(query)`；传入不带前导 `?` 的原始查询。先按 `&` 切字段，再按每个字段的首个 `=` 分键和值，最后分别做表单解码（`+` 是空格，`%2B` 是字面 `+`）。跳过空字段，裸键的值为 `""`；保留空键、空值和重复键的原顺序。例：`&&tag=一+二&tag=%2B&裸&=值&blank=&=&eq=a=b&` 依次得到 `("tag","一 二")`、`("tag","+")`、`("裸","")`、`("","值")`、`("blank","")`、`("","")`、`("eq","a=b")`。错误的 `offset` 从整个传入查询的第 0 **字节**起算，不按字符数：`词=雪&x=%Q0` 的 `%` 在字节 10（`词`、`雪` 各占 3 字节），返回 `invalid-escape`。
- **类型化 TCP（实验版）**：`use std/net`；`net.bind(Endpoint{ip: "127.0.0.1".toString(), port: 0})` 由系统选端口，`net.port` 读取实际端口。显式数字地址可为 IPv4 / IPv6，不查 DNS；通配监听必须显式给出。监听器和流在作用域结束时自动关闭；`net.localEndpoint(stream)` 和 `net.peerEndpoint(stream)` 借用活跃流并返回拥有型数字地址及实际端口（不查 DNS）；`net.shutdownWrite` 只结束发送，仍可接收回复。旧版 `tcp.listen()` / `tcp.connect(port, ms)` 和 HTTP 仍然仅使用回环。
- **有界 TCP 服务（实验版）**：`netserve.create(workers, waiting)` 保留阻塞背压；`netserve.createRejecting(workers, waiting, maxDispatchMs)` 显式选择满载即关闭新接收流、worker 出队时丢弃过期流。后者不是定时主动关闭排队流或硬会话期限。使用原 `serve` 时协作停止、排空并借用 listener；可选 `serveOwned` 显式消费 listener（失败也消费），停止 accept 后先关闭 listener、丢弃未派发队列，再等待已经派发的处理器自然返回。非超时 accept 错误优先，正常 accept 结束的关闭错误可见；`netserve.stopping(server)` 查询停止请求（不代表已关 listener 或已完成 join），不强制取消、不承诺硬时限。
- **回环 HTTP/1.1（实验版）**：`use std/http` 后，`get` 和 `post` 只接收本机端口及以 `/` 开头的路径与查询，不接收完整 URL。`http.listen()` 创建 `HttpListener`，用 `http.port(listener)` 查端口。`accept` 只收 GET，`acceptRequest` 可收 GET 和有大小上限的 POST。对返回的 `HttpConnection` 调用 `http.respond(&conn, 200, body, timeoutMs)` 一次，成功或失败都会尝试关闭。放弃请求用 `http.closeConnection(&conn)`，结束监听用 `http.closeListener(&listener)`；需要检查关闭错误时不要只依赖 Drop。单请求连接，固定长度，头最多 8192 字节、64 个字段，响应体最多 1 MiB UTF-8；不支持 TLS、DNS、重定向、分块编码或连接复用。
- **有界流（实验版）**：`use std/input`，普通文件用 `input.open(path)` 并处理错误，借用标准输入用 `input.stdin()`。对同一 `Input` 选择文本 `read` / `readBlock` 或字节 `readBytes`，不要混用文本与字节。短读不是 EOF，成功读到空块才是 EOF。`input.close(&stream)` 不关闭底层标准输入。读 CSV 记录可直接用 `csv.open` / `csv.stdin` 配合 `csv.next`。
- **有符号十六进制（实验版）**：`use std/fmt` 后，`fmt.hex(-255)` 返回拥有的 `String` `"-ff"`。小写、不带 `0x`、不补零；负数用负号加绝对值的十六进制，支持完整 `int` 范围。原来的 `format` 插值不变。
- **整数最大公约数（实验版）**：`use std/math` 后，`math.gcd(48, 18)` 返回 `some(6)`，两个 0 返回 `some(0)`，任一参数为负则返回 `none`。原有浮点数学函数不变。
- **拆分 Unix 毫秒（实验版）**：`use std/time` 后，`time.splitUnixMillis(-1)` 返回 `(-1, 999)`；秒向下取整，余毫秒始终是 0 到 999。它不读时钟，也不做时区或日历转换。
- **可复现整数序列（实验版）**：`use std/random` 后用 `random.next(state)`，把结果当下一次的状态。初始状态必须在 1 到 2147483646；超出返回 `none`。序列可预测，不用于密码学。
- **解析有符号十六进制（实验版）**：`use std/convert` 后，`convert.parseHex("-FF")` 返回 `some(-255)`。拒绝溢出、`0x`、空白和 `+`；无效输入返回 `none`，不分配。
- **迭代辅助函数（RC2 已包含，仍为实验版）**：写 `use std/{iter, collections}`，不需要复制模块。对 `[]int`，`let hit = iter.firstWhere(values, (n) => n > limit) ?? -1` 返回首个匹配的值，无匹配才用备用值。也可传本模块的具名函数 `fn even(n: int) -> bool`。回调同步执行，只允许受支持的只读捕获，不能保存或转发。
- `var pos = Cursor{}` 后反复调用 `iter.nextAdjacent(values, &pos)`，每次返回相邻两项的借用切片，前进一格，末尾返回 `none`。换输入时新建游标。只需查第一对相同邻项时，直接用 `let pair = collections.firstAdjacentDuplicate(values) ?? return`。两种切片都借用输入，最后一次使用前不要改动输入。

## 3. 所有权与求值顺序

- 默认参数只读借用；修改参数写 `x: inout T`，调用写 `f(&x)`；消费参数写 `x: sink T`。拥有值赋值、装入集合或传给 sink 会移动；第二份拥有值显式 `.clone()`。
- 标量及递归满足 Copy、无析构的值自动复制。`str/[]T/&T` 复制描述符；`&inout T` 不可复制。借用构造写明类型，如 `let p: &inout int = &n`；修改目标用 `*p = 1`，`p = q` 是重绑定。
- **非 Copy 元素 `let t = v[i]` 是借用**，最后一次使用 t 之前不能修改 v。需独立值写 `v[i].clone()`。非 Copy 字段、Box 内容和集合元素不能直接移出；用 `take(&place)` 留默认值，或 `replace(&place, value)`、`swap(&a, &b)`。
- 已有可选/结果变量的匹配只借用；匹配拥有临时结果可取得所有权，例如 `if let x = v.pop()`。消费已有可选变量写 `match take(&opt)`。
- 返回值携带借用必须写来源：`-> str of text`、`-> Vec[str] of text`、`-> str of self`、`-> str of static`；不能借用局部变量或 sink 参数。借用值不能存入普通字段、Box、channel、被保存的闭包；`[]str` 转 `.toVec()` 仍携带借用，长期保存需逐个 `.toString()`。
- 不能把其他参数的新借用写入 `inout` 参数；需要这种结果时返回 `Vec[str] of text`。借用一般持续到最后一次使用；拥有者析构仍在作用域结束。
- **变量或字段接收者**先预留，再从左到右求实参，所以 `v.push(v.len())` 合法；实参不得修改/移动接收者，也不得在调用时仍借住它。
- **经过下标的修改接收者**先定位并可变借用元素，再求实参；`g[i].push(g.len())` 报 E0403。先 `let n = g.len()` 再 `g[i].push(n)`。嵌套下标、元素字段和用户 `inout self` 方法同理。
- **下标赋值** `v[i] = rhs` / `v[i] += rhs` 先算 rhs，再算下标并检查越界，最后读写元素；rhs 的借用在求目标位置期间保持有效，冲突报 E0102。
- 普通调用实参逐个完成移动/借用：`consume(v, v.len())` 若第一个参数为 sink，则第二个参数不能再用 v。不要靠拆分语句改变副作用顺序。

**示例 B：保留一份独立副本。** `yavo run ownership/main.yv` 输出两行：`ann items 7 1` 和字面量 `${HOME}`。注意 `first` 假定输入至少有一个词。

```yv example=ownership/main.yv
struct Bag {
    name: String = "items"
    values: Vec[int] = []
    fn add(inout self, n: int) { self.values.push(n) }
}
fn first(s: str) -> str of s { return s.fields()[0] }
fn main() {
    var b = Bag{}
    b.add(7)
    var names: Vec[String] = ["ann".toString()]
    let saved = names[0].clone()
    names.push("bo".toString())
    var grid: Vec[Vec[int]] = [[1]]
    let n = grid.len()
    grid[0].push(n)
    grid[0][0] = b.values[0]
    println("${saved} ${first(b.name)} ${grid[0][0]} ${grid[0][1]}")
    println("\${HOME}")
}
```

## 4. 源文件与线程

入口文件目录是项目根；`use geom` 加载 `geom.yv`，`use util/text` 加载 `util/text.yv`。顶层函数/类型写 `pub` 才能导出；函数用模块名限定，每个文件独立导入。模块导入放在文件开头，不要用符号链接作为模块别名。

**示例 C：两个文件，一个项目。** 同时保存下面两块，执行 `yavo run modules/main.yv`，输出 `6`。不要把 `geom.yv` 单独当作入口。

```yv example=modules/geom.yv
pub struct Rect {
    w: int
    h: int
}
pub fn area(r: Rect) -> int { return r.w * r.h }
```

```yv example=modules/main.yv
use geom
fn main() { println(geom.area(Rect{w: 2, h: 3})) }
```

并发只有 OS 线程。借用的数据在 scope 前创建；线程返回值须 Send 且不携带借用。join 消耗句柄，借用仍持续到 scope 结束；scope 会等待全部线程。

**示例 D：并行求和。** `yavo run threads/main.yv` 输出 `10`。

```yv example=threads/main.yv
fn sum(xs: []int) -> int {
    var n = 0
    for x in xs { n += x }
    return n
}
fn main() {
    let xs = [1, 2, 3, 4]
    scope {
        let a = spawn sum(xs[0..2])
        let b = spawn sum(xs[2..4])
        println(a.join() + b.join())
    }
}
```

`use std/sync` 引入 Mutex/Channel；共享可变状态用 `Arc[Mutex[T]]`（T: Send），`with g = m.lock()` 内修改。Rc 永远不能跨线程；Arc[T] 要求 Send＋Sync。channel 只传拥有且不携带借用的 Send 值；锁守卫和从它借出的值不能逃出持锁块。

`sync.recvBatch[T](ch, limit)` 借用已有 `Channel[T]`，至多接收 `limit` 个拥有值。它可能阻塞，直到收满或通道关闭且排空；`limit <= 0` 立即返回空向量，不接收。

## 5. 诊断、修复与验收

先运行 `yavo check main.yv --json`，按首个硬错误定位文件和位置，修复后重新检查。只检查通过，不能证明所有输入下结果正确。至少用正常输入、空输入、非法输入分别测试退出码、标准输出和标准错误。需要断言时用 `assert(condition)` 或 `assert(condition, "message")`。

| 现象 | 优先排查 |
| --- | --- |
| `E0020` | 语法或字符串转义；字面的 `${` 需要转义美元符号 |
| `E0102` | 修改前还有活跃借用。先结束读取，或在确实需要独立值时复制；不要盲目 clone |
| `E0403` | 修改接收者与实参冲突。先求出不会保留该借用的实参，再修改 |
| `U0001` | 当前实现不支持该构造或达到实现上限；缩成最小程序检查，换一种写法 |
| `check` 成功但 `run` 失败 | 查看 Zig 路径、后端报错和程序自身退出码。退出码 101 可能是程序 panic |

- `yavo fix main.yv --dry-run --json` 预览单文件修复，不会写回。先检查候选是否符合原意；多文件修复目前不支持。
- `yavo allocations main --file main.yv --json` 查询函数是否可能分配。`no_alloc`、`may_alloc` 和 `unknown` 含义不同；未知不等于不分配。`String.tryTakeUtf8` 的转换本身为 `no_alloc`；这不包含实参求值、缓冲读取或尾部合并。无 GC，正常离开作用域自动析构。
- `yavo verify main.yv --stdin input.txt --expect-stdout expected.txt --json` 按字节比对输出，换行也算。退出 1 表示必要检查有失败或超时；退出 5 表示证据不完整，不能当作全部通过。检查 JSON 中的分项结果。
- 不要从其他语言猜测 API。当前没有 `yavo doc`、`yavo explain` 或通用包注册表。遇到本文未涵盖的类型组合，先写一个最小 `.yv` 程序用包内编译器验证。

## 6. 如何读签名

- **版本边界**：0.6.x 的兼容范围只覆盖正式版明确列出的小型 CLI 基础能力（如检查、构建、运行、基础文本和文件操作）。下方普通库按实验性使用，锁定版本、检查边界；`pub` 只表示可见，不代表跨版本稳定。
- **内建与源码**：`std/fs`、`std/io`、`std/os`、`std/process`、`std/tcp`、`std/native` 是编译器绑定，不在下方源码声明中。`std/collections`、`std/math`、`std/sync` 兼有内建能力（例如 Deque、浮点数学、Channel）和普通库声明。下方只列后者。某个签名引用其他模块的类型，不表示替调用者导入了该模块。
- **调用**：函数加模块名前缀。`[T]` 是类型参数，`inout` 实参写 `&`，`of text` 表示返回视图借自 `text`。索引省略实现及私有字段。即使字段可见，它引用的类型也未必能在外部直接命名。不要据此拼装内部状态；例如用 `walk.start(root)` 取得 `Walker`。

例如把参数值编码为表单组件。保存为 `form.yv`，执行 `yavo run form.yv`，输出 `a%2Bb+c`：字面加号转为 `%2B`，空格转为 `+`。

```yv
use std/{strings, url}

fn main() {
    let value = strings.stripPrefix("q=a+b c", "q=") ?? return
    println(url.encodeFormComponent(value))
}
```

<!-- BEGIN GENERATED STD API -->
## Embedded std API

<!-- Generated by tools/seed/agent_api_index.py. -->

### std/args

```text
pub fn isHelp(argv: []str) -> bool
pub fn hasOption(argv: []str, i: int) -> bool
pub fn afterOptions(argv: []str, i: int) -> int
pub fn takeInt(argv: []str, i: inout int, slot: inout int, lo: int, hi: int) -> bool
pub fn badUsage(usage: str) -> int
pub fn writeHelp(text: str) -> int
```

### std/base64

```text
pub struct Encoder { urlSafe: bool = false, padded: bool = true, value: int = 0, count: int = 0 }
pub fn encodeChunk(e: inout Encoder, data: []byte, out: inout Vec[byte])
pub fn finishEncode(e: inout Encoder, out: inout Vec[byte])
pub struct DecodeError { offset: int, code: String }
pub struct Decoder { urlSafe: bool = false, padded: bool = true, offset: int = 0, value: int = 0, count: int = 0, needPad: bool = false, atEnd: bool = false, closed: bool = false }
pub fn decodeChunk(d: inout Decoder, data: []byte, out: inout Vec[byte]) -> () ! DecodeError
pub fn finishDecode(d: inout Decoder, out: inout Vec[byte]) -> () ! DecodeError
```

### std/collections

```text
pub fn firstAdjacentDuplicate(items: []int) -> ?[]int of items
```

### std/convert

```text
pub fn parseHex(text: str) -> ?int
```

### std/csv

```text
pub fn appendField(row: inout String, text: str, single: bool)
pub fn encodeRow(cells: Vec[String]) -> String
pub fn writeRow(cells: Vec[String]) -> () ! io.Error
pub struct CsvError { offset: int, code: String }
pub struct CsvParser { limit: int, fields: Vec[String] = [], starts: Vec[int] = [], start: int = 0, end: int = 0, offset: int = 0, fieldStart: int = 0, value: String = "", state: int = 0, ready: bool = false }
pub fn feed(p: inout CsvParser, chunk: str, pos: inout int) -> bool ! CsvError
pub fn finish(p: inout CsvParser) -> bool ! CsvError
pub struct CsvReader { path: String, parser: CsvParser, chunk: String, pos: int = 0, eof: bool = false, failed: bool = false, stream: ?Input = none }
pub fn open(path: str, limit: int) -> CsvReader
pub fn stdin(limit: int) -> CsvReader
pub fn validateHeader(p: &CsvParser) -> () ! CsvError
pub fn close(reader: inout CsvReader) -> () ! CsvError
pub fn nextBuffered(reader: inout CsvReader) -> bool ! CsvError
pub fn next(reader: inout CsvReader) -> bool ! CsvError
```

### std/fmt

```text
pub fn hex(value: int) -> String
```

### std/http

```text
pub struct HttpError { code: String, offset: int = 0, osCode: int = 0 }
pub struct HttpListener: Drop { … }
pub struct HttpConnection: Drop { target: String, method: String, body: String, … }
pub struct HttpResponse { status: int, body: String }
pub fn listen() -> HttpListener ! HttpError
pub fn port(listener: HttpListener) -> int ! HttpError
pub fn closeListener(listener: inout HttpListener) -> () ! HttpError
pub fn closeConnection(conn: inout HttpConnection) -> () ! HttpError
pub fn accept(listener: HttpListener, timeoutMs: int) -> HttpConnection ! HttpError
pub fn acceptRequest(listener: HttpListener, maxBody: int, timeoutMs: int) -> HttpConnection ! HttpError
pub fn respond(conn: inout HttpConnection, status: int, body: str, timeoutMs: int) -> () ! HttpError
pub fn get(port: int, target: str, timeoutMs: int) -> HttpResponse ! HttpError
pub fn post(port: int, target: str, body: str, timeoutMs: int) -> HttpResponse ! HttpError
```

### std/httpframe

```text
pub struct HttpHead { status: int, length: int, target: String }
pub struct HttpRequestHead { method: String, length: int, target: String }
pub struct HttpFrameError { offset: int, code: String }
pub fn validTarget(target: str) -> bool
pub fn parseHead(head: str, response: bool, maxBody: int) -> HttpHead ! HttpFrameError
pub fn parseRequestHead(head: str, maxBody: int) -> HttpRequestHead ! HttpFrameError
```

### std/input

```text
pub struct Input: Drop { … }
pub struct InputError { code: String, offset: int, osCode: int = 0 }
pub fn open(path: str) -> Input ! InputError
pub fn stdin() -> Input
pub fn close(stream: inout Input) -> () ! InputError
pub fn readBytes(stream: inout Input, limit: int) -> Vec[byte] ! InputError
pub fn read(stream: inout Input, limit: int) -> String ! InputError
pub fn readBlock(stream: inout Input, limit: int) -> String ! InputError
```

### std/iter

```text
pub struct Cursor { offset: int = 0 }
pub fn nextAdjacent(items: []int, pos: inout Cursor) -> ?[]int of items
pub fn firstWhere(items: []int, predicate: fn(int) -> bool) -> ?int
```

### std/json

```text
pub struct JsonStringError { offset: int, code: String }
pub fn appendString(out: inout String, text: str)
pub fn encodeString(text: str) -> String
pub fn decodeString(token: str) -> String ! JsonStringError
pub fn decodeStringBytes(bytes: sink Vec[byte]) -> String ! JsonStringError
pub struct JsonSpan { start: int, end: int }
pub fn parseValue(text: str, maxDepth: int) -> JsonSpan ! JsonStringError
pub fn selectObject(text: str, fields: []String, maxDepth: int) -> Vec[JsonSpan] ! JsonStringError
pub fn selectObjectStrict(text: str, fields: []String, maxDepth: int) -> Vec[JsonSpan] ! JsonStringError
pub fn selectObjectInto(text: str, fields: []String, maxDepth: int, selected: inout Vec[JsonSpan]) -> () ! JsonStringError
```

### std/math

```text
pub fn gcd(a: int, b: int) -> ?int
```

### std/net

```text
pub struct Endpoint { ip: String, port: int }
pub struct Listener: Drop { … }
pub struct Stream: Drop { … }
pub fn bind(endpoint: Endpoint) -> Listener ! tcp.Error
pub fn port(listener: Listener) -> int ! tcp.Error
pub fn connect(endpoint: Endpoint, timeoutMs: int) -> Stream ! tcp.Error
pub fn accept(listener: Listener, timeoutMs: int) -> Stream ! tcp.Error
pub fn localEndpoint(stream: Stream) -> Endpoint ! tcp.Error
pub fn peerEndpoint(stream: Stream) -> Endpoint ! tcp.Error
pub fn read(stream: Stream, limit: int, timeoutMs: int) -> Vec[byte] ! tcp.Error
pub fn readInto(stream: Stream, dst: inout Vec[byte], limit: int, timeoutMs: int) -> int ! tcp.Error
pub fn write(stream: Stream, bytes: []byte, timeoutMs: int) -> () ! tcp.Error
pub fn shutdownWrite(stream: Stream) -> () ! tcp.Error
pub fn closeListener(listener: inout Listener) -> () ! tcp.Error
pub fn closeStream(stream: inout Stream) -> () ! tcp.Error
pub struct DatagramSocket { … }
pub enum DatagramRead { Received(peer: Endpoint), Truncated }
pub fn bindDatagram(endpoint: Endpoint) -> DatagramSocket ! tcp.Error
pub fn datagramPort(socket: DatagramSocket) -> int ! tcp.Error
pub fn sendTo(socket: DatagramSocket, peer: Endpoint, data: []byte, timeoutMs: int) -> () ! tcp.Error
pub fn receiveFrom(socket: DatagramSocket, dst: inout Vec[byte], limit: int, timeoutMs: int) -> DatagramRead ! tcp.Error
pub fn closeDatagram(socket: inout DatagramSocket) -> () ! tcp.Error
pub fn resolve(host: str, port: int) -> Vec[Endpoint] ! tcp.Error
```

### std/netserve

```text
pub enum ServeAction { Continue, Stop }
pub interface StreamHandler { fn handle(self, stream: Stream) -> ServeAction }
pub struct Server { … }
pub fn create(workers: int, waiting: int) -> Server ! tcp.Error
pub fn createRejecting(workers: int, waiting: int, maxDispatchMs: int) -> Server ! tcp.Error
pub fn stop(server: Server)
pub fn stopping(server: Server) -> bool
pub fn serve[H: StreamHandler](server: Server, listener: Listener, handler: H, pollMs: int) -> () ! tcp.Error
pub fn serveOwned[H: StreamHandler](server: Server, listener: sink Listener, handler: H, pollMs: int) -> () ! tcp.Error
```

### std/path

```text
pub fn baseName(p: str) -> str of p
pub fn parent(p: str) -> str of p
pub fn extension(p: str) -> str of p
```

### std/procbatch

```text
pub struct BatchCommand { program: String, args: Vec[String] = [] }
pub enum BatchError { InvalidWindow, InvalidTimeout, InvalidLimit }
pub struct BatchOutcome { failure: int = 0, detail: int = 0, code: int = -1, signal: int = 0, timedOut: bool = false, elapsedMs: int = 0, stdout: Vec[byte] = [], stderr: Vec[byte] = [], outTruncated: bool = false, errTruncated: bool = false }
pub fn runWindow(commands: []BatchCommand, env: []String, timeoutMs: int, limitBytes: int) -> Vec[BatchOutcome] ! BatchError
```

### std/random

```text
pub fn next(state: int) -> ?int
```

### std/rfc3339

```text
pub struct TimestampError { code: String, offset: int }
pub fn parseUnixMillis(text: str) -> int ! TimestampError
pub fn formatUtc(timestampMs: int) -> String ! TimestampError
```

### std/strings

```text
pub fn stripPrefix(text: str, prefix: str) -> ?str of text
pub fn stripSuffix(text: str, suffix: str) -> ?str of text
pub fn splitOnce(text: str, sep: str) -> (str, ?str) of text
pub fn nextLine(text: str, pos: inout Cursor) -> ?str of text
pub fn nextSplit(text: str, sep: str, pos: inout Cursor) -> ?str of text
```

### std/sync

```text
pub fn recvBatch[T](ch: Channel[T], limit: int) -> Vec[T]
```

### std/time

```text
pub fn splitUnixMillis(timestampMs: int) -> (int, int)
```

### std/url

```text
pub struct UrlError { offset: int, code: String }
pub struct QueryPair { key: String, value: String }
pub fn encodePathSegment(text: str) -> String
pub fn encodeFormComponent(text: str) -> String
pub fn decodePathSegment(text: str) -> String ! UrlError
pub fn decodeFormComponent(text: str) -> String ! UrlError
pub fn parseQuery(text: str) -> Vec[QueryPair] ! UrlError
pub fn encodeQuery(pairs: []QueryPair) -> String
```

### std/walk

```text
pub struct WalkEntry { path: String, failed: bool = false, code: int = 0 }
pub struct Walker { stack: Vec[Frame] = [] }
pub fn start(root: str) -> Walker
pub fn next(state: inout Walker) -> ?WalkEntry
```
<!-- END GENERATED STD API -->
