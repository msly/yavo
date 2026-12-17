# 元组逐项比较

从仓库根目录运行：

```sh
yavo run examples/tuple-compare/main.yv
```

输出：

```text
left
right
true
```

先计算并保存左、右操作数，再比较支持 `==` 的成员。两个调用各执行
一次，顺序不变；`&&` 在第一项不等时不再比较第二项。
这不是元组自身的 `==` 实现，也不会令该元组成为 `Map` 键。
