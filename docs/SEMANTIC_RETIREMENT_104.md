# 原语义测试独立迁移（第 45 批补充）

`tools/ci/semantic_retirement.py` 从已资格化的无 Rust Full 自举取得 stage1 与 stage2，执行原 Rust 测试保存的语义和原生断言。输入放在 `tools/ci/semantic104`，不加入 Full 的模块闭包；Full 资格与这批独立原稿分别绑定，不能用其他语义家族的通过数替代本矩阵。

## 冻结来源与范围

原始提交为 `82ed3252026e240abb584697727308b5bb95c954`。`originals/*.txt` 保存完整原 Rust 测试字节，`external/*.yv` 保存原测试读取的两份外部输入，`extract.py` 只解释原字符串、格式展开和固定循环，不调用候选编译器。`manifest.json` 固定来源、每份原稿的字节数和 SHA-256、原测试名及原断言。其冻结 SHA-256 为：

```text
f3ed38a07d21bc6d58f4ee82fe0f7c192548f12cb1ca6e02fa1fbc4bcbaa229a
```

| 原测试文件 | 本门禁原测试 | 检查输入 | 原生程序 | 两前端检查 | 两前端 × 双模式原生运行 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `selfhost_blockers.rs` | 7 | 18 | 0 | 36 | 0 |
| `borrow_provenance.rs` | 9 | 70 | 2 | 140 | 8 |
| `generic_instances.rs` | 6 | 13 | 2 | 26 | 8 |
| `index_assignment.rs` | 6 | 8 | 3 | 16 | 12 |
| `mutref_returns.rs` | 5 | 13 | 3 | 26 | 12 |
| `arena.rs` 前三项 | 3 | 32 | 3 | 64 | 12 |
| 合计 | 36 | 154 | 13 | 308 | 52 |

`mutref_returns.rs` 的 `complex_receiver_fix_remains_candidate_only_and_changes_order_explicitly` 不计入这 36 项，由独立修复候选门禁保存候选、源码未改写、应用编辑、重排输出和分配检查的完整合同。Arena 的五种 foreign Id 查询与五种 C 运行时模式属于 `runtime_retirement.py`；分配效果查询属于独立目标能力门禁。完整原文件仍保留这些测试，manifest 的 `selected_tests` 明示本门禁范围。

检查断言保持原测试的区别：只要求指定错误存在、要求 ERROR 诊断精确序列、要求某代码出现一次、要求总错误数、禁止特定回退代码、首条诊断及 `hoist-argument` 修复标识。原生程序必须通过普通 `build` 驱动，在 Debug/Release 中设置 `YAVO_ALLOC_CHECK=1`，保持原退出码、stdout 和 stderr。原辅助函数要求构建 stderr 为空时继续检查；只要求构建成功的原辅助函数不额外禁止警告。

### 已记录的 first-error 合同迁移

只有 `blockers-03` 与 `blockers-04` 两份局部变量/参数遮蔽 `panic` 的原稿使用明确 disposition。历史 `expected` 仍保存同时包含 `E0001`、`E0013` 的原断言；现行 first-error 合同要求恰好一个 ERROR，首条诊断为 `E0001`，且 `error_count == 1`。门禁禁止把这一 disposition 应用于其他输入，也不接受任意缺失诊断。两前端共四条 disposition 在 receipt 单独计数，不更改历史期望或原稿。

## 原始证据与独立读取

每次尝试保存完整原始命令记录、标准输入方式、环境覆盖、进程树清理记录、stdout/stderr 原始字节、原始输入副本、26 份独立 C 导出、52 次普通构建的二进制和 C，以及 Windows Debug PDB。普通构建通过原生透明后端见证器记录实际 Zig 参数、工作目录、私有 C 和运行时头，逐字节核对独立 C 导出，并检查 `-DYV_ALLOC_CHECK` 与原优化模式真实传到后端。两前端 C 必须一致。

Debug 和 Release 各自运行 clean、leak、counter-underflow 三个原生分配能力控制，共六项。仅设置环境变量或仅凭成功退出不能构成分配检查证据。

`semantic_retirement_receipt.py` 不运行候选程序。它从原始文件重新检查完整顺序矩阵、原语义谓词、输出、进程树完成、后端见证、输入身份、Full 资格及归档逐成员字节；摘要中的 `passed` 只是需核对的字段。正式验证拒绝开发预验收，拒绝缺失运行或额外原始命令。

```sh
python tools/ci/semantic_retirement.py --bootstrap-output FULL --output OUTPUT
python tools/ci/package_test_summary.py --input OUTPUT --output OUTPUT.tar.gz --prefix semantic-retirement
python tools/ci/semantic_retirement_receipt.py --bootstrap-output FULL --output OUTPUT --archive OUTPUT.tar.gz
python tools/ci/semantic_retirement_test.py
```

开发预验收可显式传 `--selfhost-preflight STAGE1 STAGE2`；读取必须额外使用 `--allow-preflight`，其 `formal` 永远为 false，不能由后补 Full 参数升级。

## 修复前证据

以 `final-seed3-work/run/{s1,s2}/yavo-selfhost` 执行的两次开发尝试都保存为失败，不作为正式资格：

| 尝试 | 检查 | 原生运行 | 发现 |
| --- | --- | --- | --- |
| `semantic104-preflight/attempt-unsatukb` | 204/218 | 12/28 | 原五份借用/索引检查差异、两个历史双诊断合同差异、四份原运行程序拒绝 |
| `semantic104-expanded-preflight/attempt-yzfrmc1l` | 294/308 | 36/52 | 保留原七份真实检查差异；新增 24 次 mutref/Arena 原生运行通过；four first-error dispositions 明示 |

第二次真实检查差异为 `index-10`、`borrow-19/42/43/59`、`mutref-06`、`arena-31`；编译拒绝的原运行程序为 `index-09/11`、`borrow-24/72`。候选修复前不会通过修改原期望消除这些失败。19 项 Python 合同负控制已通过；新编译器完成后须重新生成正式 Full 与本门禁证据。


## 独立解引用 place 回归

原 167 份输入及其 `f3ed38a0…` 清单保持不变。`tools/ci/semantic104/place_deref.json` 另冻结四份新增输入，预期由原 `target_signatures_and_indices_run_once_after_the_value` 的求值顺序及只读/活借用合同推导，未使用候选输出。`(*borrow(&values))[index()] = rhs()` 必须输出 `rhs → borrow → index → 7`，各副作用只发生一次；只读返回引用读取值 9，通过只读引用赋值报 E0101，现存元素借用期间取得可写根引用报 E0102。

新增计数单列为 4 个 check、4 次 C 导出和 8 次 Debug/Release/ALLOC 原生运行。fix5 最终两个真实阶段的开发验收完成原 308 个 check、52 次原生运行、26 C 导出、6 个分配能力控制及全部新增矩阵。原始回执 `compiler/target/ci/semantic104-fix5-preflight/attempt-64zeogs7/receipt.json` SHA `535c137fea1e9a440b73dc5a1539cba4d43dd89ecfa76109c2175963d8548464`，471 条原始命令经纯 reader 复验；归档 SHA `ddb55f7a9e42f108dd77dad24d844aa1fe19e5296f08b4b786d06ce95ded8530`，1994 文件、140366307 字节有效载荷。此为正式 Full 前的开发证据；最终交付仍绑定全部 helper 冻结后的 Full 回执。
