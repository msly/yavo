# 第 29 批提案：自举编译器的 `verify`

第 28 批之后，bootstrap 由 C 种子构建 stage1，编译器源码可以使用已进种子的新能力；种子里已有 `process.runWith`（完整环境、文件流、期限、进程组清理）。第 29 批用它在自举驱动里实现 `verify`。

还缺的系统接口很小，随本批一起加：读取文件字节（给构建产物和输出算 SHA-256，SHA-256 本身用 Yavo 写，复用 digest.yv）、创建单层目录、原子重命名报告文件、当前可执行文件路径（可复现性检查要再起一个前端进程）。

验收沿用冻结参考的语义：front_end、toolchain（实际运行 `zig version` 比对锁定版本）、build、tests（stdin 文件、期望 stdout/stderr 逐字节比对、期限）、audit（照旧 not_run）、可选的 sanitizers（先证明 ASan/UBSan/TSan 能抓到故意注入的缺陷）与 reproducibility（两个独立前端进程、两个空 Zig 缓存，产物字节相同）。因为 audit 未实现，正常结果是 exit 5（not_verified），任何必需项失败或超时为 exit 1。报告是 `report.json`，`--json` 时同时输出到 stdout。三平台用实际 stage1、stage2 验收。[冻结参考](../compiler/src/verify.rs)
