# CSV 双列分组计数

使用现行 Yavo 编译器，从仓库根目录运行：

```sh
yavo build examples/csv-group-count/main.yv --release -o ./csv-group-count
printf 'area,kind,detail\n华东,"a,b",x\n北方,c,y\n华东,"a,b",z\n' |
  ./csv-group-count area kind -
(cd examples/csv-group-count && yavo test --json)
```

输出：

```csv
area,kind,count
华东,"a,b",2
北方,c,1
```

- `csv-group-count [--] LEFT RIGHT FILE` 按表头名称任选两列，名称必须非空且不同。普通 `-` 借用 stdin；用显式路径 `./-` 或在参数前置 `--` 可读同名文件。输出的头两列沿用所选名称，第三列为 `count`；按位置解释结果。因此输入名恰好为 `count` 时不应按输出的列名消歧。
- 每条记录必须与表头等宽。表头在首行解析后显式调用 `csv.validateHeader`，不接受空名称或重复；普通数据单元允许空字符串。采用 `std/csv` 的严格 UTF-8 合同，不剥 BOM；保留引号内的换行、Unicode 原始字节和首见顺序。键按两列分别查表，不拼接、不做 Unicode 归一化。
- 单条 CSV 记录上限 1,048,576 字节（不含外围换行）；最多 65,536 个不同键、2,147,483,647 条数据记录。不同键的两列解码字节数累计最多 16,777,216；重复不额外计入。保留聚合索引和首见列表（各持有一份键，另有集合开销），并流式读取，既非整文件驻留，也不是无界分组。
- 成功退出 0；读写失败 1；参数错误 2；坏记录、缺列或超限 3。数据错误带输入字节偏移；输入未完整验证前不写结果。输出 I/O 失败可能留下已写前缀，不会被报告为成功。
- 输出遵从 CSV 转义，不改内容、不防电子表格公式解释；处理不可信值时请以纯文本导入。
