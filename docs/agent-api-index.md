# Yavo：按需 API 索引

先读 [agent-start.md](agent-start.md)。**查本版标准库的公开类型与函数**，看 [随包指南的 Embedded std API](../tools/release/AGENTS.md#embedded-std-api)。解压原生包后直接在根目录 `AGENTS.md` 搜索 `### std/模块名`，不需要联网或运行 `yavo doc`。以匹配编译器的版本为准，不要用开发版索引推断旧版可用性。

- [流式输入](input-stream.md) 用 [std/input](../tools/release/AGENTS.md#stdinput) 的工厂，回环请求用 [std/http](../tools/release/AGENTS.md#stdhttp) 的类型化连接；不要从历史实验复制内部句柄写法。表单转义示例见随包指南第 6 节。
- 新程序的 TCP 流使用 [std/net](../examples/net-loopback/README.md)：显式数字地址、拥有型监听器与流、半关闭、连接两端的数字地址查询（`localEndpoint`、`peerEndpoint`）、可复用的有界字节读取（`readInto`）。它复用已有 std/tcp 的底层实现；旧回环/整数令牌入口保持兼容，不是第二套推荐的高级 API。
- [可信本地 C 拥有资源（Linux 实验）](../examples/native-resource/README.md)：显式同组创建、独占操作和自动析构，独立 OpenSSL memory-BIO 回环仅为可行性实证，不是公开 TLS/FFI 合同。
- [可信本地 C 字节转换（Linux 实验）](../examples/native-transform/README.md)：显式 `native-build` 授权固定宽度符号与对象，`std/native.transform` 保持借用/输出边界；不是任意 FFI 或 TLS。固定目录的 `fs.readDirBytes` 支持有界二进制读取。
- [显式域名解析](../examples/net-resolve/README.md)：`net.resolve(host, port)` 同步返回去重的数字端点；不连接，不承诺超时或取消。
- [UDP 数据报](../examples/net-datagram/README.md)：沿用同一 Endpoint 与错误类型，显式绑定数字地址；区分空报文、整包丢弃的截断和接收超时。
- [有界阻塞服务](../examples/net-service/README.md)：普通 `std/netserve` 复用作用域线程和有界 Channel；支持背压、排空、协作停止；可显式选择满队列拒绝与出队过期丢弃（`createRejecting`）。默认 `serve` 借用 listener 并排空已接纳任务；可选 `serveOwned` 消费 listener，停止 accept 后先关 listener、丢弃未派发队列，再等待活跃任务自然完成。`netserve.stopping(server)` 只读停止请求标记，不表示已关闭或已join。不提供硬队列期限、事件循环或强制取消。
- CSV 读取默认不解释表头。要校验当前已完成记录的列名，请调用 [`csv.validateHeader`](../tools/release/AGENTS.md#stdcsv)；见 [CSV 转 NDJSON](../examples/csv-to-ndjson/README.md#reuse-without-this-cli) 和 [双列分组](../examples/csv-group-count/README.md)。
- [单次字面切分](../examples/strings-native-tests/README.md)：strings.splitOnce 返回两侧的输入借用视图，区分未匹配和空后缀。
- 可恢复 UTF-8 转换是编译器内建，不在普通库签名清单；见[速查卡](cheatsheet.md)与[有界输入成本](input-stream.md#文本块的缓冲区)。
- 普通库从嵌入的 Yavo 源码生成索引。编译器绑定（如 `std/io`）另见指南第 2 节；混合模块（如 `std/sync`）只生成源码部分。`pub` 不等于稳定，按 [0.6.x 兼容范围](v0.6.0-compatibility.md) 区分正式承诺与实验能力。
- 仓库维护者：在源码根目录离线运行 `python3 -B tools/seed/agent_api_index.py --check`。修改库后先同步嵌入，再用 `--write` 更新指南的生成区，重新检查。使用离线参考和编译程序不需要 Python。

## 语言规则和旧实验主题

查 [安全语义](semantics.md)、[速查卡](cheatsheet.md) 和 [库设计契约](stdlib_contract.md) 时注意：后两者包括旧限制或尚未实现的设计。下表行号仅对应 `f54b5fb` 的实验快照，均为闭区间；当前源码按章节标题查找，不能用快照判断 API 是否存在。

| 主题键 | 快照中的位置 | 需要精确规则时 |
| --- | --- | --- |
| `syntax` | cheatsheet.md 5–39：骨架、插值、返回、数值 | semantics.md 136–187：数值、比较与隐式操作 |
| `types` | cheatsheet.md 40–133：结构体、枚举、接口、泛型 | semantics.md 27–85：Copy 与借用来源 |
| `errors` | cheatsheet.md 134–200：可选、结果、try/catch/match | semantics.md 44–55、127–133：匹配与错误丢弃 |
| `ownership` | cheatsheet.md 201–290：九条规则、树与图 | semantics.md 7–115：权限、移动、来源、逃逸、并发 |
| `order` | semantics.md 116–135：V1–V14 求值与析构 | decisions.md 72–91：字段默认值、索引赋值与 V2a |
| `io` | cheatsheet.md 291–300、318–361：读取、文件、参数、错误处理 | stdlib_contract.md 77–105：UTF-8 与系统输入 |
| `strings` | cheatsheet.md 301–307：切分、字节、子串、查找、转换 | stdlib_contract.md 77–105 |
| `vec` | cheatsheet.md 308–309、312：读写、排序、遍历 | stdlib_contract.md 17–32、61–76 |
| `map-set` | cheatsheet.md 310–312、314：借用键、更新和 Set | stdlib_contract.md 33–60 |
| `heap-deque` | cheatsheet.md 313–314：collections 导入与操作 | 查看当前写法中的限制；无 Deque 下标/遍历 |
| `arena` | cheatsheet.md 267–289、315：Arena/Id 示例及操作 | semantics.md 136–167：跨 Arena/过期 Id 行为 |
| `math` | cheatsheet.md 316：math 模块 | 排序浮点同时读 `vec`；f64 不满足 Ord |
| `drop` | cheatsheet.md 363–375：自定义 Drop | semantics.md 116–135；stdlib_contract.md 106–111 |
| `modules` | cheatsheet.md 378–409：use/pub、项目根与模块名 | 每文件单独导入；导入不传递；多文件 fix 不支持 |
| `threads` | cheatsheet.md 410–444：scope/spawn、Mutex/Channel | semantics.md 94–115；stdlib_contract.md 112–141 |
| `tools` | cheatsheet.md 445–460：check/build/fix/verify/allocations | stdlib_contract.md 142–148：查询输出契约 |
| `diagnostics` | cheatsheet.md 461–494：常见错误和修法 | 报错对应的 `ownership/order/errors/threads` 主题 |
| `unsupported` | cheatsheet.md 511–513：当时的缺口 | 不按 Rust 方法名猜测；必要时构造最小程序 check |

## 查找纪律

- 只取需要的主题；接口仍不明确时再扩大范围。实现用法和规则冲突时保留诊断并报告，不自行放宽所有权。
- `Map.update` 仅支持不携带借用的 Copy 值；可把只读捕获传给支持非逃逸回调的函数（如 `iter.firstWhere`），不要推及所有函数。`Heap.by` 保存比较闭包，不能捕获借用。
- `for k, v in &m` 的键仍只读；`Set` 仅只读遍历；Arena 和 Deque 不可遍历。不要把容器接口互相类推。
- 实验记录需要保存实际返回的原文字节、读取主题、次数和耗时；文档大小不等于模型输入 token。每组初始卡和按需检索必须采用预先固定的分页规则。
