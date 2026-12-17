# D1–D52 实验索引

本索引是导航，不是新的冻结清单。**纳入**指当前公开快照包含对应实现或修订，
并不保证该目录中的每个方案都进入生产。**证据**保留冻结行为、反例或复现方式，
不代表提供对应 API。**独立**表示实验未纳入公开快照，不提供历史分支。
原目录、脚本和历史链接未迁移。以[阶段指南](../docs/m1-milestone.md)和
[生成 API 入口](../docs/agent-api-index.md)作为当前用户入口。

| 主题与批次 | 纳入／证据 | 独立试验或边界 |
| --- | --- | --- |
| D1–D3 日志、JSON、CSV、搜索 | [D1](yv-d1)、[D2 JSON](yv-d2-json)、[D2 写出](yv-d2-write)、[D3 遍历](yv-d3-walk)，当前应用见[日志](../examples/log-stats)、[转换](../examples/ndjson-to-csv)、[搜索](../examples/yv-search) | [D2 RSS](yv-d2-rss)是探针；[D3 工作队列](yv-d3-queue)留证，不宣布并行默认或通用加速。 |
| D4–D5 子进程、TCP、HTTP | [D4 有界批处理](yv-d4-procbatch)、[D5 TCP](yv-d5-tcp)、[D5 HTTP](yv-d5-http)，使用[进程例子](../examples/process-batch)及[回环 GET](../examples/loopback-json) | D4 搜索调度实验不纳入；D5 资格证据只保留脱敏摘录，不将历史日志当使用指南。 |
| D6–D9 CLI、诊断与开销 | [参数](yv-d6-args)、[check](yv-d7-check)、[错误](yv-d8-errors)、[NDJSON](yv-d9-ndjson) | 小样本不能当通用前端或运行时指标，见[性能对照](../docs/m1-performance.md)。 |
| D10–D12 原生 test / fmt | [D10](yv-d10-test)、[D11](yv-d11-fmt)、[D12](yv-d12-fmt)，当前[测试](../docs/native-test.md)及[格式化](../docs/native-fmt.md) | 格式化只读且不替代类型检查。 |
| D13–D18 流式 CSV、输入、搜索、二进制和 URL | [CSV 读](yv-d13-csv)、[流输入](yv-d14-stream)、[单次打开搜索](yv-d15-search)、[Base64](yv-d16-base64)、[解码优化](yv-d17-base64)、[URL](yv-d18-url) | 以[输入指南](../docs/input-stream.md)和当前例子复验，不复制旧临时输入方案。 |
| D19–D26 所有权收敛与时间 | [POST](yv-d19-http)、[连接所有权](yv-d20-http)、[字段](yv-d21-fields)、[比较](yv-d22-compare)、[旧拥有输入](yv-d23-input)、[时间](yv-d24-time)、[现行输入](yv-d25-input)、[现行 HTTP](yv-d26-http) | 旧 `ownedinput` 和 HTTP 的双轨形式仅供迁移证据。见[时间例子](../examples/normalize-timestamps)与[回环 POST](../examples/rest-json-loopback)。 |
| D27–D31 导入、推断与迭代 | [导入](yv-d27-imports)、[限定调用](yv-d28-inference)、[迭代反例](yv-d29-iter)、[切片](yv-d30-slice)、[架构分析](yv-d31-inference) | D29 独立泛型窗口未合入，现行 `nextAdjacent` 仍为 `[]int`。D30 只纳入经回归的编译器有限改进；D31 证据不是新推断路径。 |
| D32–D35 推断原型 | 快照保留 [D31 反例入口](yv-d31-inference) | 目标选择、签名查询及接入诊断工作均为独立候选。保留归档，不新增继承承诺。 |
| D36–D42 API、严格 JSON 与比较 | [索引生成](yv-d36-api)、[D39 严格 JSON](yv-d39-json)、[D40 转义成本](yv-d40-json)、[D42 比较](yv-d42-compare) | D37 搜索配置、D38 ASCII、D41 Eq 原型未纳入。**D39 随 D40 纳入**。比较写法见[运行示例](../examples/tuple-compare)。 |
| D43–D46 CSV 组键、表头、字符串借用 | [D43 键类型证据](yv-d43-keys)、[分组例](../examples/csv-group-count)、[表头](../examples/csv-to-ndjson)、[单切](../examples/strings-native-tests) | D44 分组内存候选未纳入。D45 有显式表头策略，不改变普通 CSV；D46 结果只借自输入。 |
| D47–D52 UTF-8、输入与长期回归 | [D49 原语](yv-d49-utf8-owned)、[D50 读取](../docs/input-stream.md)、[D51/D52 常驻用例](../examples/stdlib-native-tests) | D47 URL 优化与 D48 调查独立。D49–D52 的集成成果均在快照中；不把它们列为淘汰项。D51/D52 不扩现有 Full。 |

对当前用例，先读同目录的 README／合同和冻结清单。历史双端对照脚本及其 SHA 仅作研究证据；
没有原始对照输入时请勿把当前快照当作旧端。独立分支和私有归档不公开。不要用较新编译器重写旧真值；不要
从历史录制日志推测当前 API。查看[验证范围](../docs/validation-tiers.md)了解
哪些入口由现有 Full 调用，常驻原生测试和诊断脚本需按[说明](../examples/stdlib-native-tests)显式执行。
