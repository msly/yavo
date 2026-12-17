# 有界读取：std/input

需要对普通文件和标准输入使用同一段读取逻辑，或不能把整行读进内存时，
用 `std/input`。它限制的是**每次返回的字节数**，不限制文件总长、
记录长度或等待时间。只想读完一份限长输入时，继续用
`io.readAllLimited`、`fs.readTextLimited` 或 `fs.readBytesLimited`。

下面的程序统计有效 UTF-8 输入的字节数，不拼接各块：

```yavo
use std/input

fn count(source: inout Input) -> int ! InputError {
    var n = 0
    loop {
        let part = try input.read(&source, 8192)
        if part.len() == 0 { return n }
        n += part.len()
    }
}

fn main() {
    var source = input.stdin()
    let n = count(&source) catch e { panic("${e.code} at byte ${e.offset}") }
    println(n)
}
```

把 `var source = input.stdin()` 换成
`var source = input.open("data.txt") catch _ { panic("open") }`，
`count` 不变。这里用 panic 让示例保持简短；CLI 应捕获错误，向 stderr
输出诊断并返回非零状态。

## 选择一种读取方式

| 调用 | 成功值 | 字节上限（含两端） |
| --- | --- | --- |
| `input.readBytes(&source, limit)` | `Vec[byte]`，原始数据，可在字符中间分块 | 1..65536 |
| `input.read(&source, limit)` | `String`，每一块都是完整、合法的 UTF-8 | 4..65536 |

* **短读不是 EOF。** 只有成功返回空块才是 EOF；同模式再次读取仍为空。
  管道暂时没数据会等待。文本模式可先交出完整前缀，保留末尾 1 至 3
  个不完整字节；若没有可交付前缀，就继续读到能判断该字符为止。
* 块是调用者拥有的值，关闭流不会使它们失效。不要在同一流上切换模式。
  `invalid-limit` 和 `mode` 均不消耗输入；可改正参数后继续。
* 错误类型 `InputError` 包含 `code`、`offset` 和 `osCode`。
  `offset` 从此流起点按字节从 0 计数。路径中含 NUL 返回 `invalid-path`；
  打开、读取或关闭时的系统错误返回 `read`，`osCode` 保留系统错误号。
  `utf8` 指向首个非法序列的**起始字节**，也包括 EOF 处不完整的字符。
  若同块前面还有合法文本，先返回它，下次调用才报错。实际读取或解码
  失败后不能继续读；和已关闭的流一样，后续读取返回 `closed`。

### 文本块的缓冲区

本候选中的文本读取使用 `String.tryTakeUtf8(&bytes)`：合法时把已读块的原缓冲区交给
`String`，不再先克隆整块；失败时保留原字节，以便按原规则交付合法前缀或缓存不完整尾部。
这不意味着 `input.read` / `readBlock` 不分配：读取、短读聚合及跨块尾部合并仍可申请缓冲区。
旧 `String.fromUtf8` 仍消费参数，在失败时释放它。

### 固定宽度读取

`input.readBlock(&source, limit)` 与 `input.read` 一样返回完整 UTF-8，
字节上限是 4..65536。它会聚合短读直到原始块达到上限或遇到 EOF，
适合迁移原来按固定块判断错误优先级的文件读取器。物理短读不是
块结束；如果填充时出现 I/O 错误，当前块未交付的前缀会被丢弃，
错误仍返回实际发生的字节偏移。普通 `input.read` 不变：有完整前缀
即返回。需要在管道写端暂停时及时交付前缀，请继续用普通 `read`。

## 谁负责关闭？

`input.open(path)` 立即打开一次普通文件，返回 `Input ! InputError`。
最后一个路径组件不能是软链或 Windows 重解析点。后续分块不重新查找
路径；这并不是内容快照。当前实现最多同时持有 256 个此类文件，
操作系统还可能施加更低的限制。

`Input: Drop` 按所有权移动。只能通过 `input.open` 或 `input.stdin`
创建流，不能在模块外用字面量构造，或读、写、借用它的私有字段。
把 `&source` 传给 `inout` 参数，避免转移所有权。正常离开作用域，包括
提前 `return` 和 `try` 传播错误，都会通过 Drop 释放文件。若要确认关闭
成功，在仍可处理错误的位置调用 `input.close(&source)`（返回
`() ! InputError`）。重复关闭无操作；即使第一次关闭报错也不重试底层关闭。

`input.stdin()` 返回借用进程标准输入的 `Input`，不占用文件槽。关闭或
丢弃它**不会关闭标准输入**。原始读取与 `io.readLineInto`、
`io.readAllLimited` 等顺序共享同一缓冲游标。不要同时使用多个消费者：
文本解码器可能已保留不完整字符，CSV 还可能预读后续记录；提前关闭
不会把这些字节退回。

**读取进度和错误位置不是同一个量。** 要统计已交给调用者的字节，
像上面的 `count` 那样累加成功块的 `.len()`。出错时用
`InputError.offset` 定位；底层可能已读入未交付的字节，不能用累计值
替代错误位置。[未发布实验版的迁移说明](../experiments/yv-d25-input/README.md)
列出了收回的接口和字段用法。

私有字段只限制 Yavo 源码访问，不隔离同一进程中的代码。
`fs.openInput`、`fs.readInput`、`fs.closeInput` 仍是可见的底层原语；
它们使用整数令牌而非原生文件描述符。运行时会拒绝失效的文件令牌，
但不验证调用者是否拥有对应的流。不要混用这两层接口。

## CSV 管道和验证

`csv.open(path, limit)` 仍延迟到首次需要数据才打开文件；
`csv.stdin(limit)` 借用标准输入。这里的 `limit` 是**每条记录的字节上限**，
与读取块大小无关。`csv.next(&reader)` 返回 false 才代表正常结束。
`csv.nextBuffered(&reader)` 不打开文件或读取新数据，false 只表示缓冲区
里没有下一条完整记录。此时可以先写出已有结果，再调用 `next`。
这使生产者在发送半条记录后暂停时，之前的完整行仍能及时到达下游。
若提前停止，调用 `csv.close(&reader)` 或让它离开作用域。
`CsvReader.stream` 的类型仍为 `?Input`。请通过 CSV 接口读取，避免
绕过解析器已经预读的字节。

用同一版本编译两个方向的 CLI；`-` 表示标准输入，`csv-to-ndjson -- -`
读取名为 `-` 的文件。下面用 Bash 的 `pipefail` 捕获上游失败：

```bash
set -eo pipefail
printf 'id,msg\r\n7,"a,b"\r\n8,"多\n行"\r\n' |
  ./csv-to-ndjson - | ./ndjson-to-csv --fields id,msg -
```

结果的记录分隔符为 LF，字段内的换行保留。CSV 转出的值全是字符串。
[双向逐字节往返与适用边界](../examples/csv-to-ndjson/README.md#round-trips)。

在仓库根目录用已嵌入本模块的编译器运行以下命令。`yavo test` 不继承
调用者的 stdin，因此单独编译并通过真实管道运行混用旧接口的探针：

```bash
set -eo pipefail
suite=experiments/yv-d14-stream/native
(cd "$suite" && yavo test --json)
out=$(mktemp -d)
yavo build "$suite/stdin_probe.yv" -o "$out/stdin-probe"
printf 'head\r\nx\377!尾' | "$out/stdin-probe"
```

三项原生测试应全部通过；最后的探针成功时无输出、退出码为 0。
它先读一行，再触发一次 `TooLarge`，然后用原始输入流接回缓冲中的
`0xff` 和 `!`，最后交还旧接口读出“尾”。如果借用者关闭了 stdin、
跳过残留字节或把非法字节误当成 UTF-8 读取，断言会失败。

## 二进制写出

`io.writeBytes(bytes: []byte) -> () ! io.Error` 将借用的字节切片原样
写到 stdout，包括 NUL 和非法 UTF-8；不会加换行，也不会转换编码。
它与 `io.writeAll` 使用同一条受检输出路径，会先把此前缓冲的文本
按顺序写完。短写会继续写剩余字节；报错时可能已有前缀写入，不要把
整条数据从头重试。写入命名文件仍使用 `fs.writeBytes`。

[Base64 喂入与往返示例](../examples/base64/README.md) 演示将
`input.readBytes` 的有界分块直接送入编解码器，再流式写到 stdout。
