# D42 比较指南验收

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

D42 本地集成从 D40 `e37d405` 开始。D41 `2899147` 只提供独立回归输入，
没有被纳入祖先。没有更改编译器、运行时、种子、库或历史预期。

现行指南把泛型约束、二元运算符、Map 键分开说明。元组 E0501 的正文保持
`this aggregate does not implement the required comparison`。D29
`experiments/yv-d29-iter/risk/witness.py` 将泛型元组的 code/message
作为精确断言；D41 对直接、显式、推断路径都有冻结回执。第 58 批
integration manifest 冻结 E0501，而不是通用错误全文 ABI。
没有为修订提示而修改任何历史输入或真值。

`examples/tuple-compare/main.yv` 和随包指南里的完整代码逐字节一致。
新代码块不带 `example=` 标记：生产打包验收仍按原有五个标记块和十二个用例执行。
另从真实 Linux 本地 trial 包提取该块，复制到指定路径，运行并检查输出与调用顺序。
不联网安装、不发布 trial，编译器直接使用 D40 字节。

从仓库根目录，在容量充分的私有目录下用既有 D40 编译器、锁定 Zig 及 GCC 复现：

```sh
"$D40_YAVO" run examples/tuple-compare/main.yv
python3 -B experiments/yv-d42-compare/batch58.py "$D40_YAVO" --work "$WORK/batch58"
python3 -B experiments/yv-d22-compare/verify/check.py "$D21_YAVO" "$D40_YAVO" --scratch "$WORK"
python3 -B "$D41_REPO/experiments/yv-d41-eq/gate.py" "$D40_YAVO" "$PWD" --work "$WORK/d41" > "$WORK/d41.jsonl"
cmp "$D41_REPO/experiments/yv-d41-eq/baseline.jsonl" "$WORK/d41.jsonl"
python3 -B tools/seed/agent_api_index.py --check
python3 -B tools/release/package.py --trial "$D40_SEED_DIR" --output "$WORK/trial"
python3 -B experiments/yv-d42-compare/packaged.py "$WORK"/trial/*.tar.gz --work "$WORK/proof"
```

`D40_SEED_DIR` 需要已有的二进制及固定点回执。使用已本地安装的配套 Zig；
试包验收不构建新编译器。详细原始回执见交付证据。
