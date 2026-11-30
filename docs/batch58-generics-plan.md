# 第58批：通用泛型实例化计划

尚未实施。最小范围是函数/结构模板、显式应用、结构化实参推断与内建Copy/Eq/Ord约束，共用已交付类型的布局、引用和生命周期。

## 范围与候选

依据第57批最终扫表的[正式选择索引](../compiler/validation/batch58-selection-2026-11-30.json)，按每个入口的完整已知阻塞集合计算：

| 联合能力包 | 候选路径 / 模块图 |
| --- | ---: |
| 泛型及必要内建约束 | 6 / 2 |
| 上项＋用户方法 | 10 / 6 |
| 上项＋用户方法＋接口 | 21 / 12 |

全部unknown保留，confirmed_full_unlock=0。仅无约束泛型只有3/1；方法、用户接口/协议调度、泛型方法和泛型enum/interface另列依赖，联合包数字不算泛型实测增量。

## 环境与实例

模板保留唯一AST。TypeParamId使用全局参数池索引；不可变EnvId绑定完整canonical Type，并保留结构selfType：内部裸自名指当前实例，外部裸模板仍错误。显式实参在调用者环境解析，字段、默认值和签名在声明模块及实例环境解析。

函数/结构实例key为“源声明身份＋完整canonical实参序列”，不按名字或布局合并。ConcreteFunction的Copy元数据、具体参数及实参池放共享Registry；types定义记录，codegen注册、排队并生成，函数体文本留输出缓冲。循环replay共用Registry，避免实例ID落在临时Generator副本。签名只存of的形式参数序号，不缓存LocalId、OriginSet或一次调用的权限状态。

先登记Resolving/Queued占位和具体签名，再解析字段或检查函数体；同key递归复用ID，新key不断扩大的多态递归以确定性预算报U0001。所有普通函数都检查，其触发的实例即使main未调用也必须检查；完全未实例化的模板体继续延迟，参数名和约束名仍在声明阶段检查。

Result在当前Env解析后intern；`resultRefs[syntaxId]`不能跨`T ! Error`实例复用。Tuple、Optional、容器和引用同走完整子类型解析。具体实例须先完成字段、按值依赖及isCopy/needsDrop/containsRefMut/carriesBorrow/cloneable收敛；模板槽不生成布局，Resolving初值不作证明。队列排空后统一输出布局、生命周期及函数原型/定义。

## 推断、调用与权限

纯peekType/unify只读取类型，不调用emitExpr，不移动值、修改借用锁或生成C。推断按stage0已有结构规则；无法确定时要求显式实参，不新增返回类型反向推断。确定具体签名后，复用一次左到右实参求值、sink/inout检查、转换和返回来源传播。

约束满足与具体操作能力分开：Copy使用isCopy；stage0认可Tuple递归Eq/Ord、部分Bool的Ord约束，但普通Tuple比较仍E0501、Bool排序操作仍拒绝。实例体复用原运算规则，不增加泛型专用运算或擅自放开新语义。

默认参数不可移动的判定必须是`!isCopy && !consuming`，析构仍只看needsDrop。泛型推断可得到无需析构但非Copy的`?RefMut[int]`，默认参数移动仍须E0401。每个实例重建具体参数来源；Copy且不含借用的结果不因of声明给caller延长锁。借用结果沿用Slot/内容区分与多owner规则；结构借用实参仍E0301，Result错误载荷/容器限制照旧，显式RefMut注解位置与合法推断实例分开处理。

## 必须闭合的风险与验收

旧stage0已错误接受晚实例化的按值环：`Node[T]{next:Node[T]}`在普通函数签名首次实例化时，late_structs路径绕过统一检环。此项是需要修复的风险，不算已支持；所有具体实例必须重新通过按值图检查，直接环E0017，Vec等合法间接回边复用实例。无限实例展开另由预算控制。

先冻结Env、实例表和解析接口。原稿保持原字节，候选实编译/运行后才计收益；错误来源与无限递归控制只check。SH3-01/02模式载荷别名仍单独收口。
