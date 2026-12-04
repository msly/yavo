# 第 25 批提案：为 build 指定目标平台（buildtarget84）

第 24 批完成了 Rust-free 原生构建的双输出。下一步拟让同一台构建机用已安装的锁定 Zig 生成指定平台的程序，例如 `yavo build main.yv --target x86_64-windows-gnu --emit-c main.c`。目标程序在其对应平台执行。本提案只扩展 build，run 的宿主执行和参数透传继续按现有合同验收。

## 可复用的参考

[冻结 stage0 的目标表](../compiler/src/toolchain.rs)列出六个目标。Linux 支持 `x86_64-linux-musl` 和 `aarch64-linux-musl`，Windows 支持 `x86_64-windows-gnu` 和 `aarch64-windows-gnu`，macOS 支持 `x86_64-macos` 和 `aarch64-macos`。显式目标传给 Zig 的 `-target`。宿主选择已安装的 Zig，目标决定程序类型、默认名和后端可能写入的旁文件。

[已有 driver49 用例](../selfhost/tests/driver49/cases.json)的 `usage_target_boundary` 传入 `x86_64-linux`，它不在六项清单中，仍应作为拒绝用例保留。正式实现前分别清点其余 CLI 清单中的具体参数和诊断要求，再决定是否需要晋升。

## 要冻结的接口

| 问题 | 下一批的可观察结果 |
| --- | --- |
| 参数与状态 | 确定单个 `--target NAME` 与 `-o`、`--emit-c`、Release 和 JSON 的组合。未知、空、重复目标和缺操作数在读源前退出 2。 |
| 目标与宿主 | 在非 Windows 宿主上构建 Windows 目标时，默认输出仍带 `.exe`。在 Windows 宿主上构建其他目标时，默认名按目标确定。明确多点文件名的处理，保留过去无 `--target` 的默认名。 |
| 两个持久输出 | 前端只编译一次。显式目标不改变同一输入拼写的 C。驱动在创建 C 前后保护程序路径与目标相关旁文件，Windows Debug 的 PDB 冲突也要在 Linux 宿主交叉构建时覆盖。 |
| 后端与产物 | 受控后端核验实际 argv。锁定 Zig 真实输出按 ELF、PE、Mach-O 的机器字段确认架构。在对应 Native 作业运行可执行的产物，记录其 stdout 和退出码。 |
| 验收成本 | 六目标实际产物集中到一个受控工作项，三个原生 runner 各执行本平台程序。保留每批 Core 和五套 CLI，跨架构交付单列格式、架构及实际执行证据。 |

工具链安装仍可使用 Rust-free 种子工具。六目标的执行覆盖、耗时和产物大小需由下一批测量。
