# 下一批：check 同次编译导出 C（driveremit82）

第23批拟接通 `check INPUT [--emit-c OUTPUT] [--json | --json-diagnostics]`，让诊断与可检查的 C 产物来自同一次前端处理。当前 driverjson81 的原生 JSON 驱动已完成；[交付证据](../compiler/validation/driverjson81-delivery-2026-12-04.json)与 [Rust-free 命令表](../selfhost/seed/README.md#daily-use)记录当前边界。

## 已核实的机制

本计划基于源码检查，尚未执行下一批候选或冻结运行期望。

| 入口 | 现有行为及接点 |
|---|---|
| selfhost `main.yv` 的 `compile` | 已返回 `Compilation.generated`、源码路径及不可变身份；check 不需要额外一遍编译就能取得 C |
| selfhost 独立 `emit-c` | 输入与输出字符串相等时先退出2；其余路径在前端通过后以 `fs.writeNewText` 独占创建，既有文件、目录和文件链接不被覆盖，写失败退出3 |
| selfhost `check` | 支持文本与首错 JSON；原三参数调用保留字面输入路径，只有两个 JSON 拼写单独出现时视为缺输入 |
| 冻结 Rust `compiler/src/main.rs` 的 `check` | `compile_to_c` 返回后，若有 `emit_c` 路径则用 `fs::write` 写入；该写法可以覆盖既有文件，不能直接迁移为 selfhost 的输出策略 |

## 建议冻结的合同

1. 接受一个输入、至多一个 `--emit-c OUTPUT` 和一个 JSON 模式；标志可位于输入前后。输出路径完整消费，`--emit-c --json` 中的 `--json` 是路径。重复、混用、缺参数、额外输入保持明确的退出2。
2. 保留既有 `check INPUT` 的字面路径兼容，包括名为 `--emit-c` 的输入；新增扩展调用不能无记录地改写旧三参数行为。两个 JSON 标志的缺输入与重复规则保持原合同。
3. 只调用一次 `compile`。同输入拼写、同源字节下，生成 C 必须与独立 `emit-c` 逐字节一致；JSON 和 C 均使用该次加载的源快照，不重读模块图。
4. 复用 `emit-c` 的独占创建。check导出保持前端优先：前端失败不建输出、不改预置文件；即使输入与输出字符串相等，前端通过后也由独占写拒绝并退出3。根文件、模块及其 hardlink/symlink 别名均不覆盖；缺失父目录、目录输出和其他写失败也返回3。独立emit-c原有同字符串路径的提前退出2保持不变。部分写失败可能留下新建文件，沿既有合同记录，不增加原子替换承诺。
5. JSON 模式在前端成功后输出成功对象与 LF，再写 C；后续写失败保留前端成功 JSON、文本 stderr 和退出3。文本成功保持空流；前端错误、CLI错误和根文件读取错误沿当前1/2/3与流规则。
6. 不解析或启动后端，不创建 native 驱动临时目录，不依赖安装 Zig；非空或无效 `YAVO_CC/YAVO_HOME` 不应影响纯 check 导出。
7. 保留独立 `emit-c INPUT -o OUTPUT` 的位置语法、字面 JSON 输出名及附加 JSON 标志拒绝合同；本增量只扩展 check。

## 独立验收

| 合同组 | 必测边界 |
|---|---|
| 解析与历史兼容 | 两个 JSON 拼写、输入前后、`--emit-c` 的字面路径消费、重复/缺参/额外输入；原 check/emit-c 补充合同继续执行 |
| C 与诊断身份 | 单文件、多模块、Unicode/CRLF；与独立 emit-c 的 C 字节一致，JSON源哈希和已加载前缀不变；受控源修改后仍用快照 |
| 副作用与状态 | 前端拒绝不建文件；预置普通文件、源码别名、目录、缺父目录均按冻结写入策略；JSON成功后写失败的精确流与退出码 |
| 无后端依赖 | 受控坏后端环境和调用标记；成功导出、前端失败及写失败均不启动后端或创建驱动临时目录 |

先独立冻结源码、流、状态、C比较规则和旧边界晋升清单，再实现。以实际 stage1/stage2 执行完整 CLI 合同，保留文本与结构化诊断兼容；按现行 Core/Full 策略完成固定点、622原稿差分、校准、种子 current 和三平台 Seed/Native。Rust stage0 与 runtime 不承担本增量实现。

## 后续边界

`build --emit-c` 同时持有 C 与 native 两个持久输出，另需冻结两者同路径或链接别名、覆盖策略、输出保护先后、后端失败后是否保留 C，以及 C 写失败是否阻止后端调用。本批先完成 check 的单输出合同，随后再按该双输出需求接入 build。`--target`、`fix/verify/allocations`、编译器内 toolchain 命令、缓存及多错误恢复继续分别排程。

本计划提供 CLI 可验收范围，不新增代理实验结论；历史首编率、评分和修复轮数仍保持原冻结测量。
