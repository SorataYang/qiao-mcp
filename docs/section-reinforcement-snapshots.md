# 截面配筋完整写入与读回

`set_section_reinforcement` 和 `remove_section_reinforcement` 使用基础模型完整快照。
桌面必须声明 `section_reinforcement_snapshot=1`，SDK必须提供
`cdb.get_section_reinforcement_snapshots`。getter 可通过 `call_qtmodel_api` 按模型读取权限
独立调用，不依赖当前 CSAN 窗口，不能用 `get_check_data` 替代完整定义。

两工具先读全部定义，进行一次命令和一次 `update_model`，再读全部定义，
核对目标完整值及无关截面保持。返回 `data.section_id_name`、`exists`、`definitions`。
前态缺失/不完整时不写入；提交后回读失败明确说明已提交，禁止自动重放。
这些读回检查不能替代 SDK传输和桌面执行时的原子实例/修订守卫。

定义13字段全部必填，普通 `1`、变截面端 `8-I` / `8-J`、插值 `G1-2` 保留完整标识。
reference 是父截面/组编号；type 是同一模型中的具体原生类型，例如 `RectSection`。
纵筋长度均为m，生成方式0/1/2，分布和方向0/1。
outer/inner为六字段、parts为十一字段、points为四字段，具体布局见工具schema。
四类数组完整替换，[]清空；实际点原样存储，不根据参数重算。
`has_parameters=false` 要求整体参数字段为空，parts/points独立保留；true保留未启用行。
删除明确的已有配筋，不删除截面或其他端部。

2026-11-08，PID4084/55147实机验证五类标识、三种生成方式、参数对象有/无、完整替换、
空对象和定点删除、UNDO/REDO、36非法请求、基础阶段与旧实例拒绝、原生BFMD保存重开。
4次MCP写入对应4次UPDATE、12次独立getter。完整与删除后的配筋声明在独立匹配几何上
重放并核对原生表；未重放整份模型脚本，未进行工程配筋或规范算法验收。
源文件保持不变，证据位于 `../artifacts/windows-integration-20261108/section-reinforcement-desktop/`。

首轮全量回归发现Rust正则的终止锚点不能通过公开JSON Schema的regex校验。
已改用Python/ECMAScript共同支持的严格末尾断言，新增运行时及发布schema一致性用例，
保留对换行和空白后缀的拒绝。专项与目录校验63项通过，Ruff/Mypy通过。
最终全量回归 **2387 passed / 1 skipped**；先前schema失败的完整日志仍保留。
本地联调使用同级editable SDK2.9.5，发布锁文件仍用2.9.3，不能混用两类基线。
