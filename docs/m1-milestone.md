# Yavo M1：D1–D52 阶段总结

**这是公开源码快照候选，不是发行版。** 此单提交以
`985e28dcf6b1dc53277de95e7d7e3cdd9abdba2d` 为唯一父提交，
保留经过验收的 M1 源码与测试，不公开 D1–D52 私有提交、独立分支或原始私有回执。
使用当前 checkout，不需要检出历史批次 SHA。
0.7.0 仅是下一里程碑建议，未更改版本号或兼容承诺。

这一阶段的重点是让实际 CLI 能用公开 API 完成有界读写、结构化数据和可诊断的错误处理，
而不是把语言设计目标都当成已交付功能。开始写代码前读[快速入门](agent-start.md)及
[离线 API 索引](agent-api-index.md)；签名以匹配编译器的[生成参考](../tools/release/AGENTS.md#embedded-std-api)为准，
其中编译器内建另有说明。RC2 的观察不等于本候选，
[0.6.x 兼容范围](v0.6.0-compatibility.md)也未扩展到这些实验接口。

| 能力 | D52 当前可用 | 边界与入口 |
| --- | --- | --- |
| 原生测试 | `yavo test` 在当前目录以确定顺序执行普通 *_test.yv，支持显式文件、超时与逐行 JSON | 不递归、不经 shell、不是沙箱，编译失败不算预期通过；stdlib 常驻测试与 E0102 诊断另跑，不在现有 Full 的自动发现范围。见 docs/native-test.md。 |
| 只读格式化 | `yavo fmt FILE` 输出至 stdout；`yavo fmt --check FILE ...` 仅检查，格式差异退出 3 | 保守缩进/行内间距/尾空白；保留注释、字面量和换行；完整词法和语法验证但非类型检查，不原地改写、不递归。见 docs/native-fmt.md。 |
| 流式输入 | std/input 的 Input: Drop 通过 open/stdin 获取；read/readBlock/readBytes 有界，close 可显式检查错误 | 文件只打开一次；不关闭借来的 stdin；readBlock 聚合短读，read 尽快交付合法前缀；不是总大小或超时限制。只用工厂和公开方法，不依赖字段、OwnedInput 或 *Owned 名称。见 docs/input-stream.md。 |
| 回环 HTTP | std/http get/post、类型化 HttpListener/HttpConnection；accept 仅 GET，acceptRequest 也支持限长 POST | 裸句柄和 *Owned 不再是高级 API：用 listen/port、respond(&conn,...)、closeConnection/closeListener。回环临时端口、HTTP/1.1、单请求、固定长度；无 DNS/TLS/chunked/连接复用。std/tcp 仍是可见底层能力，不是隔离边界。 |
| CSV 和 JSON | std/csv 分块读取/写出、可选 validateHeader；std/json 字符串、严格值解析和严格根对象选择 | 读取/写出与显式表头策略分开；strict 入口不替代旧宽松选择。见 examples/csv-to-ndjson、ndjson-to-csv、csv-group-count、json-config-check。 |
| URL、进程和时间 | std/url 路径段与查询表单编解码，重复查询键按序；std/procbatch 有界直接 argv；std/rfc3339 双向 Unix 毫秒 | 路径 + 为字面，表单 + 为空格；进程非零退出与启动失败独立，两路限长；RFC3339 有限子集，不承诺时区数据库或任意精度。 |
| 借用字符串 | std/strings nextLine/nextSplit 和 splitOnce，结果只借自输入 | splitOnce 区分无分隔符与空后缀；不移除旧 API。std/iter.nextAdjacent 在本线仍为 []int，未合入泛型迁移。 |
| UTF-8 所有权 | `String.tryTakeUtf8(&bytes)` 成功接管缓冲并清空源，失败保持源并返回首错偏移；std/input 文本路径复用 | 旧 fromUtf8 始终消费输入，未改合同。转换自身 no_alloc，不等于读取、合并、实参求值零分配，也不承诺普遍提速。 |
| 语言一致性 | opt-in private 字段、导入歧义诊断、现行有限推断修补 | 未标注字段保持旧语义；元组约束通过不意味着可用 ==/!= 或做 Map/Set 键，运算符仍报 E0501。D32–35 推断候选及 D41 Eq 实验未合并。 |

## 从旧样例迁移

- **输入**：用 `input.open(path)` 或 `input.stdin()` 获取 `Input`，按用途选择
  `read`、`readBlock` 或 `readBytes`。不要直接构造、改字段或打开旧的
  `std/ownedinput`。短读不是 EOF；普通 `read` 在有合法前缀时可先返回。
  需要确认关闭错误时显式调用 `input.close(&source)`；它不会关闭借来的 stdin。
  见[有界读取](input-stream.md)。
- **回环 HTTP**：用 `http.listen()` 得到类型化监听器，用 `http.port(listener)`
  取得端口；接受请求后在需要修改或关闭时传 `&conn`。不要自行交换裸句柄，也不要
  使用旧的 `*Owned` 后缀。见[GET 回环](../examples/loopback-json)和
  [POST 后 GET](../examples/rest-json-loopback)。不把回环示例当公网服务；没有 TLS、
  DNS、chunked 或连接复用。
- **CSV**：读取或转换时可显式校验已经完成的表头；普通 CSV 不自动施加表头政策。
  [CSV→NDJSON](../examples/csv-to-ndjson)与[反向转换](../examples/ndjson-to-csv)
  说明各自的空值、错误偏移与缓冲界限。[双列计数](../examples/csv-group-count)
  使用两层 Map，避免拼接歧义并保留首见顺序；没有开放元组键。
- **JSON**：需要拒绝未知或重复根键时选严格入口；不要把它当成旧宽松根对象选择的
  等价替换。[配置检查例子](../examples/json-config-check)给出实际入口。
- **工具**：历史说明中的“RC2 不支持 `test/fmt`”只描述 RC2。此源码候选可以用
  [原生测试](native-test.md)及[只读格式检查](native-fmt.md)；不要将格式化输出重定向回输入文件。

两个最小示例可以分别存为普通 Yavo 程序。关注区别：无匹配的后缀是 `none`，
末尾匹配的后缀是有值的空串；可恢复转换只在成功时把源向量清空。

~~~yv
use std/strings

fn main() {
    let (name, rest) = strings.splitOnce("key=value=rest", "=")
    assert(name == "key" && (rest ?? "") == "value=rest")
}
~~~

~~~yv
fn main() {
    var bytes: Vec[byte] = [65, 195, 169]
    let text = String.tryTakeUtf8(&bytes) catch _ { panic("unexpected UTF-8 error") }
    assert(text == "Aé" && bytes.len() == 0)
}
~~~

## 证据和已知限制

- Harness 对 **历史 D50** 的 Linux x86-64
  Full 核对了三份通过回执：语义 2,241 项、自举 14 项、应用 7 个，语义与应用验收
  各自含独立回放，四步均退出 0。私有 M1 的最终树另通过了 Linux Full；两者都不替代本公开快照精确 SHA 的 Full，也不代表 macOS / Windows。D51/D52 只增加测试和说明，常驻测试仍需[显式运行](../examples/stdlib-native-tests)。
- [性能表](m1-performance.md)按工作负载列证据。D50 降低累计申请字节，不承诺普遍提速。
  D44 的内存收益不能抵消部分负载回退；D47 的短表单回退在多核复现；两者都未纳入。
  D29 保持整数切片接口；D32–35 的推断候选没有合入。[实验索引](../experiments/INDEX.md)
  列出主线内容、未采用候选和复现入口。
- 仍不承诺完整 v1、任意目标的原生运行、通用网络框架、稳定的编译指纹或 C ABI。
  `verify` 仍可能因证据不足而报告 `not_verified`。不要将
  [旧设计契约](stdlib_contract.md)当作当前实现清单，也不要依赖错误全文或实验性字段。

## 下一里程碑（建议）

1. 先完成公开快照的独立披露复审、最终精确 SHA 的 Linux Full 与独立复验，再决定是否快进；
   macOS / Windows、三平台包装与干净安装各保留自己的验证门。
2. 以现有 CLI 和常驻回归为基线，完善文档与目标平台验证，记录真实兼容投诉，再决定哪些实验接口可承诺稳定。
3. 只在有真实用例、可复现反例和清晰性能门的情况下继续推断、借用与运行时优化；先独立实验，
   无稳定收益不合入。暂不为扩充 API 数字增加平行机制。
