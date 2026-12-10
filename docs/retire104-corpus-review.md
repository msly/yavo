# retire104：最终 622 原稿与生成 C 复核

最终复核比较 Full103 的 stage2 与 `qualified-seed-fix5-work/run/s2/yavo-selfhost`，输入保持 `selfhost/tests/original-corpus.json` 的全部 622 份原始字节。清单 SHA-256 为 `a6fef66afce2c2e2d87c6a7df3cd5b98e5bb33f41516c4e945db88931d5669b0`。

| 检查 | 结果 |
| --- | --- |
| 接受 / 拒绝分类 | 622 / 622 保持一致；394 接受、228 拒绝 |
| 接受原稿的 C 导出 | 394 / 394 成功 |
| 新旧 C 原始字节完全相同 | 361 / 394 |
| 仅 Arena panic 位置变化 | 4 份、27 个位置参数 |
| 仅新增未引用类型别名 | 29 份、43 个 `RefMut` 别名 |
| 完整 check stdout/stderr 原样 | 618 / 622 |
| 原注释支持的拒绝诊断修复 | 4 份，由 `U0001` 改为 `E0102`，仍拒绝 |
| 冻结预期或哈希更新 | 0 |

不能将本次结果写成“394 份生成 C 原始字节全部一致”。33 份生成 C 有明确变化；原始新旧 C 均完整保留。

## 生成 C 的受限保持性证据

Arena 预期先由旧 C 和对应 Yavo 原始源码推导：将 `get`、`getMut`、`getCopy`、`has`、`remove` 的 panic 位置从方法名起点移到接收者起点。推导程序在写出 `expected-from-old.c` 后才读取候选 C。4 份涉及 `modules/arena/main.yv`、`p0/run_arena.yv`、`p0/run_arena_drops.yv`、`p0/run_arena_sync.yv`，共 27 处；没有不能解析的接收者。

另外 29 份 C 仅增加 43 个形如 `typedef T *sh_ref_mut_N;` 的声明。原因是下标投影的借用来源分析通过 `types.unary` 登记了投影引用类型，类型声明生成阶段随后输出该别名。它们没有改变旧程序的任何语句。

保持性检查只允许剔除同时满足以下条件的新增声明：名称未出现在旧 C；完整新 C 中该标识符恰好出现一次；声明位于全局类型声明区；右侧类型已在旧 C 中前向声明，或属于明确的 `int64_t` / `bool` 基础集合，或是新旧固定运行时中定义逐字节相同的 `yv_str`、`yv_string`、`yv_vec`、`yv_map`。剔除后剩余字节必须完全等于旧 C 加上述独立 Arena 位置修正。

394 份 C 均满足该检查。新增声明编号没有被复制成新的冻结哈希，也没有把候选生成 C 当作预期。改变程序字节、实际引用新增别名、使用旧 C 和固定运行时未声明的右侧类型，三项控制均被拒绝。

## 四份拒绝诊断修复

| 原稿 | 独立预期依据 | 旧结果 | 最终结果 |
| --- | --- | --- | --- |
| `compiler/tests/p0/errors_box.yv` | 首行原注释 `expect-error: E0102 22:23` | `U0001`，22:23 | `E0102`，22:23 |
| `history/v0.4/yavo-tests/check/T-A3f.yv` | 第 21 行原注释 `ERROR E0102` | `U0001`，21:23 | `E0102`，21:23 |
| `history/v0.5/yavo-tests/check/T-A3f.yv` | 第 21 行原注释 `ERROR E0102` | `U0001`，21:23 | `E0102`，21:23 |
| `yavo-tests/check/T-A3f.yv` | 第 21 行原注释 `ERROR E0102` | `U0001`，21:23 | `E0102`，21:23 |

四份原稿都在 `link(&n.left, &n)` 中，第二个 `inout` 实参访问已被第一个实参独占借用的父对象。原源码注释确定错误代码和行；`&n` 的源码起点确定第 23 列。修复使较早的独占实参冲突优先于通用的“模式绑定修改尚未支持”诊断，没有改变接受 / 拒绝分类。

## 冻结门禁范围

Full 的 `selfhost/bootstrap.py` 对本次 stage1、重复导出和 stage2 的 C 做字节比较，并真实执行 Debug / Release；它没有用历史生成 C 哈希代替语义预期。`selfhost/frozen_core.py` 对这 622 份原稿固定源字节和接受 / 拒绝分类。此次新增声明不要求更新这两处冻结预期。

普通驱动 `driver49/main.yv` 已额外用旧 stage2 和最终 stage2 实际导出 C，两份字节完全相同，未触发上批驱动历史 C 哈希迁移问题。

## 开发证据位置

完整原始命令、stdout/stderr、源字节、新旧 C、差分和独立推导结果保存在 `build/retire104/corpus-diff-qualified-fix5/`。`final-review.json` 的 SHA-256 为 `86a4c4415d8767f0782da0e4654bb52ee4aecf5a5232c07d2af66cdabb576da6`；`preservation-report.json` 为 `c35457f7758412374ed8a3e69fde7e91c0a50e3b0025a91821ae1f1d81123be4`。比较脚本、Arena 推导脚本、声明保持性脚本一同保存。最初只允许 Arena 位置修正的比较报告仍保留其失败状态；最终复核单独说明 29 份声明及 4 份诊断变化。

这些记录是最终种子的开发差分证据。正式无 Rust 的 Full、双前端独立门禁和三平台 CI 资格分别由其自身回执确认。
