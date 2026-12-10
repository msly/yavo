# P0 普通驱动与诊断迁移

固定原稿来自 `82ed3252026e240abb584697727308b5bb95c954`：113 份 P0 源文件、完整 `p0.rs` 原测试、完整 `alloc_check.rs` 原测试全部保留。`p0_native.py` 对两个合格 Full 前端分别检查原 113 份输入，再按 Debug、Release 通过普通 `build` 构建并执行 50 个正常程序和 15 个 panic 程序。`YAVO_ALLOC_CHECK=1` 由实际 Zig 调用见证核对，panic 原位置和分类继续按原注释断言。

| 独立合同 | 完整矩阵 |
| --- | ---: |
| 原稿 JSON 检查 | 113 × 2 = 226 |
| 正常程序普通构建与运行 | 50 × 2 前端 × 2 模式 = 200 |
| panic 普通构建与运行 | 15 × 2 前端 × 2 模式 = 60 |
| 两前端逐程序 C 导出 | 65 × 2 = 130 |
| 分配计数 clean/leak/underflow 控制 | 3 × 2 模式 = 6 |

原 Rust 检查要求 ERROR/WARNING 的完整 `code line:column` 多重集。自举编译器在该批之前已经采用 `diagnostic_mode=first-error`，解析、检查、生成 C 的首个错误直接退出；非词法错误位置取主 token。原依据见历史提交中的 [`docs/self-hosting.md`](https://github.com/msly/yavo/blob/82ed3252026e240abb584697727308b5bb95c954/docs/self-hosting.md) 与 [`docs/dyncaps80-next-driver.md`](https://github.com/msly/yavo/blob/82ed3252026e240abb584697727308b5bb95c954/docs/dyncaps80-next-driver.md)。固定引用行、原文文件 SHA 和旧资格元数据存于 `tools/ci/p0_native_reference/manifest.json`。

## 独立历史诊断参照

已正式通过 2241/2241 的 Full103 stage2 被单独用于同 113 份原稿的复验；全部原始 stdout、stderr 按字节保存于 `tools/ci/p0_native_reference/raw/`。该历史前端 SHA-256 为 `7decd0c4020c6e483101f535f1ed3c6fc57c73f867c8896aa1350f09365751a2`，对应 Full 回执 SHA-256 为 `30d94245eab19aa4ca6324e5943405277311c7e62a41022f65056e71d27a385a`。历史 stage2/stage3 的 C 与二进制固定点身份同时保留。正式 reader 只读取冻结原始字节，不依赖旧编译器、临时 build 目录或 Rust 工具。

113 份输入中，112 份在 Full103 与 fix5 间的完整 stdout/stderr 字节相同。唯一变化 `errors_box.yv` 从旧 `U0001 22:23` 恢复为原 Rust 注释要求的 `E0102 22:23`；该期待直接来自原稿，不取自 fix5 输出。原警告 `W0001 38:9` 仍保留在历史完整向量中；当前首错模式的空警告向量作为独立处分记录。

40 份原稿包含多个原 ERROR。19 份只需精确投影到原注释首条，另 21 份同时属于下表历史主诊断/位置/警告处分或 Box 修复。22 份源文件的下表处分与 Box 的 1 份警告处分按源计数；这些维度与 40 份首错投影重叠，不能相加作为用例数。原完整错误/警告向量和最初仅按头部投影的清单均保留。

## 22 份既有诊断处分

下表期待由独立 Full103 原始 JSON 固定。新编译器必须匹配完整 accepted ERROR/WARNING 多重集，任何额外诊断、重复、其他类别、其他行列或警告差异均失败。

| 原文件 | 原注释首 ERROR | 已接受主诊断 | 原警告数 → 已接受警告数 |
| --- | --- | --- | ---: |
| `errors_catch_break_return.yv` | `E0013 30:1` | `E0013 28:4` | 0 → 0 |
| `errors_check.yv` | `E0001 10:14` | `E0001 10:16` | 1 → 0 |
| `errors_clone_interface_resources.yv` | `E0001 14:17` | `E0001 14:24` | 0 → 0 |
| `errors_clone_resources.yv` | `E0001 22:17` | `E0001 22:24` | 0 → 0 |
| `errors_closures.yv` | `U0001 16:13` | `U0001 16:13` | 3 → 0 |
| `errors_deref.yv` | `E0101 18:5` | `U0001 110:16` | 0 → 0 |
| `errors_drop.yv` | `E0802 18:18` | `E0802 18:18` | 2 → 0 |
| `errors_enums.yv` | `E0301 35:11` | `E0301 35:5` | 1 → 0 |
| `errors_floats.yv` | `E0001 17:13` | `E0501 21:16` | 1 → 0 |
| `errors_interfaces.yv` | `E0011 14:8` | `E0011 14:8` | 1 → 0 |
| `errors_maps.yv` | `E0011 27:9` | `U0001 28:9` | 1 → 0 |
| `errors_methods.yv` | `E0401 26:16` | `E0302 28:22` | 0 → 0 |
| `errors_optionals.yv` | `E0401 29:17` | `E0401 29:17` | 1 → 0 |
| `errors_owned_view_args.yv` | `E0102 25:5` | `E0102 25:11` | 0 → 0 |
| `errors_protocols.yv` | `E0502 10:15` | `E0502 10:15` | 2 → 0 |
| `errors_refs.yv` | `E0102 21:9` | `E0102 21:11` | 0 → 0 |
| `errors_return.yv` | `E0013 6:1` | `E0013 2:4` | 0 → 0 |
| `errors_slices.yv` | `E0001 8:13` | `E0001 8:14` | 1 → 0 |
| `errors_stdlib.yv` | `E0302 20:27` | `E0302 20:27` | 1 → 0 |
| `errors_structs.yv` | `E0301 13:11` | `E0301 13:5` | 0 → 0 |
| `errors_sync_local.yv` | `E0101 16:5` | `E0101 16:9` | 0 → 0 |
| `errors_tuples.yv` | `E0401 15:16` | `E0401 15:5` | 0 → 0 |

## 回执与归档

`p0_native_receipt.py` 重新枚举 226 原始检查、130 C 导出、260 普通构建及原生执行、6 个分配能力控制，复验实际 argv、cwd、stdin、超时、进程树、临时目录清理、C/头文件、二进制与 Windows Debug PDB。归档必须保存全部输入、日志、见证与产物，并通过独立 package 读取。任何一次 source-free Full 资格缺失、输入 SHA 改变或前端身份不一致都会拒绝正式通过。

实现控制覆盖原多重集/顺序、警告、primary 行列、重复诊断、错误退出/超时、Box 特例边界、panic 分类/位置/101、首 panic 行、真实分配标志与编译产物。`113/113` 表示所有原稿符合明确逐源 accepted 诊断合同；原 Rust 完整多诊断与警告合同的差异仍由固定处分公开保留。
