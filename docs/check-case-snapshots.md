# 基础模型检算工况快照

`manage_check_case_definition` 通过 `cdb.set_check_case` 或
`cdb.remove_check_case_snapshot` 写入基础模型。需要 SDK 完整快照接口及桌面
`check_case_snapshot=1`；旧桌面仍拒绝，不通过当前 CSAN 窗口模拟。

`action=set` 接收完整 `definition`，以 `(family, index)` 新增或替换；
`action=remove` 必须明确提供 `family` 和正整数 `index`。三类分别为
`concrete`、`seismic`、`strengthening`，编号互不占用，不自动连续重编号。

全部 11 个字段均须提供：`family/index/name/standard/structure_type/group_names/`
`component_force_type/force_components/calculation_setting/seismic_import_type/strengthening_method`。
枚举使用原生模型值；结构组名称必须已存在、有序且不重复。
混凝土保存受力类别、六个受力布尔开关及组合设置；抗震保存导入方式；加固保存方法。
原生对象不存储其他类别的参数，对应兼容字段只能为 `0` 或六个 `true`，非默认输入明确拒绝。
当前桌面不开放混凝土规范枚举 `4`、加固方法枚举 `3`；数据库能存储某值不代表求解支持。

工具要求基础模型写权限。桌面在执行时检查模型实例、修订、前处理基本阶段及无结果状态。
更新/删除会失效相应 `.csa`，改名同时处理原名和新名；原生命令支持撤销。
同类重名和跨类别原生文件路径冲突均拒绝。撤销遇到后来新建的同名文件时拒绝覆盖。

MCP 一次写入只提交一次，随后用 `cdb.get_check_case_snapshots` 比较完整定义；
删除按类别和编号检查缺失，不要求其他类别的相同编号消失。返回 `committed=true`
和经核对的 `data={family,index,exists,definition}`。
读回失败会明确提示写入已经提交，禁止自动重放。此时通过 `call_qtmodel_api`
调用专用 getter 检查当前状态；独立 getter 只要求模型读取权限。

快照接口不执行检算导入或求解。混凝土求解仍使用命名导入工作流；不能用它宣称
抗震或加固已完成求解。保存重开和原生字段一致属于输入与持久化验收。
