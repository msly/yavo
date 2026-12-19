# 组合能力第一批：统一名称调用的目标选择

日期：2026-12-19。开发基线：`5f7ffca022b9b18bf6c044700c55468e3205d631`。
本批落实[设计目标](design-goals.md)中的“普通模块组合一致性”，从
[D31 已记录的反例](../experiments/yv-d31-inference/counterexamples/README.md)出发。

## 修复的问题

导入的模块与类型同名时，实际调用优先选择类型的匹配静态方法，接收者类型查询却先查模块函数。
同一调用先绑定结果可以通过，直接接续方法调用却可能对未选中的模块泛型函数报错：

```yavo
let view = maker.borrow(seq)
println(view.len())                 // 基线通过
println(maker.borrow(seq).len())     // 基线错误地要求模块函数的类型参数
```

现在 `methodValue` 和 `methodResultType` 共用 `namedCallTarget`，选择同一个声明。
类型没有匹配成员时仍可回落模块；局部值继续遮蔽同名导入；带 `self` 的成员及枚举变体错误不会改选模块。
实际参数求值、泛型实例化、借用检查和调用仍在原有检查位置完成。

共享选择不生成 C、不求值实参、不注册泛型实例。类型名称查询仍可能诊断错误，
所以它还不是 D31 规划的完整无副作用、可延后诊断的类型查询。
原先不能确定的内建入口和限定枚举结果仍保持 `Unknown`，不会因为结果未知而重新选择模块。

## 回归范围

17 个用例已登记在[语义用例清单](../selfhost/tests/cases.json)，源码位于
[composition01](../selfhost/tests/modules/composition01)。它们随现有 Native Core 的新增用例选择运行。

| 范围 | 固定预期 |
| --- | --- |
| 借用整数切片 | 先绑定与链式调用均选择静态方法；每次只执行一次 |
| 借用拥有字符串的切片 | 链式调用不消费元素；原所有者和返回视图仍可按借用规则使用 |
| 返回带 Drop 的对象 | 临时对象、提前返回和 Result 错误退出分别正确清理资源 |
| 名称选择 | 无匹配静态成员时回落模块；局部值遮蔽；限定类型调用；枚举及整数 wrap |
| 安全拒绝 | 整数和 String 切片的活跃视图均阻止源容器修改；错误 `of` 来源拒绝 |
| 诊断 | 带 self 的成员、私有/缺失导出、未知枚举变体保持原诊断与位置；实际参数中的 `missing()` 恢复 E0010 |

修复前，同一批源码中的 3 个合法链式用例失败，参数错误被无关泛型推断错误掩盖。
其余 6 个合法控制与 7 个拒绝控制已在基线验证。修复后 9 个合法、8 个拒绝用例全部符合预期。

## 验证方式

```sh
python3 -B tools/seed/seed.py check
python3 -B tools/seed/embed_std.py --check
python3 -B tools/seed/seed.py build --require-current --with-apps --output build/seed
python3 -B selfhost/bootstrap.py --tier core --baseline 5f7ffca022b9b18bf6c044700c55468e3205d631
```

Linux 本地 Core **105/105** 通过，自举固定点、二进制复现与三个独立应用冒烟通过。9 个新运行用例逐个执行 GCC Debug、Release 和
ASan/UBSan，并启用 `YAVO_ALLOC_CHECK`；8 个拒绝用例同时核对普通输出和 JSON 诊断。
7 个原有拒绝的完整输出保持一致，新增参数诊断按真实调用目标核对。
本地 LeakSanitizer 因 ptrace 环境无法工作，ASan/UBSan 使用 `detect_leaks=0`，不把它记为 LSan 通过。

对基线原有 2,241 项语义源码另做双编译器普通 `check`：退出码、stdout、stderr 逐字节相同，
均符合原固定预期。此项是前端差分，不是全部程序的运行验收。R6 原 94 项输入哈希保持不变，
准备回放仍不启动真实参与者。平台原生验收以本批提交对应的 CI 为准。

## 下一步边界

本批不迁移 `std/iter.nextAdjacent` 的 `[]int` 签名，不增加 Optional、元组或泛型拥有者的推断特判。
下一步沿 D31 的共享解析设计补充带局部替换的结果描述、上下文未决状态及延后错误，保持原求值与诊断顺序。
泛型标准库迁移仍须通过旧调用兼容、借用拥有元素和错误优先级的独立门。
