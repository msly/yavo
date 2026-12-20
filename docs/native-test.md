# 原生项目测试
在你信任的项目目录里运行：

```sh
yavo test
yavo test --json
yavo test --timeout-ms 2000 -- "json smoke_test.yv"
```

默认只发现当前目录的 `*_test.yv`，不递归。可列出同层的普通 `.yv` 文件，按文件名字节顺序执行，不按命令行顺序。来自子目录、软链、特殊文件或重复选择的输入会报错。测试入口与普通 `check`、`build` 一样，以入口文件所在目录为项目根：例如 `use lib/mathops` 加载 `lib/mathops.yv`；它的传递导入也从根目录解析，而不是从 `lib/` 解析。测试加载器拒绝导入路径中任何一段软链或 Windows 重解析点，只读取普通文件；此限制不改变其他命令原有的读文件规则。嵌入的 `std/...` 模块仍照常使用。没有匹配项是错误，不算通过。不自动尝试 PATH 中的测试程序，不需要测试专用语法。

```yavo
use std/convert

fn main() {
    assert((convert.parseHex("ff") ?? -1) == 255, "expected hexadecimal ff")
    assert((convert.parseHex("0x") ?? -1) == -1, "reject the prefix without digits")
}
```

每个文件都是普通的独立程序；失败用 `assert` 或非零退出表达。需要验证“输入应当报错”时，在程序里匹配并断言返回的错误。运行器不会把编译失败或 panic 当作成功。它用固定的 120 秒编译期限，并给每个测试独立的运行期限，默认 5 秒、可用 `--timeout-ms` 修改。标准输入不继承；编译使用配套 Zig。每条流最多保留 64 KiB；截断会被明确标记，不能误判为通过。

退出码：0 全部通过，1 一项或以上失败（包括编译、运行、超时和输出错误），2 选项或文件选择错误。`--json` 的标准输出为逐行 JSON，`schema` 是 `yavo-test/v1`；测试结果按同一顺序输出后再给汇总。非 UTF-8 的捕获字节用带编码标记的十六进制保存。

不经 shell 启动；这是测试运行器，**不是沙箱**。它限制自身的发现和加载路径，但被你选中运行的程序具备当前用户可用的权限。不要用它运行不信任的项目。

标准库的长驻用例见 [stdlib-native-tests](../examples/stdlib-native-tests/README.md)。
在该目录显式运行原生成功用例，再用诊断脚本检查预期的编译失败。现有 Full
不自动发现这两类用例。

可用 `python3 tools/ci/project_test_imports.py /path/to/yavo` 验证多模块、诊断和路径拒绝。一个共享普通用户库的完整例子见 [project-data](../examples/project-data/README.md)。

在 POSIX 上，显式选择已知文件只需要目录的搜索权限，不要求可列举目录；默认发现仍需列举。Windows 按目录句柄逐段解析，拒绝中间 junction 等重解析点。
