# D49：可恢复的拥有 UTF-8 转换（独立候选）

基线 D46 f0a3e68。D48 是设计与成本证据，不是本分支的父提交。D47 不包含在本候选。此批不迁移 std/input，不合入本地集成线。

    String.tryTakeUtf8(bytes: inout Vec[byte]) -> String ! Utf8Error

- 成功：已有分配及其容量归 String 所有，源向量变成空描述符，仍可重用。空向量也成功；预留容量的空向量同样转移该分配。
- 失败：返回现有校验器的首错字节（含截断序列起始字节），源指针、容量、长度和所有字节不写入、不释放。成功和失败都不分配、不复制字节，只校验一次。
- 调用写成 String.tryTakeUtf8(&place)，复用编译器现有的显式可变借用及投影规则，拒绝共享借用、冲突别名和求下标时改动被借集合。原语的结果是拥有值，不保留对输入的借用。
- 旧 String.fromUtf8 继续消费输入，失败释放源缓冲区。没有新增条件移动规则、可绕开 UTF-8 验证的入口或第二份验证器。

从这份仓库根目录，用候选编译器：

    yavo run experiments/yv-d49-utf8-owned/positive.yv --release
    yavo run experiments/yv-d49-utf8-owned/differential.yv --release
    yavo allocations convert --file experiments/yv-d49-utf8-owned/allocations.yv --json
    for f in experiments/yv-d49-utf8-owned/reject_*.yv; do yavo check --json "$f"; done
    python3 -B selfhost/embed_runtime.py --check
    python3 -B tools/seed/embed_std.py --check
    python3 -B tools/seed/agent_api_index.py --check
    python3 -B tools/seed/seed.py check

验证在独立附件的 identity 夹具通过两条观察路径核对：直接调用 C 运行时，以及由候选 Yavo 编译出的调用。插桩仅用于测试，不在 Yavo 公开地址或分配身份。Linux ASan/UBSan 测试关闭 LSan，另用分配包装及 YV_ALLOC_CHECK 检查所有权回收。

后续仍需单独验证 std/input 迁移及真实应用成本；本候选不对 yv-search / CSV 吞吐或内存承诺新收益。
