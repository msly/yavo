# SH-3 接替清单（2026-12-01）

> **2026-12-02：本清单已被取代。** 接替改为“立即切换、之后在 Yavo 里扩充”（docs/decisions.md 第十一节、HANDOFF.md 第 36 节）。下文的工作包、批次估计和覆盖率目标仅作历史记录；394 个原稿的覆盖率不再是验收目标。

SH-2 固定点已完成，SH-4 独立应用 3/3。SH-3 的结束条件是 selfhost 覆盖约定的 stage0 语义和日常工具链，并成为默认入口；第53、54批固定原语料入口覆盖均为135/394，第55批为152/394（75/224独立模块图）、第56批为165/394（82/224图）、第57批为175/394（88/224图）、第58批为181/394（90/224图），不能替代此验收。

第54批审查全部34类AST表达式的借用结果来源，修复Match合流和分支提前清理边界，并将第53批三份来源/逃逸边界迁移为拒绝合同：stage0现报E0305/E0303/E0303，selfhost仍为U0001/U0001/E0303。本机Core已通过；固定原622/394集合逐路径无变化，新增功能覆盖为0。三平台Core和独立性能/P0 sanitizer资格均已通过，精确producer与失败修正见第54批验证索引。

第56批通用位置更新、catch表达式和拥有Optional循环已通过本机Core123/123及固定点，实际新增13路径/7图。31项新合同、4项原字节升级和1项诊断对齐均有独立参考；三平台Core已于producer e80ac318通过；[56原生证据](../compiler/validation/batch56-native-core-2026-11-30.json)。当时遗留多local owner来源、引用和普通视图赋值/最后使用，不能据该批关闭完整工作包。[56证据](../compiler/validation/batch56-delivery-2026-11-30.json)。

第57批通用Ref/RefMut、来源集合、Map借用和移动/析构性质拆分已通过本机Core158/158、辅助13/13及固定点；最终stage2直接分类1309/1309，另3项组装分类通过（2项运行在Core，diagnostic_original_source仅补stage0/1/2 check，其运行仍属Full），校准504/0/3。固定原稿新增10路径/6图，六图12个产物通过；stage0接受集合和已支持原稿均无移除。三平台Core已于producer ec164a77通过；[57原生证据](../compiler/validation/batch57-native-core-2026-11-30.json)。[57闭包与最终证据](../compiler/validation/batch57-sh3-closure-2026-11-30.json)。

第58批通用泛型函数/结构、显式实参、纯推断与Copy/Eq/Ord共同实例化已通过本机Core123/123、辅助13/13和固定点；35项新合同、2项原字节升级，最终分类1344直接+3组装、校准518/0/3。原稿实际新增6路径/2图、两图4个Debug/Release产物通过；stage0接受集合及原稿字节不变。stage0统一修复布局环、Copy/drop未完成属性与延迟约束检查，6项Rust及113项P0诊断通过。55 Full及56、57、58三平台Core均已闭合，58首次容量取消及403已由用户重跑解决。[58原生索引](../compiler/validation/batch58-native-core-2026-11-30.json)。[58证据](../compiler/validation/batch58-delivery-2026-11-30.json)。

## 固定工作包与批次报告口径

沿用本表8个工作包，编号SH3-01至SH3-08；仅整包验收条件全部满足并绑定证据后计为完成，部分交付继续计入剩余。第53批基线为**已完整验收0/8、剩余8**；SH-2固定点和SH-4应用3/3单独记录，不混入SH-3分子。

每批报告附一行“SH-3工作包：已完成X/8、剩余Y；原稿覆盖：第51批125/394→第52批125/394→第53批135/394→本批结果”，同步更新[工作包台账](../compiler/validation/sh3-progress.json)。覆盖同时保留去重模块图；stage0正确性修复导致的原稿重分类另列，不重写历史分母。

原估计窗口保留到第65–66批，不随批次自动后移，当前进度风险已增加。SH3-01原53–55、SH3-02原54–57窗口均未兑现，其后预计58的收口也未完成；拥有模式载荷隐式别名、临时投影和Optional/unit边界当前估计59。SH3-03的7项原约定条件已映射到55–58实际合同，完整三平台资格链闭合；当前已完成1/8、剩余7。方法和接口仍归SH3-04，不能把本批泛型入口增加当作整包关闭。

下表是按完整工作包安排的估计；相互依赖允许并行，批次不是性能/功能承诺。每完成一包，用原语料阻塞集合重排剩余工作，不以首错路径数承诺增量。

| 剩余项 | 验收标准 | 估计批次 |
| --- | --- | --- |
| SH3-01 用户 enum＋通用 match | 第53批通用模式与Error合流、第55批组合载荷、第57批引用/多来源已交付；剩余共同模式载荷别名、临时投影来源及精确借用闭包 | 原53–55；58估计未达，当前59 |
| SH3-02 Optional/Result 模式和拥有载荷 | 原语料需要的拥有/嵌套 payload、字段/容器、匹配、try/catch 与提前退出；正向原稿通过，错误码/资源拒绝用例无回退；拥有载荷隐式别名及范围边界尚待闭合 | 原54–57、58估计未达；当前59 |
| SH3-03 完整元组（按 stage0 已支持范围） | Copy/拥有字段、任意已支持元数、容器元素、结构字段、参数/返回、字段投影及析构；Copy Vec 作为共同布局/生命周期的一部分 | 54–58；第58批按原约定stage0范围完成 |
| SH3-04 泛型与接口 | stage0 已有泛型函数/结构、约束与接口调用；单态化、所有权与 Send/Sync 规则一致；未实例化函数等既定边界明确 | 57–61 |
| SH3-05 其余原语料语义与库缺口 | 按完整集合推进数值/Map/Set、方法/闭包、并发等；固定 394 个 stage0 接受入口逐个有结论；严格子集 0 越界、0 已支持退步；源码/模块图去重同时报告 | 59–64，按扫描结果再估 |
| SH3-06 日常构建与分发 | 原生 build/run JSON、锁定后端安装/离线、交叉目标、缓存/PCH；干净目录独立构建，三平台原生执行；默认命令不偷偷委托 Rust 前端 | 60–64 |
| SH3-07 现有工具入口与结构化诊断 | 对齐 stage0 已交付的 check/fix/verify/allocations/toolchain；明确错误码、源范围、多文件与 stdout 协议；outline/type-at/explain/doc/audit 仍按原产品路线另列，不能冒充 stage0 已有能力 | 62–65 |
| SH3-08 默认接替与平台收口 | 干净检出由 selfhost 完成自身和既有应用的常规开发；完整门通过；回滚入口保留；Windows/macOS 各套件缺口逐项关闭或列明不适用 | 65–66 |

第57批最终分类中，patterns53的59项和tuples55的36项全部符合合同且无U；options56的31项、references57的36项也全部符合合同，其中U均为已声明的stage0共同边界。当前完整工作包为1/8、剩余7，03已按原约定stage0范围完成；01/02仍保留：`batch48_optional_borrow_move`的拥有载荷隐式别名、`unsupported_optional_unit`和公共unit字段边界仍是selfhost独立U；`matchValue`仍有临时owned projection的显式U守卫。后者本轮只作源码审查，不能包装成新独立用例已验收。

泛型、Box/用户方法、Map的enum值、Heap的tuple元素和闭包分别归后续能力依赖，不统算成enum/Optional/tuple表示失败。Result字段、Optional比较/打印、tuple.clone/len和现有RefMut存储限制属于stage0共同边界；普通tuple比较双方均E0501。另有合法的同型inline/Box内容转发被新stage0保守拒绝：`of x`只表达来源参数，不能区分投影位置；此限制单列于57闭包索引，不能标为危险负例或据原稿零回退作普遍无回退结论。

03范围来自第52批初建路线图；更早交付已明确Unit元素与显式单元素类型边界。已有位置Tuple解构的C8借用描述与原型消费行为仍有文档/规范冲突，详见[原始范围审计](../compiler/validation/batch58-sh3-closure-2026-11-30.json)。

第59批优先修复每次声明扫描全表达式池的新增成本，以独立runner同输入成对测量；01/02剩余机制的覆盖收益目前不可估，方法4路径/4图、方法+接口15/10仅为保留unknown的模型候选，confirmed=0。[性能分析](../compiler/validation/batch58-frontend-regression-2026-11-30.json)、[完整集合排程](../compiler/validation/batch59-selection-2026-11-30.json)。

性能与SH-3并行推进。2026-11-30用户明确暂停API配置与成本实验，继续55及后续自举；成本实验不再作为待用户配置的阻塞项。12题协议及第54批环境失败回执保留在[`cost-pilot-2026-11-28`](../experiments/cost-pilot-2026-11-28/README.md)。商业门槛仍是单位成功交付总成本比Rust低至少20%，失败任务成本计入，且需要独立重复；当前没有达标证据。

## 标准 Error 并入通用 match

第53批已完成共同Pattern树、变体描述和唯一`matchValue`入口。用户enum、标准Error、Optional和Result共用模式类型检查、矩阵穷尽检查、绑定和清理；旧“仅标准Error”限制已删除。剩余是更广的组合类型、引用及精确借用生命周期，见[本批边界](batch53-patterns.md)。

通用实现采用统一变体描述：名义类型 ID、tag、字段类型、拥有性、借用来源和清理操作。`fs.Error`、`io.Error`、`os.Error`、`process.Error` 作为内建枚举登记，保留各自名义身份和实际 errno/载荷。用户 enum、Optional/Result 使用相同查询接口，布局差异由 tag/field 投影适配。

穷尽/重复判断、载荷绑定、结果类型合并、分支状态合并和析构统一走 `matchValue`。后端可以按布局选 C 的 tagged struct 或 union，但不得保留“标准错误专用 match”与“用户枚举 match”两套语义检查。迁移验收要求删除 `match requires a standard-library error` 的专用限制，原标准错误行为/负例继续通过，并加入同构用户枚举的对照；同形载荷跨名义错误类型仍拒绝。

## 已知平台缺口及补齐安排

| 缺口 | 第55批变更 | 验收状态与剩余边界 |
| --- | --- | --- |
| macOS/Windows Rust原生回归为选定套件 | Full由14扩到20套件，补入build_cache、conformance、harness、p0_regressions、targets、verify；subset_features另跑Release | 第55批Full已通过；非Linux仍为20所选套件，具体忽略及POSIX前提逐测试列明，不称全部Rust等价 |
| Windows env_invalid_utf8 | 保留原POSIX原始字节不适用记录，新增Unicode成功与孤立高/低代理项转换失败 | 第55批Windows原生5项控制及errors55四例24次执行通过，原POSIX字节不适用范围保留 |
| Windows stdin_read_error | 新增实际继承pipe写句柄作为stdin，验证ReadFile失败码5及清理 | 第55批实际继承错误pipe句柄控制通过；旧48例历史清单不改写 |
| Windows峰值RSS | 用保留的子进程Popen句柄查询PeakWorkingSetSize；小/64MiB子进程及128MiB父进程隔离控制 | 第55批Windows父子隔离控制及5次前端样本通过，绑定本轮runner与retained process handle |

第55批本机Core158/158、辅助13/13及固定点已通过；三平台Full、六产物、外部sanitizer及六份归档核验已于producer f457b85完成；精确范围见[Full索引](../compiler/validation/batch55-full-archives-2026-11-30.json)。详细状态在[55验证索引](../compiler/validation/batch55-delivery-2026-11-30.json)。
