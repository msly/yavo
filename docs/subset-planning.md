# Selfhost 子集选题：完整语法图、阻塞集合与兑现收益

## 第58批选题：通用函数与结构泛型

第57批实际覆盖175/394、88/224独立模块图。按冻结原稿的完整已识别阻塞集合，函数/结构泛型、显式类型实参与推断的最小组合对应6路径/2图；加方法为10/6，再加接口为21/12。unknown保留，计划确认收益为0。两个图的原稿输出在实现前冻结：`T-E1p`的Wrapper[String]为`abc\n`，`T-O7`的Ord+Copy函数为`9\n`。

本批通过共同类型环境、名义实例缓存、函数实例队列和纯类型推断交付最小组合；方法与接口仍在后续范围。构造名和类型注解由共同解析器区分角色，Result类型随实例环境解析，循环重放复用稳定的实例ID。实际新增覆盖和阶段资格以最终stage2扫描及交付索引为准。[冻结选题索引](../compiler/validation/batch58-selection-2026-11-30.json)、[设计计划](batch58-generics-plan.md)。

## 第57批选题：引用与借用来源

第56批实际覆盖为165/394、82/224独立模块图。第57批以该冻结扫描为输入，把实际首错中已识别的视图重绑定、多本地拥有者和最后使用限制补入集合；即使已有其他结构阻塞，未识别的首错也保留到unknown。原稿、旧检查结果和历史profile均不改写。

| 工作包 | 模型候选路径 / 模块图 | 当前含义 |
| --- | ---: | --- |
| 仅通用引用 | 5 / 3 | 仍需来源与生命周期验证 |
| 仅Map借用 | 0 / 0 | `run_fields`还需要视图重绑定，不能算单项收益 |
| 引用、Map借用、重绑定、最后使用及多来源 | 10 / 6 | 本批完整机制范围；尚未计为实际覆盖 |
| 泛型、接口、方法及泛型构造 | 20 / 11 | 后续通用工作包；未测实现成本，不宣称前者收益更优 |

本批选择引用与来源集合，是为了收口SH3-01/03的共同表示与安全依赖。6个独立原稿已在实现前冻结期望值：4个引用/Map图和2个视图图；最终候选必须在原字节上检查并执行。计划的confirmed_full_unlock仍为0，交付索引再记录实际差集。[逐入口集合与计划](../compiler/validation/batch57-plan-2026-11-30.json)。

## 第53批历史快照

最终stage2原稿135/394、完整模块图68/224，较52批增加10路径/6图；raw已接受入口误报0，run/panic夹具校准399/399（3个source_prefix组合显式跳过）。用户enum、嵌套match和String/Named拥有Optional组合已兑现；259个剩余入口仍保留结构、流敏感和容量unknown。不能称为全部语义阻塞集合。

| 剩余通用工作包 | 模型候选路径 / 模块图 |
| --- | ---: |
| 泛型、接口、方法与泛型构造 | 14 / 8 |
| 完整元组及组合布局 | 9 / 5 |
| 仅Copy元组Vec | 6 / 2 |

这些是候选而非已确认解锁；枚举/模式的共同基础扩大了后续组合收益。元组/组合包的9路径/5图由Copy元组Vec的6/2、拥有元组及结构组合的1/1、仅Optional/Result组合的2/2构成，不能全部算作元组收益。泛型包的8图中有3图的已建模阻塞仅有methods，其余5图包含泛型或接口的不同组合。

下一批先关闭已发现的stage0 Match来源缺口，随后暂接完整元组与组合布局，补齐本批拥有载荷表示和清理的剩余边界；这个排期依据实现连续性。索引未测两包的实现成本，不能据候选数宣称元组包成本收益更优；开工前须拆解两包的实际依赖并重排，不能把14/8或9/5写成覆盖承诺。[第53批逐入口集合](../compiler/validation/batch53-subset-blockers-2026-11-28.json)。

## 第52批工具与规划快照


批次：52。原语料冻结于第 51 批 `61b17c4`；最终扫描使用第52批核心自举的实际 stage2 和 batch52 profile。原语料保持 622 个路径；stage0 接受 394 个，selfhost 接受 125 个，覆盖未变。新分析命令不参与正式编译，也不改变 `check` 的首错及退出行为。

## 工具与证据

`subset_sweep.py` 对同一入口先执行 stage0/selfhost 的真实检查，再调用 stage0 的只读 `subset-features`。后者复用 `Project::load`、完整 AST 和已检查的 HIR；跨越 selfhost 的首个 U0001，访问全部声明、函数体、模块、模式和已实例化类型。未调用的普通函数也会检查；未实例化泛型函数的语法体仍访问，不虚构其尚未实例化的类型。

每个原入口记录：

- 原源码身份、完整模块图身份、实际 stage0/selfhost 结果。
- 所有**当前模型已识别能力**的集合及源文件/行列证据；模型未穷尽所有结构限制。
- `unknown` 中的未决条件；未建模的结构、借用/移动/来源追踪以及实现容量限制分别保留 unknown。
- 路径数、入口字节去重数、完整模块图去重数。现有样本后两者碰巧相同，代码仍分别计算；集成测试包含“入口相同、依赖不同”的反例。

**本批实现的是完整语法/类型图遍历和已识别阻塞集合，还没有做到所有 selfhost U0001 的穷尽诊断。** 269 个未接受入口保留结构与 flow-sensitive unknown。不得把 `ast_complete=true` 改写成“全部语义阻塞已知”；`semantic_complete` 仍为 false。8 个入口的首个阻塞本身就是未建模的视图来源或拥有元素下标限制，原诊断完整保留。下一步应逐类复用/抽取正式检查器的能力判定，不能维护一份会漂移的关键词清单。

收益排序采用当前模型的候选估计：设入口已识别特征为 B、计划能力为 F，只有 B ⊆ F 才进入 modeled_candidates。由于模型仍可能漏报或误报，这不是严格上界，更不是实际新增覆盖。只有用实现后的实际 selfhost 对原字节复验才能回填 confirmed_full_unlock；当前确认值全部为 0。即使 selfhost 已接受，raw 模型标记也保留并列入 profile_false_positives，不能清空来伪造校准成功。

运行方式：

```sh
python3 selfhost/subset_sweep.py \
  --selfhost PATH_TO_FINAL_STAGE2 \
  --stage0 PATH_TO_STAGE0 \
  --analyzer compiler/target/release/yavo \
  --corpus selfhost/tests/original-corpus.json \
  --json compiler/target/subset-sweep.json
```

当前默认 `--profile batch58`；回测使用对应历史profile（batch51、52、53、55、56、57）。只读 CLI 为 `yavo subset-features file.yv [--profile batch51|batch52|batch53|batch55|batch56|batch57|batch58]`。它加载源码而不执行用户程序、不生成 C、不修改输入。新增profile只调整已实现的结构能力，流敏感限制和实现容量仍保留unknown，必须由当前编译器实际检查校准。

622 路径的固定清单已入库；其中 30 份过去被 ignored 的 R5 原始副本纳入 git，保持原路径、原字节，clean CI 不再依赖服务器残留文件。新的成本实验样本不进入这个固定分母。

## Copy 元组 Vec 的真实选题范围

旧首阻塞统计为 22 路径 / 8 份入口。完整图的已知结构条件把单独实现 Copy 元组 Vec 的候选压到 **6 路径 / 2 份模块图**，均为 R5 的两份连通域程序；这是候选估计，尚不是已实现收益。

| 原始任务组 | 路径 / 图 | Copy Vec 之后仍存在的已知结构阻塞 |
|---|---:|---|
| R5 yavo-a、yavo-b T05 连通域 | 6 / 2 | 无其他已建模阻塞；借用等 unknown 仍需实现后验证 |
| R5 yavo-a、yavo-b T03 区间管理 | 6 / 2 | sortBy、闭包、序列 join |
| R5 yavo-a、yavo-b T06 并行编码 | 6 / 2 | scope、spawn、join 并发 |
| R4 T05 课程调度入口及其模块图 | 1 / 1 | 拥有型元组 Vec、sortBy、闭包、序列方法 |
| T-O5p 的三个历史版本 | 3 / 1 | 带捕获闭包与 sortBy |

另外三份首错为元组 Vec 的程序持有 String，属于拥有型元组，不计入 Copy 候选。拥有型字段的移动、部分消费、析构与借用不可由 Copy 路径直接外推。

| 待补能力组合 | 模型候选路径 / 完整图 | 解释 |
|---|---:|---|
| 泛型、接口、方法及显式泛型表达式 | 10 / 4 | 加上通用引用后更高；不是孤立泛型语法即可实现 |
| Optional/Result 模式 | 5 / 3 | 只含模式组合；拥有载荷另计 |
| 完整元组组合 | 7 / 3 | 包括 Vec、拆构、组合字段；闭包/排序仍排除 |
| Copy 元组 Vec | 6 / 2 | 上表两份 T05 |
| 用户 enum payload + 通用 match | 0 / 0 | 原语料同时使用方法、Optional/Result、拥有载荷等，必须按组合交付 |

这些数字限制“下一批可增加多少覆盖”的承诺，不改变通用特性的优先方向。先建立共用 enum/pattern 表示，再按组合验收用户 enum、Optional、Result；避免为了一个计数再扩标准 Error 的特殊分支。

## 第52批的标准 Error match 合流设计（第53批已按共同路径实现）

当前语法已共用 `parser.matchExpression` 和 `MatchArm`，特殊逻辑集中在 `codegen.matchValue`：它只接受 `.StdError`，用 `standardVariantCount/standardVariant` 查询变体，并假定 payload 是单个 int，绑定调用 `declareErrorBinding`。通用化应在这条路径上扩展，不新增另一套 `match` 发射器。

1. 在类型注册表统一描述名义 enum 身份、变体标签、payload 类型和布局投影。fs/io/os/process Error 作为预定义 enum 描述符注册；Utf8Error 保持 Copy struct，作为普通结构载荷使用。保留既有 Error ABI 的 tag/payload 布局，但不保留独立的匹配算法。
2. `MatchArm` 的平面 payload token 列表改为模式节点树，统一表达 Wild、Bind、Case、Some/None、Ok/Err；所有模式经同一类型检查、覆盖检查及绑定计划。
3. 将 `declareErrorBinding` 替换为通用绑定计划的发射：Copy 值复制、只读已有 place 借用、拥有临时值移动。分支合流继续共用现有 moved/source state；未绑定拥有字段在规定作用域析构，防止双重释放和提前释放。
4. `matchValue` 接受共用判别形状，发射同一分支过程。Optional/Result 的 has/ok 表示通过标签/投影适配器进入同一过程；适配器只负责存储布局。
5. 首次通用 enum/match 交付必须让现有标准 Error 测试走共用路径；删去“仅 StdError”分支以及硬编码 payload int/arity 判断。核心验证覆盖原标准 Error 行为、用户 enum Copy/拥有载荷、名义类型不混用、穷尽性、单次求值及分支退出清理。重型内存门随该所有权里程碑运行。

## 第52批验证与剩余工作（历史）

- 聚焦 Rust 集成测试 `subset_features`：11/11。覆盖跨函数继续、未实例化泛型体、完整模块图、源码不变、字符串/注释不误报、已支持数值辅助/Set、标准 Error 与用户 enum 分类、非法输入拒绝。
- 冻结原 622 路径：394 个 stage0 接受、125 个 selfhost 接受、228 个 stage0 拒绝；0 越界、0 超时、0 异常退出。
- 当前接受的 125 个入口：raw profile 误报 0。另对当前 run/panic 原样 fixtures 做只读校准，354/354 raw profile 无误报，3项需 source_prefix 组合，明确跳过；不执行C程序。
- 独立审查及校准修复了 Host/RemoveDir、some、Vec[int]{} 的误报，并补齐标准Error容器、byte/str排序、Set迭代、Vec[str] Result、Heap comparator调用等漏项的回归。
- 未决：正式 checker 的流敏感能力判定尚未可恢复收集，不能报告“全部 U0001 已穷尽”；ranking 仅作候选估计，不能作严格上界。
- 下一轮首先抽取来源/移动能力判断，按不可变分析状态收集所有约束；为每一项新增能力记录旧集合、实现后实际新接受集合及预测误差。若不能安全模拟，则保留 unknown，不改测试、不删源码、不继续损坏的 parser 状态。

逐入口集合和候选列表见 [批 52 阻塞索引](../compiler/validation/batch52-subset-blockers-2026-11-28.json)。CI 的实际最终 stage2 扫描会随核心自举产物一并保存为 `subset-sweep.json`。
