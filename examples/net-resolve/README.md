# 显式同步系统解析（候选）

```yavo
use std/{net, tcp}

fn endpoints(host: str) -> Vec[Endpoint] ! tcp.Error {
    return net.resolve(host, 443)
}
```

`resolve` 是独立的一步。它不拨号、不绑定端口，不自动重试；现有 `bind`、`connect`、UDP 及回环 HTTP 入口仍只接受原本支持的输入。需要连接时，由调用者选择返回的 `Endpoint` 并显式连接。例：`yavo run examples/net-resolve/main.yv -- 127.0.0.1 443` 输出 `127.0.0.1 443`。这个示例仅解析并打印。

* **输入**：端口 0–65535（0 可用于后续绑定，不改变连接对端口的要求）。接受无括号、无 zone ID 的严格 IPv4/IPv6 数字地址；或者 ASCII 主机名：1–63 字节的字母/数字/连字符标签，两端不能是连字符，最多 253 字节，可再加一个根点。拒绝空名、内嵌 NUL、路径、带空格的名字、原始 Unicode 以及只包含十进制/`0x` 数字标签的非标准数字写法。不做 IDNA 转换、服务名或 SRV 查询。数字地址以 `AI_NUMERICHOST` 查询，不需要 DNS。
* **结果**：`Vec[Endpoint] ! tcp.Error`。每个 `ip` 是独立拥有的数字字符串，端口原样带回。系统返回的 IPv4/v6 按首次出现顺序去重；不排序，也不保证不同调用或机器上顺序相同。非 IPv4/v6 和含作用域 ID 的地址跳过，不抹掉 zone 后误路由。名字不存在、无地址、或没有可表示的结果均返回空向量。这不是临时系统失败。无地址时示例退出 3。
* **错误**：非法名字或端口为 `InvalidArgument`。临时解析失败等系统错误为 `Io(code)`，保留平台的 `getaddrinfo` 返回码（包括 `EAI_AGAIN` 和平台提供的 `EAI_SYSTEM`，后者不是嵌套的 errno）；初始化或地址格式化失败为本机错误码。不能跨系统硬编码数字。最多返回 64 个不同地址，最多检查 4096 个原生节点；超出就返回 `Io(EAI_OVERFLOW)`（Windows：`WSAENOBUFS`），不返回前缀。只有 API 的临时存储和输出受此限制；OS 为查询分配的列表不在此上限内。每次成功查询取得的列表在生成 Yavo 结果前即归还系统。
* **阻塞**：名称按机器自己的 hosts/NSS/DNS 与搜索域规则解析，可能访问网络；不提供该操作自身的硬超时或取消，也不提供缓存。连接的 deadline 不包含之前做的解析。一次慢查询会占住调用线程；没有在后台遗留一个“已超时”的线程。系统返回的地址不是持续有效性承诺。

## 离线验证

在 Linux x86-64 用本地已安装的锁定工具链、候选编译器和全新输出目录运行：

```sh
YAVO=/absolute/path/to/yavo OUT=/absolute/new/net-resolve-check sh examples/net-resolve/check.sh
```

脚本的真实系统组仅测数字地址以及本机 hosts 中的 `localhost`，并对子进程禁止新建 socket 和对外发送。若 hosts 或测试所需的独立保护不可用则明确失败，不运行无保护的名称查询。另一个单独链接的可控解析器刻意注入不存在、暂时失败、重复、不同地址族、超限、畸形结果；不把这种证据算作真实 DNS 或其他操作系统原生测试。没有外站互通测试或吞吐结论。
