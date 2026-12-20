# 原生项目测试

## 当前目录模式

在你信任的项目目录里运行：

```sh
yavo test
yavo test --json
yavo test --timeout-ms 2000 -- "json smoke_test.yv"
```

默认只发现当前目录的 `*_test.yv`，不递归，也不查找清单。显式列出同层的普通 `.yv` 文件会替代发现；子目录入口、软链、特殊文件和重复选择会报错。POSIX 上显式选择只需目录的搜索权限，默认发现还需要列举权限。

与普通 `check`、`build` 一样，`use lib/mathops` 加载入口目录下的 `lib/mathops.yv`，传递导入仍从入口目录解析。测试加载器只读普通文件，拒绝路径中任何一段软链或 Windows 重解析点（包括 junction）；此限制不改变其他文件模式命令的读文件规则。

## 清单模式（仅 Linux，实验性）

显式指定相对调用目录的清单路径，例如 `yavo test --project project.json --json --timeout-ms 2000`。只运行 `tests` 列出的程序，不要求 `_test.yv` 后缀，不做目录发现，也不接受 `--entry`、文件名或 `--`。空 `tests` 是选择错误。

```json
{
  "version": 1,
  "appRoot": "app",
  "entries": [{"name": "report", "path": "cmd/count.yv"}],
  "tests": [{"path": "tests/pass.yv"}],
  "deps": [{"alias": "shared", "root": "vendor/shared"}]
}
```

- [v1 清单](../selfhost/project_manifest.yv)最多 64 KiB，字段必填，拒绝未知键和重复键，`appRoot` 固定为 `app`。三个数组各最多 64 项；供 [`check`、`run`、`build`](daily-development-roadmap.md) 选择的 `entries` 至少一项。入口和测试路径不可重复。
- 应用根和各依赖根相对清单目录，不能重叠。入口和测试相对应用根：上例运行 `app/tests/pass.yv`，结果路径为 `app:tests/pass.yv`。应用可用 `use deps/shared/mathops` 加载 `vendor/shared/mathops.yv`（诊断中为 `shared:mathops.yv`）。普通导入从各自所属根解析，依赖不能用 `deps/...`；`std/...` 仍为内嵌模块。
- 需要 Linux `openat2`，不跟随软链、不跨挂载点。清单和源码必须是链接数为 1 的 UTF-8 普通文件，每份源码最多 2 MiB。父进程一次读取清单并固定所有根目录句柄，**不冻结源码内容**。Windows、macOS 暂不支持，不回退到当前目录发现。
- 每项独立启动前端，通过 Unix 套接字传递清单和目录句柄；需要 `/proc/self/exe`、足够的套接字队列与文件描述符。生成的 C 最多 8 MiB，不计入测试输出；前端失败或输出截断时不启动 Zig。

## 两种模式的执行与报告

测试是带 `fn main()` 的普通程序，不需要专用语法：

```yavo
use std/convert

fn main() {
    assert((convert.parseHex("ff") ?? -1) == 255, "expected hexadecimal ff")
    assert((convert.parseHex("0x") ?? -1) == -1, "reject the prefix without digits")
}
```

按 UTF-8 路径字节顺序串行执行，不按命令行或清单顺序。每项独立编译、运行，单项失败后继续。失败用 `assert` 或非零退出表达；预期错误应在程序中匹配并断言，编译失败或 panic 不算成功。

每项编译固定限时 120 秒（清单模式下前端与配套 Zig 共用），运行默认限时 5 秒，`--timeout-ms` 只调整运行期限（1–3600000 毫秒）。测试程序不继承标准输入。每项的标准输出和标准错误各最多保留 64 KiB，含编译输出；截断会标记且不能算通过。

退出码：0 全部通过，1 编译、运行、超时或输出等失败，2 选项或选择错误（含无匹配项、无效清单）。`--json` 输出逐行 JSON，`schema` 为 `yavo-test/v1`；按顺序报告 `case` 后给出 `summary`，选择错误只报 `error`。非 UTF-8 的捕获字节用带编码标记的十六进制保存。

运行器按路径直接启动测试程序，不经 shell 或 PATH 查找。它**不是沙箱**：被选中的程序具有当前用户权限，只运行可信项目。

标准库的长驻用例见 [stdlib-native-tests](../examples/stdlib-native-tests/README.md)。
在该目录显式运行原生成功用例，再用诊断脚本检查预期的编译失败。现有 Full
不自动发现这两类用例。

可用 `python3 tools/ci/project_test_imports.py /path/to/yavo` 验证多模块、诊断和路径拒绝；仅 Linux 分支检查清单命令及 `compile_fail`、`timeout`、`pass` 混合批次。普通目录模式的双入口示例见 [project-data](../examples/project-data/README.md)。
