# Yavo 语言参考 · 离线版 / Agent guide

要写一个小型命令行程序，先创建 `main.yv`，写 `fn main() { println("Hello, Yavo!") }`，然后检查、运行、对照期望输出。以压缩包中 `VERSION` 的版本和提交为准。本文不需要仓库、在线文档或包管理器。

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
| 查本版本选项和目标平台 | `yavo --help`；RC2 的公开命令名是 `yavo`；`--version` 仍可能显示内部编译器标识 `yavo-selfhost`，包版本与源码提交以 `VERSION` 为准 |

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
| 拼接 | `var out = String{}`；`out.push(text)` 只读实参；字符串集合 `join(",")`，数字先 `format` |

`s.len()`、`s[i]`、`s[a..b]` 按 UTF-8 字节；切片边界必须是字符边界。字节 `'a'` 打印为数字 97，要输出一个 ASCII 字符用单字节切片。`String` 可直接与 `str` 比较。整数和字符串支持 Ord；浮点不满足 Ord，排序用 `v.sortBy((a, b) => a.totalCmp(b) == .Less)`。

### 常用组合

- `use std/{fs, io, os}` 后，`let args = os.args()` 的下标 0 是程序名。先检查 `args.len()`，第一个用户参数才是 `args[1]`。需要保存时用 `args[1].toString()`。
- `let text = fs.readText(path) catch _ { return }` 读 UTF-8 文本。非法 UTF-8 返回读错误，不会自动替换为 U+FFFD；UTF-8 BOM 会保留，若你的文件格式禁止 BOM，需自行检查。按字节识别 CR/LF 时可比较 13/10。`fs.writeNewText(path, text)` 只创建新文件；`fs.writeText(path, text)` 可以替换已有内容。两种写入都要处理错误。`io.readLine()` 也可能失败，处理错误后还要区分读到一行和 EOF（`none`）。
- **限长读取（实验版）**：`use std/{fs, io}` 后，用 `fs.readTextLimited(path, 1048576)` 读最多 1 MiB 的 UTF-8 文件、`fs.readBytesLimited(path, 1048576)` 读原始字节、`io.readAllLimited(1048576)` 读 UTF-8 标准输入。上限按字节计，恰好到上限且已到 EOF 可成功；上限为 0 时只接受空输入。
- 文件读取的错误类型是 `fs.ReadError`，标准输入是 `io.ReadError`。用 `match` 区分 `err(.TooLarge)`（超限，不返回截断内容）和 `err(.InvalidLimit)`（负上限）。文本超限优先于 `err(.Utf8(offset))`；后者的偏移从 0 开始。另用 `err(_)` 处理其余错误。
- **计数**：`var counts: Map[String, int] = [:]`。每读到一个 `str` 类型的 `word`，调用 `counts.update(word.toString(), 0, (n) => n + 1)`；缺失时先取 0 再加 1。查询用 `counts.getCopy("key") ?? 0`；遍历用 `for key, count in counts { println("${key} ${count}") }`。
- **自定义错误**：声明 `enum Issue { Bad }`。函数 `fn parse(s: str) -> int ! Issue` 中，先写 `let n = s.parseInt() ?? return err(.Bad)`，下一行 `return n`。调用者可用 `let fallback = parse("x") catch _ => 0`，或者在同类错误返回函数中用 `let n = try parse(s)`。
- `use std/collections` 提供 `Deque[int]{}`（`pushBack`、`popFront` 等）和 `Heap[int].by((a, b) => a < b)`（`push`、`pop`；这个比较器会先弹出最小值）。`pop` 类操作可能返回 `none`。闭包只用于支持它的调用，如 `sortBy`、`update`、`Heap.by`；不要假定任意函数都能接收闭包。
- **词法路径（实验版）**：`use std/path` 后，`path.baseName(p)`、`path.parent(p)`、`path.extension(p)` 都返回借用自 `p` 的 `str`；扩展名不带点，`.env` 没有扩展名。三平台只把 `/` 当分隔符，不解析 Windows 原生路径，不规范化 `..`，也不验证文件系统路径。
- **移除字面前后缀（实验版）**：`use std/strings` 后，用 `strings.stripPrefix(text, prefix)` 或 `strings.stripSuffix(text, suffix)`。只移除一次且区分大小写；不匹配返回 `none`，整个字符串被移除时返回 `some("")`。结果只借用 `text`，需要独立存放时用 `.toString()`。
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
- `yavo allocations main --file main.yv --json` 查询函数是否可能分配。`no_alloc`、`may_alloc` 和 `unknown` 含义不同；未知不等于不分配。无 GC，正常离开作用域自动析构。
- `yavo verify main.yv --stdin input.txt --expect-stdout expected.txt --json` 按字节比对输出，换行也算。退出 1 表示必要检查有失败或超时；退出 5 表示证据不完整，不能当作全部通过。检查 JSON 中的分项结果。
- 不要从其他语言猜测 API。当前自举命令不提供 `test`、`fmt`、`doc` 或 `explain`。没有通用包注册表。遇到本文未涵盖的类型组合，先写一个最小 `.yv` 程序用包内编译器验证。
