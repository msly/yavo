# 下一批：动态接口的 Send / Sync 能力

`channels79` 已接受 **390/394** 原稿，独立源码／模块图 **222/224**；剩余 **4 路径 / 2 份不同源码**。最终编译器身份、来源哈希与复扫结果见[交付证据](../compiler/validation/channels79-delivery-2026-12-04.json)。下一批 `dyncaps80` 接通动态接口能力后缀、构造校验、能力降级及线程组合；直接原稿目标为 **4 条路径 / 2 份不同源码**，实际接受增量以最终复扫为准。

这些目标承接[上一批依赖计划](threads78-next-channels.md)。首错只记录编译器最先遇到的阻塞；消除这组首错后仍须编译、运行整份原稿，不能据此宣布全部语言或标准库完成。

## 完整原稿与来源

| 原稿及同字节副本 | 路径数 | SHA-256 前 12 位 | 完整程序目标 |
|---|---:|---|---|
| [run_safety_combinations](../compiler/tests/p0/run_safety_combinations.yv) | 1 | `67d7bcc2804e` | `Box[Named + Send + Sync]` 经结构体和 Arc 跨线程读取；同时保留借用文本、拥有值传递、递归 Box、Mutex 及拥有型容器 clone 的既有行为 |
| T-P2p：[v0.4](../history/v0.4/yavo-tests/concurrency/T-P2p.yv)、[v0.5](../history/v0.5/yavo-tests/concurrency/T-P2p.yv)、[当前](../yavo-tests/concurrency/T-P2p.yv) | 3 | `4eee0787b188` | `Box[Named + Send]` 消费式传给 worker，虚调用输出 `dog`，线程退出时释放一次 |

第一份源码为 2,119 字节；三份 T-P2p 均为 468 字节。保留四条原路径及其模块图原字节，分别记录路径数与源码／模块图去重数；不改写历史实验的首编、修复次数或判分。

## 冻结语义：能力是擦除后类型的组成部分

裁判为 [check.rs](../compiler/src/check.rs) 的 `resolve_ty`、`to_dyn`、`cap_ok`、`heap_thread_gap`，以及 [types.rs](../compiler/src/types.rs) 的 `dyn_with_caps`、`dyn_base`、`dyn_caps`。Rust stage0 与 runtime 保持冻结。

`Box[I]`、`Box[I + Send]`、`Box[I + Sync]`、`Box[I + Send + Sync]` 是四种完整类型。语义身份由名义接口及两个独立能力位决定；后缀顺序与重复标记规范化，显示顺序固定为 Send、Sync。不同模块的同名接口仍是不同名义类型。

| 已擦除的 T | T:Send | T:Sync | Arc[T]:Send / Sync | Mutex[T]、Channel[T]:Send / Sync |
|---|---:|---:|---:|---:|
| `Box[I]` | 否 | 否 | 否 / 否 | 否 / 否 |
| `Box[I + Send]` | 是 | 否 | 否 / 否 | 是 / 是 |
| `Box[I + Sync]` | 否 | 是 | 否 / 否 | 否 / 否 |
| `Box[I + Send + Sync]` | 是 | 是 | 是 / 是 | 是 / 是 |

表中能力只取决于静态标记，不回溯曾经装入的具体类型。只读引用与 Slice 按被指向类型的 Sync 检查；值的消费式跨线程传递按 Send 检查。Arc 的两个能力都要求内部同时 Send、Sync，Mutex 和 Channel 的两个能力都只要求内部 Send。

结构体、枚举、Tuple、Optional、Result、Vec、Map 等继续递归组合能力；递归访问键保留“完整 Type、当前 Send 或 Sync”二元组。一次 Send 访问不能代替后续 Sync 证明，`Id[T]` 仍是与 phantom T 的能力无关的 Copy 叶子。

## 构造验证与单向能力降级

`to_dyn` 先确认具体 `Box[T]` 的 T 实现目标接口，再验证请求的能力。请求任一能力时，先检查嵌套 Heap 的隐藏 comparator 环境；该证明缺口沿冻结 U0001。随后按 Send、Sync 顺序检查：不满足 Send 报 E0701，不满足 Sync 报 E0702。

| 转换 | 冻结行为 |
|---|---|
| 具体 `Box[T]` → `Box[I + ...]` | 验证名义实现与所请求能力；消费具体 Box，把其指针交给接口对象 |
| `Box[I + Send + Sync]` → `Box[I + Send]`、`Box[I + Sync]` 或 `Box[I]` | 允许去掉能力标记 |
| `Box[I + Send]` 或 `Box[I + Sync]` → `Box[I]` | 允许去掉能力标记 |
| 无标记 → 有标记，或 Send 与 Sync 互换／补齐 | 拒绝；已擦除值没有新增能力证明，沿普通类型不匹配诊断 |
| 一个接口对象 → 另一个接口对象 | 不因底层具体类型可能同时实现两者而允许转换 |

降级保持同一接口基址，目标能力集合必须是源能力集合的子集。沿冻结 `fit`／`to_dyn` 的赋值、参数、返回及 Optional／Result 包装位置接入；不据此增加 Vec、Arc 等容器之间的任意协变转换。

能力后缀只允许在 Box 内的接口名后出现。未知能力、在具体类型后追加能力、错误类型参数等按冻结 `resolve_ty` 拒绝；接口导出与模块查找沿既有规则。`Send`、`Sync` 后缀本身不新增 `std/sync` 导入要求，Mutex、Channel 仍按使用文件检查导入。

## selfhost 实施边界

| 工作面 | 需要完成的机制 |
|---|---|
| [model](../selfhost/model.yv)／[parser](../selfhost/parser.yv) | 在类型语法中保存接口基址及能力标记；完整保留嵌套 TypeRef；把当前 `+` 后缀 U0001 收窄至本批支持语法 |
| [types](../selfhost/types.yv) | Dyn 的 `same`、描述、完整子类型注册和泛型实例身份包含能力；能力检查读取标记；接口实现查询使用基址 |
| [codegen](../selfhost/codegen.yv) 的 `fitValue` | 具体 Box 擦除前校验能力；同接口合法降级只改变静态类型；覆盖 Optional／Result 上下文，操作数求值一次 |
| 动态方法与布局 | `dynamicCall`、接口签名、虚表、clone/drop 包装按接口基址索引，不能把能力变体当成新的声明索引 |
| 组合与后置完成 | 泛型替换、匿名容器、递归名义字段及延迟实例保留完整能力身份；重新完成布局与生命周期属性 |

同一接口的四种能力类型复用 C 接口表示及虚表。需要分开管理语义身份和 C 表示身份，避免重复 typedef／虚表，也避免因 C 类型名相同而让语言类型误判相等。零能力类型的既有生成 C 应保持稳定。

先校准冻结 stage0 合同，再完成 parser／types 与 coercion，最后接通组合和清理。既有接口实现检查、虚调用方法模式、克隆限制及借用来源规则继续生效；本批不增加新的动态方法 API。

## 虚表与单次释放

[codegen.rs](../compiler/src/codegen.rs) 的 `ToDyn` 把拥有指针与实现虚表装入接口对象。能力降级不重新分配对象、不增加引用计数、不复制拥有指针；移动后沿既有规则清空源值。动态对象的析构仍调用实际实现的 drop，再释放原 Box 存储。

消费式动态 self、拥有型参数、借用返回和 inout 接收者复用既有接口调用机制。需验证普通退出、提前 return、try／catch、容器移出及未消费分支，确保虚表 drop 与容器／线程清理不会释放同一个对象两次。

Channel 组合必须覆盖成功发送、关闭返还 `SendError`、recv 移出、最后句柄清理剩余队列。能力位随完整载荷 Type 进入 Optional／Result／合成枚举，错误返还或降级都不得丢失原对象的虚表和所有权。

## 合同与负面裁判

| 合同组 | 必须验证的结果 |
|---|---|
| 身份与语法 | 四种能力组合、顺序／重复规范化、不同接口／模块身份、完整泛型参数和嵌套容器；未知能力与非接口后缀拒绝 |
| 具体构造 | 可发送／可共享对象的正例；含 Rc、Guard 的反例；Send 与 Sync 独立失败和诊断优先级；嵌套 Heap 保留 U0001 |
| 降级 | 双能力到单能力／零能力、单能力到零能力；反向、横向及跨接口拒绝；赋值、参数、返回与冻结允许的包装上下文 |
| 虚调用与析构 | readonly／inout／sink self、拥有参数、借用返回、Drop 计数；降级前后虚调用一致，移动后单次释放 |
| 结构传播 | Box、Optional、Result、Tuple、Vec、Map、struct、enum 与递归结构；泛型 late instance；同接口不同能力不得混淆 |
| Arc | 双能力对象可跨线程借用和移动；只含 Send 的结构、嵌套 Vec 与 enum payload 仍拒绝，分别校准 E0702／E0701 |
| Mutex | Send-only 动态对象进入 Mutex／Arc[Mutex[T]] 后的跨线程加锁；缺 Send 的对象拒绝；Guard 不跨线程 |
| Channel | Send-only 动态对象的队列传递、关闭返还、接收后继续虚调用及析构；缺 Send 的构造拒绝；嵌套能力身份完整 |
| 保留边界 | 泛型 `T:Send/Sync` bound、Atomic、Heap comparator 能力、既有接口／线程限制各自保持冻结诊断 |

负面原稿优先使用 [errors_threads](../compiler/tests/p0/errors_threads.yv) 的 `boxNotSend`／`unknownCap` 与 [errors_thread_caps_nested](../compiler/tests/p0/errors_thread_caps_nested.yv) 的四种 Arc 嵌套失败。首错模式下按独立函数拆出最小合同，保留原文件整体差分；不以修改原稿绕过诊断。

所有新合同先记录 stage0 的 check、诊断及适用的构建／运行结果，再确立 manifest 预期。可能产生无效 C、悬垂访问或数据竞争的冻结接受边界只做受控 check／emit 审计，不执行不安全产物；有依据的窄 U0001 单列证据。

## 原稿验收与门禁

1. 以 channels79 最终已验证提交为比较基线，保存四条目标路径及整个模块图的 SHA-256、冻结 stage0 身份和新增合同清单。
2. 用最终 stage2 编译四条未改字节原稿，实际构建、运行并与冻结输出比较；拥有型路径启用分配检查，Drop 合同同时记录计数和顺序。
3. 完整复扫 622 份原稿；已接受原稿的退出码、首个诊断及生成 C 差分须零回归。分别报告路径覆盖和独立源码／模块图覆盖，不预填接受数字。
4. 完成新增合同与旧边界晋升、最终 Core、辅助检查、子集全量校准、自举 C／二进制固定点；按既有流程更新并校验种子 current。
5. 推送后等待 Linux、macOS、Windows 的 Seed bootstrap 与 Native 实际通过，记录实现提交、run/job 身份、成功与策略跳过项目；CI 结果绑定最终实现源码。
6. 同步 HANDOFF、selfhost README、agent-regression 与交付 JSON；保存失败／修正证据及来源哈希，历史活受试者测量不随本批功能覆盖改写。

门禁取 [validation-policy.json](../tools/ci/validation-policy.json) 与[分层验证规则](validation-tiers.md) 的实际策略；`dyncaps80` 是能力批次名，不替代 policy 的 legacy batch 计数。下一批更新比较基线和 Stage B 批次说明；所有权／析构模型、ABI、runtime 或 C 后端若发生大改，按规则升级 Full，不用 Core 结果覆盖必需的 Full。

## 覆盖完成后的后续判断

即使四条目标全部接受，也只证明固定语料里这些完整程序已贯通。下一步仍应按保留 U0001、缺失 API、组合边界和实际使用需求重新排期；有限语料的首错归零不能证明语言完备、所有生命周期组合安全或全部标准库可用。

新增能力的用户体验收益需要新题或新的冷启动会话测量。已有固定题组、历史首稿、修复次数和公开／隐藏评分保持原口径，功能合同通过与 agent 回放指标分别记录。
