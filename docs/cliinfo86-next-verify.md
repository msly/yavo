# 第 28 批提案：自举编译器的 `verify`

第 27 批之后，自举编译器能自报命令、版本和工具链位置。仍只在冻结 Rust 里的命令是 `fix`、`verify`、`allocations` 和 `toolchain install`。只有把它们接进来，stage0 才能退出对照裁判，这是“摆脱 Rust”的终点。

建议顺序是 `verify` → `fix` → `allocations`：

| 命令 | 理由 |
| --- | --- |
| `verify` | 它编排的是自举驱动已有的部分：构建、运行、标准输入和期望输出、超时、`--target`、`--reproducible`（两次构建比字节）、`--sanitize`（锁定 Zig 的 ASan/UBSan）以及 JSON 报告。新增的主要是进程超时和报告格式，不需要新的分析遍。 |
| `fix` | 需要诊断带上可机器应用的修复和候选补丁，并原地改写源文件。要先给自举诊断补上修复数据。多文件 `fix` 沿用 U0001、不写入。 |
| `allocations` | 需要在已检查的程序上做保守的分配效应分析，直接调用求不动点。自举编译器是检查和发射融合的单遍实现，没有独立的类型化 IR，所以这项和 codegen.yv 拆分（独立检查遍）放在一起评估。 |

`verify` 的验收沿用冻结参考的 JSON 字段和退出码 5（验证未完成），审计项照旧记为 not_run。三平台用实际 stage1、stage2 运行，覆盖成功、构建失败、输出不符、超时和可复现性。`toolchain install` 继续由 `python3 tools/seed/seed.py install-zig` 提供，因为它需要下载和解压，不打算搬进编译器。[冻结参考](../compiler/src/verify.rs)
