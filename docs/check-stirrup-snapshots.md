# 箍筋完整写入与读回

`set_check_stirrup_snapshot` 使用 `cdb.get_model_stirrups` 读取基础模型全部定义与
抗剪/抗扭引用；一次提交后，再核对全部九字段、重编号迁移和无关定义/引用保持。
桌面必须声明 `check_stirrup_snapshot=1`；执行时实例守卫仍由 SDK 传输并在桌面原子检查。
前置查询不能替代这个守卫。

`original_id` 是明确已有来源编号；省略时按目标编号新增或替换。类型采用原生
0 普通/1 螺旋，直径 mm、间距/核心直径 m。未启用字段也必须完整提供。
结果 `data` 返回 `definitions`、`shear`、`torsion`。完整 getter 在 API 入口按模型读取
权限处理，不需要当前检算窗口或检算写权限。

缺失 getter 或无法读取完整前态时不会写入；提交后的数据差异或断线会明确报告
“已提交，回读失败，勿重复写入”，可通过 `call_qtmodel_api(cdb, get_model_stirrups)` 查询。
不能把重复编号、布尔伪数、缺字段或部分 CSAN 数据当作完整快照。

2026-11-08，本地 editable SDK2.9.5 联调：2330 passed / 1 skipped，Ruff、Mypy 通过；
发布锁文件仍用2.9.3，以上数字不作为发布依赖基线。新增用例逐方向破坏引用、保留零值、
改动无关定义和提交后断线，确认单次提交且不重放。

桌面 PID21608/55145 实验中，三次 MCP 写入分别完成重编号33→133、同ID替换、新增233；
三次 UPDATE、九次独立基础模型查询。完整输出、原生 BFMD 表、保存重开、导出重放和
撤销重做证据位于 `../artifacts/windows-integration-20261108/stirrup-snapshot-desktop/`。
此结果证明文件和接口契约，不是工程配筋或规范检算算法验收。

## 完整替换单元配箍

`set_element_stirrups` 使用桌面 `element_stirrups_snapshot=1` 和同一基础模型getter。
`shear`/`torsion` 为两类完整集合，省略或null保持该类，空数组清空；0表示某方向未分配。
专用工具先读取完整前态，再单次写入和提交，核对两类最终集合以及未改变的全部箍筋定义。
提交后回读失败时明确提示勿重放。

PID24048/55146真实桌面实验覆盖双null、清空一类保持另一类、两类替换、
第二类输入非法时无部分修改、UNDO/REDO、原生BFMD保存重开和空/非空导出重放。
4次MCP写对应4次UPDATE、12次基础查询；证据在
`../artifacts/windows-integration-20261108/element-stirrups-desktop/`。
新增相关离线181项通过，包含全部None/空/非空组合和提交后读回差异/断线；
最终本地SDK全回归 **2347 passed / 1 skipped**，Ruff/Mypy通过。
首轮5个旧测试未模拟新增读回而失败，补齐完整前后态后通过；未放宽生产校验。
