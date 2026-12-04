# 第 26 批提案：run 的显式宿主目标（runtarget85）

第 25 批为 `build` 接入六个锁定目标。第 26 批拟接通 `yavo run main.yv --target NAME -- ARG...`。在安装了 Rust-free 种子和锁定 Zig 的机器上，调用者可以显式要求运行哪一种程序，同一条命令可直接用于平台限定的 CI 作业。

[冻结 stage0 的目标表](../compiler/src/toolchain.rs)按操作系统与 CPU 架构判断能否运行。[命令入口](../compiler/src/main.rs)在读源、构建和执行前拒绝不匹配的目标。`run` 现有的 `--` 分隔、原始参数和流、JSON 首行及清理行为已有独立合同。[原生进程合同](../selfhost/README.md#native-buildrun-json-and-process-streams)。

| 验收对象 | 拟冻结的可观察行为 |
| --- | --- |
| 匹配的目标 | 复用 build 的六项词表和后端传参。Linux x86-64、macOS arm64、Windows x86-64 的实际 stage1、stage2 各自构建和运行本平台程序，核验 stdout、stderr、退出状态和临时目录清理。 |
| 不匹配的目标 | 按 OS 和架构检查。已知异平台或异架构目标退出 2，提示用 build 交叉构建。在源文件缺失或工具链配置无效时也不启动后端、不输出前端成功 JSON。 |
| 参数分隔与诊断 | 目标可置于输入前后。未知、空、缺少或重复目标按用法错误处理。`--` 后的目标名、选项形参数和空字符串全部交给用户程序。保留 Debug、Release、两种 JSON 拼写及运行时非零退出的既有协议。 |
| 旧合同的迁移 | 先逐条审计第 25 批的 `run --target` 拒绝和参数透传，按宿主决定期望。保留原来源和 argv，将真正改变的断言登记晋升。六目标 build 仍独立执行。 |

本批的实际程序执行覆盖由三台原生 runner 决定。其余架构继续使用已交付的 build 产物检查。后续的 `fix`、`allocations`、`verify` 和编译器内 `toolchain` 分别需要自己的接口合同。
