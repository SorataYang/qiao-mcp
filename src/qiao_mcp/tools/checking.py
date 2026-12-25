"""
MCP Tools for structural concrete checking and reinforcement design.
结构混凝土检算与配筋设计工具
"""

import json
from typing import Any, Literal, get_args

from mcp.server.mcpserver import Context, MCPServer
from pydantic import StrictBool, TypeAdapter

from qiao_mcp.execution import wait_for_operation
from qiao_mcp.providers import BridgeProvider
from qiao_mcp.results import data_result
from qiao_mcp.tools.check_schemas import SectionReinforcementId, SnapshotId
from qiao_mcp.tools.envelope import ToolError, ToolInputError
from qiao_mcp.tools.schemas import (
    CheckDataKind,
    CheckSettingKind,
    DataResult,
    FiniteNumber,
    PageLimit,
    PageOffset,
    QueryName,
)

MAX_LIMIT = 500
CheckCombinationRows = list[tuple[QueryName, FiniteNumber, FiniteNumber]]
_COMBINATION_ADAPTER = TypeAdapter(CheckCombinationRows)


def _fmt(obj: Any) -> str:
    """把 qtmodel 返回值（含 CheckStressItem 等自定义对象）序列化为文本。"""
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    except Exception:
        return str(obj)


def _paginate(data: Any, limit: int, offset: int) -> str:
    """Slice list data and annotate with pagination info (分页并标注截断信息)."""
    if not isinstance(data, list):
        return _fmt(data)
    total = len(data)
    limit = max(1, min(limit, MAX_LIMIT))
    offset = max(0, offset)
    window = data[offset : offset + limit]
    header = f"[{offset + 1}–{offset + len(window)} of {total}]"
    if offset + len(window) < total:
        header += (
            f" TRUNCATED — use offset={offset + len(window)} for the next page "
            f"(结果已截断，用 offset 翻页)"
        )
    return f"{header}\n{_fmt(window)}"


def register_checking_tools(mcp: MCPServer, provider: BridgeProvider):
    """Register structural checking MCP tools."""

    @mcp.tool()
    def setup_concrete_check(
        name: str,
        standard: int = 1,
        structure_type: Literal[1, 2, 3, 4] = 3,
        group_name: str = "默认结构组",
        import_forces: StrictBool = True,
    ) -> str:
        """
        Create a concrete structural check case (创建混凝土检算工况).

        Use after defining the model's sections, materials and target structure
        group. The existing group selects the members to check; standard selects
        the design code and structure_type the concrete/prestress category.
        This is case setup, not load creation or the checking solve.

        Verify nonempty group membership. The default imports solved structural
        forces. Use get_check_data(kind="edit_readiness") on supporting desktops
        to check ready and can_import_forces separately. Set import_forces=False
        to create only the definition and import forces later.
        Some desktops require a solved construction stage even when operating
        results exist. A setup error can leave a project case definition behind;
        inspect it before retrying instead of assuming the write was rolled back.
        The SDK's default component_force_type is axial (1). For bending or
        automatic force selection, discover cdb.add_concrete_check_case through
        the gateway and explicitly choose its supported component_force_type.

        Add checking combinations with add_check_load_combination and prepare
        reinforcement/settings, then use run_concrete_check with the case name.
        manage_check_case_definition handles complete stored case snapshots;
        configure_check_analysis changes the current checking settings.

        Returns a summary of the chosen name, code, category and group; it does
        not certify compliance or return results. Duplicate names and missing
        references are validated by the bridge. (先有模型与结构组，再建检算工况；定义完成后另行检算。)

        Args:
            name: Check case name (检算工况名称)
            standard: Design code (检算规范):
                1=JTG 3362-2018 (公路规范), 2=TB 10092-2017 (铁路规范)
            structure_type: Structural category (结构类型):
                1=钢筋混凝土 (RC), 2=B类预应力构件, 3=A类预应力构件, 4=全预应力构件
            group_name: Structure group name to check (检算的结构组名)
            import_forces: Import existing forces by default. False requires desktop
                concrete_check_case_definition=1 (仅建定义时设为 false，稍后再导入内力).
        """
        try:
            provider.add_concrete_check_case(
                name=name,
                standard=standard,
                structure_type=structure_type,
                group_name=group_name,
                import_forces=import_forces,
            )
            std_names = {1: "JTG 3362-2018(公路)", 2: "TB 10092-2017(铁路)"}
            struct_names = {1: "钢筋混凝土", 2: "B类预应力", 3: "A类预应力", 4: "全预应力"}
            return (
                f"Concrete check case '{name}' created: "
                f"{std_names.get(standard, standard)}, "
                f"{struct_names.get(structure_type, structure_type)}, "
                f"group='{group_name}' "
                f"(混凝土检算工况 '{name}' 创建成功)"
                + ("" if import_forces else " Definition only (仅建定义，未导入内力).")
            )
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error setting up concrete check (创建混凝土检算工况失败): {e}") from e

    @mcp.tool()
    def add_check_load_combination(
        name: str,
        standard: int = 1,
        kind: int = 3,
        load_case_factors: CheckCombinationRows | None = None,
        combine_method: Literal[1, 2] = 1,
    ) -> str:
        """
        Add a load combination for structural checking (添加检算荷载组合).

        Use for code-based concrete checking. add_load_combine creates a general
        model/result combination instead; create_load_case defines a basic load
        case. Referenced case names must match the names available to checking,
        including any suffix displayed by the bridge.

        Each row contains [case_name, unfavorable_factor, favorable_factor]. Both
        factors are required; a two-value row is rejected. standard determines
        the meaning of kind, while combine_method independently chooses summation
        with selection or envelope. These selectors are not interchangeable.

        Writes a checking combination and returns its name and component count.
        None or [] sends an empty component list, not an automatically generated
        combination. No solve is run and repeated-name behavior is backend-owned;
        inspect the checking data before replacing or repeating a definition.
        (检算组合与普通模型组合分开；每行必须三列，规范组合类型与组合方式分别选择。)

        Checking labels are passed verbatim. The SDK's static-case format is
        "P1 (ST)", not the result-query form "ST:P1". Use verified native labels;
        an unrecognized label can leave a named combination without its factors.
        Inspect the saved definition and generated checking load table afterward.
        (检算静力工况示例为“P1 (ST)”；不是结果查询前缀“ST:P1”，不能混用。)

        Args:
            name: Combination name (组合名称)
            standard: Code standard (规范): 1=JTG D60-2015, 2=TB 2017
            kind: Combination type (组合类型):
                Highway JTG D60: 1=基本组合, 2=偶然组合, 3=标准值组合,
                                 4=频遇组合, 5=准永久组合, 6=疲劳组合, 7=临时组合
                Railway TB 2017: 1=主力组合, 2=主加附组合, 3=主加特殊组合, 4=临时组合
            load_case_factors: Load case factors list, format:
                               [[case_name, unfavorable_factor, favorable_factor], ...]
                               荷载工况系数 [[工况名, 不利系数, 有利系数], ...]
            combine_method: Combination method (组合方式): 1=相加并判别, 2=包络
        """
        try:
            try:
                factors = _COMBINATION_ADAPTER.validate_python(load_case_factors or [])
            except ValueError as exc:
                raise ToolInputError(
                    "load_case_factors requires [case_name, unfavorable_factor, favorable_factor] "
                    "(检算组合必须为三列，不接受缺项或多余项)"
                ) from exc
            provider.add_check_load_combine(
                name=name,
                standard=standard,
                combine_type=kind,
                combine_method=combine_method,
                combine_info=factors,
            )
            return (
                f"Load combination '{name}' added with {len(factors)} cases "
                f"(荷载组合 '{name}' 添加成功，包含 {len(factors)} 个工况)"
            )
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error adding load combination (添加荷载组合失败): {e}") from e

    @mcp.tool()
    async def run_concrete_check(
        ctx: Context,
        name: str,
        max_wait_seconds: float | None = 1800.0,
    ) -> str:
        """
        Execute concrete structural checking analysis (运行混凝土检算).

        Imports the named check case into the current check data, then runs the
        code-based verification and waits in a worker thread, with progress
        heartbeats, so other MCP requests remain responsive.
        A reported failed/canceled or other non-success state is an error, even
        when an older SDK returns it without raising an exception.
        先将指定检算工况同步为当前检算数据，再运行规范验算并等待后台任务完成。

        Use after preparing the named case, checking combinations/reinforcement
        and required structural results. setup_concrete_check creates the case;
        configure_check_analysis changes settings; run_analysis performs the
        structural solve. This tool runs concrete code checks, not a general
        finite-element analysis or seismic/strengthening solver.

        Import can reuse an existing check file rather than regenerate it from
        changed model checking definitions. Verify the imported snapshot first;
        when necessary, explicitly regenerate through a supported bridge workflow
        or create a new case. This tool does not delete/recreate cases or force
        regeneration, which could discard case-specific settings.

        name selects the case imported into the current checking context; it is
        not merely a label on whatever data is already open. max_wait_seconds
        limits waiting, not backend execution. A timeout does not cancel the
        background check; cancelling the MCP wait does not stop it either.
        Inspect its state before starting another run. None
        waits without a time limit; there is no start-only mode in this tool.

        Success returns a completion message, not a pass/fail design verdict.
        Retrieve the check results with get_check_data and review the relevant
        limits separately. Failure, cancellation or an unconfirmed terminal state
        uses the MCP error channel.
        (等待超时不自动终止后台；成功只表示计算完成，规范是否满足须另查检算结果。)

        Args:
            name: Check case name to run (要运行的检算工况名)
            max_wait_seconds: Max seconds to wait for completion; None = no limit
                              (最长等待秒数，None 表示不限时)
        """
        try:
            status = await wait_for_operation(
                lambda: provider.solve_concrete_check(name=name, wait=True, max_wait=max_wait_seconds),
                ctx, label="Concrete check / 混凝土检算", total=max_wait_seconds,
                provider=provider,
            )
            state = str(status.get("state", "")).lower() if isinstance(status, dict) else ""
            if (
                state not in {"succeeded", "success", "completed", "complete"}
                or status.get("ok") is False
                or str(status.get("is_running", "")).lower() == "true"
            ):
                message = (status.get("message") or "") if isinstance(status, dict) else ""
                raise ToolError(
                    f"Concrete check did not complete: state={state or 'unknown'}"
                    + (f", message={message}" if message else "")
                    + ". Inspect the check status before retrying "
                    "(混凝土检算未确认成功；请先检查状态，勿盲目重复检算)"
                )
            return (
                f"Concrete check '{name}' completed. "
                f"Use get_check_data to retrieve results. "
                f"(混凝土检算 '{name}' 完成，使用 get_check_data 获取结果)"
            )
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error running concrete check (运行混凝土检算失败): {e}") from e

    @mcp.tool()
    def add_parametric_reinforcement(
        section_id: SnapshotId | SectionReinforcementId,
        position: Literal[0, 1] = 0,
        has_outer: bool = True,
        has_inner: bool = True,
        outer_rebar_info: list[list] | None = None,
        inner_rebar_info: list[list] | None = None,
    ) -> str:
        """
        Add parametric reinforcement to a concrete section (添加参数化配筋).

        Use for spacing-based reinforcement layers of an existing model section.
        This writes model checking definitions, not a live edit of an imported
        CSAN snapshot. Material IDs must identify existing
        reinforcing steel. set_section_reinforcement instead writes a complete
        model reinforcement snapshot; add_check_stirrup defines shear/torsion
        stirrups rather than these longitudinal layers.

        Each row is [diameter, material_id, cover, spacing, bars_per_bundle].
        Diameter, cover and spacing are in meters: 0.016 means a 16 mm bar.
        The wrapper uses the SDK's spacing mode for both families; it does not
        expose the count-mode selector, so the fourth value is spacing here.
        position chooses I/J for tapered sections and normally 0 for a constant
        section. has_outer/has_inner apply independently to their row families.

        Existing reinforcement is overwritten. Both family flags are always
        sent; None/[] omits the rows from the wrapper call and the SDK sends an
        empty row list. Supply the complete desired definition, not a partial
        patch. Returns a confirmation without running a check.
        (既有配筋会覆盖；本工具使用间距模式，所有长度均用米，空行表不能当作保留原值。)

        Args:
            section_id: Integer section ID or exact section_id_name from
                get_check_data(kind="reinforceable_sections"), e.g. "8-J" or "G7-2".
                String targets are verified and committed once (完整截面号原样传入).
            position: With an integer ID, 0=I端 (start), 1=J端 (end).
                Omit this selector for a complete string ID (完整截面号不另选端部).
            has_outer: Has outer reinforcement (是否有外部钢筋)
            has_inner: Has inner reinforcement (是否有内部钢筋)
            outer_rebar_info: Outer rebar list (外部钢筋信息):
                              [[diameter_m, material_id, cover_m, spacing_m, bars_per_bundle], ...]
                              [[直径m, 材料号, 层边距m, 间距m, 每束根数], ...]
            inner_rebar_info: Inner rebar list (内部钢筋信息), same format as outer
        """
        try:
            kwargs: dict[str, Any] = {
                "sec_id": section_id,
                "position": position,
                "has_outer": has_outer,
                "has_inner": has_inner,
            }
            if outer_rebar_info:
                kwargs["outer_info"] = [tuple(r) for r in outer_rebar_info]
            if inner_rebar_info:
                kwargs["inner_info"] = [tuple(r) for r in inner_rebar_info]
            provider.add_parameter_reinforcement(**kwargs)
            end = "" if isinstance(section_id, str) else (" (I端)" if position == 0 else " (J端)")
            return f"Parametric reinforcement added to section {section_id}{end} (参数化配筋添加成功)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error adding reinforcement (添加配筋失败): {e}") from e

    @mcp.tool()
    def add_check_stirrup(
        stirrup_id: int,
        name: str,
        stirrup_type: Literal[1, 2] = 1,
        material_id: int = 1,
        limbs_number: int = 2,
        loops_number: int = 2,
        diameter: float = 0.020,
        spacing: float = 0.2,
        core_diameter: float = 0.0,
    ) -> str:
        """
        Add a stirrup definition for checking (添加检算箍筋定义).

        Define a reusable stirrup before assigning it to elements with
        assign_element_stirrup. Use manage_check_stirrup to update/remove an
        existing definition, or add_parametric_reinforcement for longitudinal
        section layers. set_check_stirrup_snapshot writes a complete model-side
        snapshot and uses a different, native-unit schema.

        This writes model checking definitions. Existing imported CSAN snapshots
        need not refresh; verify a newly generated case or native model export,
        not only get_check_data on an older case.

        stirrup_id is a definition ID, not an element ID; material_id refers to
        existing reinforcing steel. Normal stirrups use limbs_number; spiral
        stirrups use loops_number and core_diameter. This tool accepts all lengths
        in meters. The adapter converts diameter to mm for the SDK, while spacing
        and core_diameter stay in meters; diameter=0.020 means a 20 mm bar.

        Writes the definition and returns a confirmation with its name. It does
        not assign elements or run checks. Inspect existing definitions before
        reusing an ID because duplicate handling belongs to the bridge.
        (先定义再分配；编号不是单元号，全部长度输入米，仅直径在适配器中换算为毫米。)

        Args:
            stirrup_id: Stirrup definition ID (箍筋定义编号)
            name: Stirrup definition name (箍筋定义名称)
            stirrup_type: Stirrup type (箍筋类型): 1=普通箍筋 (normal), 2=螺旋式箍筋 (spiral)
            material_id: Rebar material ID (钢筋材料号)
            limbs_number: Number of limbs, for normal stirrups (普通箍筋肢数)
            loops_number: Number of loops, for spiral stirrups (螺旋式箍筋环数)
            diameter: Stirrup diameter in meters (箍筋直径, 单位 m, 如 0.020 = 20mm)
            spacing: Stirrup spacing in meters (箍筋间距, 单位 m)
            core_diameter: Core diameter for spiral stirrups in meters
                           (螺旋式箍筋核心直径, 单位 m, 仅螺旋箍筋使用)
        """
        try:
            provider.add_check_stirrup(
                stirrup_id=stirrup_id,
                name=name,
                stirrup_type=stirrup_type,
                rebar_material_id=material_id,
                limbs_number=limbs_number,
                loops_number=loops_number,
                diameter_m=diameter,
                spacing_m=spacing,
                core_diameter_m=core_diameter,
            )
            return f"Successfully added check stirrup '{name}' (成功添加检算箍筋)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error adding check stirrup (添加检算箍筋失败): {e}") from e

    @mcp.tool()
    def update_vertical_steel_tendon(
        limbs_number: int = 0,
        area: float = 0.000804,
        spacing: float = 0.2,
        effective_prestress: float = 800000000.0,
        fpd: float = 900000000.0,
    ) -> str:
        """
        Set the model's vertical prestress checking definition in SI units
        (用 SI 单位设置模型的竖向预应力检算定义).

        Use in the checking workflow established by setup_concrete_check.
        This sets checking parameters; create_tendon_property and create_tendon_2d
        define model tendons, while apply_prestress adds their structural load.

        Every call sends all five values. Omitted parameters use the listed
        defaults instead of preserving previous settings, so supply the complete
        desired configuration when changing an existing case. area is for ONE
        limb, not the total across limbs_number; spacing is along the bridge.
        The adapter converts m² to mm² and Pa to MPa for the backend, while
        spacing stays in meters. For example, area=0.000804 means 804 mm².

        Returns a confirmation after updating the checking settings. It does not
        solve the case; use run_concrete_check after all settings are prepared.
        This writes model checking definitions. Existing imported CSAN snapshots
        need not refresh. get_check_data(kind="vertical_prestress") reads that
        snapshot, so verify a newly generated case or native model export instead
        of treating an old snapshot as live readback. Account for backend units
        when preparing SI inputs here.
        (每次整体提交五项，省略项恢复所列默认值；单肢面积用 m²，应力用 Pa。
        完成配置后再运行检算，查询接口的原生单位与本工具的 SI 输入须区分。)

        Args:
            limbs_number: Number of vertical limbs/strands (竖向预应力肢数)
            area: Area of a single limb in m^2 (单肢面积, 单位 m², 如 0.000804 = 804mm²)
            spacing: Longitudinal spacing in meters (钢束间距, 单位 m)
            effective_prestress: Effective prestress in Pa (有效预应力, 单位 Pa, 8e8 = 800MPa)
            fpd: Design tensile strength in Pa (强度设计值 fpd, 单位 Pa, 9e8 = 900MPa)
        """
        try:
            provider.update_vertical_steel_tendon(
                limbs_number=limbs_number,
                area_m2=area,
                spacing_m=spacing,
                effective_prestress_pa=effective_prestress,
                fpd_pa=fpd,
            )
            return "Successfully updated vertical prestress tendon (成功修改竖向预应力钢束参数)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(
                f"Error updating vertical steel tendon (修改竖向预应力钢束参数失败): {e}"
            ) from e

    # ── qtmodel 2.5.0 新增检算能力 ─────────────────────────────────────

    @mcp.tool()
    def get_check_data(
        kind: CheckDataKind,
        element_id: int | None = None,
        stress_type: int = 1,
        combine_type: int = 1,
        name: str = "",
        limit: PageLimit = 100,
        offset: PageOffset = 0,
    ) -> DataResult:
        """
        Query concrete-check data by kind (按类型查询混凝土检算数据).

        Read-only. Model queries for edit readiness, combinations and available
        sections need the corresponding SDK and desktop routes. CSAN queries
        require an open/imported case. 列表结果分页返回，查询不会打开或导入工况。

        Case information identifies the model's check definition; reinforcement,
        stirrup, vertical-prestress and result queries read the imported CSAN
        snapshot. They do not regenerate it after model checking definitions
        change. An existing case file can remain stale even after import; inspect
        the generated snapshot before treating these values as current definitions.

        Args:
            kind: What to query (查询类型):
                ── 模型检算输入 Model check inputs ──
                "edit_readiness" (检算编辑条件，ready 和 can_import_forces 分开判断),
                "load_combinations" (检算荷载组合原生定义及系数),
                "reinforceable_sections" (可配筋截面，保留 8-J、G7-2 等完整 section_id_name)
                ── 结果 Results ──
                "stress" (应力信息, 可选 stress_type/name),
                "solve_status" (检算求解状态)
                ── 工况 Case ──
                "case" (检算工况, 可选 name), "basic_info" (检算基本信息),
                "materials" (材料信息), "load_table" (荷载表, 可选 combine_type/name),
                "section_property" (截面特性), "element_table" (单元表)
                ── 配筋 Reinforcement ──
                "reinforcement" (配筋数据), "stirrups" (箍筋定义),
                "shear_stirrup" (单元抗剪箍筋, 可选 element_id),
                "torsion_stirrup" (单元抗扭箍筋, 可选 element_id),
                "vertical_prestress" (竖向预应力), "tendon_section" (钢束截面)
                ── 分析设置 Analysis settings ──
                "normal_section_bearing_setting" (正截面承载力),
                "oblique_shear_bearing_setting" (斜截面抗剪承载力),
                "limit_state_setting" (极限状态法), "normal_stress_setting" (正应力),
                "crack_width_setting" (裂缝宽度), "moment_curvature_setting" (弯矩曲率),
                "bearing_curve_setting" (承载力曲线)
            element_id: Element ID for stirrup queries; omit for all. A positive
                ID is filtered locally before pagination, even if the desktop
                returns other elements (单元号；正编号在分页前精确筛选，省略查全部)
            stress_type: Stress combination type for kind="stress" (应力组合类型):
                非 AASHTO: 1=标准值组合, 2=频遇组合, 3=准永久值组合, 4=主力组合,
                          5=主加附组合, 6=施工组合, 7=主加特殊组合, 8=恒载作用,
                          9=预应力作用, 10~13=使用组合Ⅰ~Ⅳ, 14=永久作用组合
                AASHTO 2020: 1~4=使用组合Ⅰ~Ⅳ, 5=永久作用组合, 6=施工组合
            combine_type: Table selector for kind="load_table", not the kind used
                by add_check_load_combination. In the JTG checking context,
                standard-value loads use table 1 although their definition kind
                is 3; confirm selectors for other codes (荷载表序号与建组合类型不同)
            name: Explicit display name; overrides stress_type/combine_type when set
                  (指定组合显示名，非空时优先于类型序号)
            limit: Max items per page, default 100, max 500 (单页条数上限)
            offset: Pagination offset (分页偏移)
        """
        if kind not in get_args(CheckDataKind):
            raise ToolInputError(f"Unknown check data kind '{kind}' (未知查询类型，请查阅工具说明)")
        try:
            data = provider.get_check_data(
                kind,
                element_id=element_id,
                stress_type=stress_type,
                combine_type=combine_type,
                name=name,
            )
            if data is None or data == [] or data == {}:
                message = f"No data for kind='{kind}' (无数据)."
                if kind not in {"load_combinations", "reinforceable_sections"}:
                    message += " Check case may not be open or analysis not run."
            else:
                message = f"{kind}:\n{_paginate(data, limit, offset)}"
            return data_result(
                provider, "get_check_data", data, message, limit=limit, offset=offset,
                selectors={"kind": kind, "element_id": element_id, "stress_type": stress_type,
                           "combine_type": combine_type, "name": name},
            )
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error querying check data '{kind}' (查询检算数据失败): {e}") from e

    @mcp.tool()
    def configure_check_analysis(kind: CheckSettingKind, settings: dict[str, Any]) -> str:
        """
        Replace a concrete-check analysis setting group (完整配置混凝土检算分析设置).

        ⚠️ UNITS (单位): parameters in this tool use qtmodel's NATIVE units —
        no conversion is applied. SDK defaults such as protective_thickness=30.0
        and fatigue_limit_steel_bar=145.0 suggest mm/MPa, but their units are not
        explicitly documented; confirm them against the target QiaoTong UI/export.
        原生值直接透传、不换算；默认值提示 mm/MPa，但单位须由目标桥通界面或导出确认。

        The SDK sends every field and saves the current check file. Omitted keys
        use SDK defaults; {} resets this group to those defaults. To retain fields,
        read get_check_data("<kind>_setting") and supply all values to preserve.
        This tool does not merge the current settings or run the check.
        SDK 完整发送本组并保存检算文件；省略项使用默认值，空字典重置本组。
        保留已有值须先回读并完整传入；本工具不自动合并或检算。

        Args:
            kind: Setting group (设置类别):
                "normal_section_bearing" (正截面承载力):
                    normal_section_bearing_calculation_type: 1=同比例变化 2=轴力不变
                        3=My不变 4=Mz不变 5=轴力与My不变 6=轴力与Mz不变 7=My与Mz不变
                "oblique_shear_bearing" (斜截面抗剪承载力):
                    reinforcement_height_multiple, is_consider_as_simple_support,
                    shear_strength_material_factor,
                    oblique_section_shear_direction_type: 1=竖向(z) 2=横向(y) 3=双向
                "limit_state" (极限状态法):
                    cal_fatigue, fatigue_limit_steel_bar (MPa),
                    fatigue_limit_prestress (MPa), is_consider_as_simple_support,
                    is_consider_construction_load
                "normal_stress" (正应力):
                    aashto2020_normal_stress_rebar_type: 1=直钢筋/无交叉焊缝焊接钢丝网
                        2=高应力区带交叉焊缝的直焊接钢丝网,
                    tendon_allowable_stress_amplitude (MPa),
                    flange_web_slenderness_ratio,
                    construction_stage_concrete_tensile_limit (MPa),
                    service_combination3_concrete_tension_limit (MPa)
                "crack_width" (裂缝宽度):
                    highway_environment_category_type (1~7 公路环境类别),
                    railway_environment_category_type (1~6 铁路环境类别),
                    railway_limit_environment_category_type (1~11 铁路限值环境类别),
                    crack_setting_type: 1=0 2=0.10 3=0.15 4=0.20 5=0.25 6=禁止使用,
                    clear_protective_thickness (mm), protective_thickness (mm),
                    steel_bar_type: 1=带肋钢筋 2=光圆钢筋,
                    effect_coefficient_type: 1=软件自动计算 2=用户指定,
                    user_specified_effect_coefficient, is_epoxy_resin_rebar,
                    is_welded_rebar_skeleton, mq_mg (活载/恒载弯矩比), exposure_coefficient
                "moment_curvature" (弯矩曲率):
                    moment_curvature_type: 1=轴力P变化 2=弯矩M变化,
                    moment_curvature_model_type: 1=双线性模型 2=理想弹塑性模型
                "bearing_curve" (承载力曲线):
                    bearing_curve_count (计算点数),
                    angle_between_m_and_y_axis (弯矩方向与y轴夹角), force_p (轴力P)
            settings: Full desired group; omitted keys use SDK defaults
                      (该类别的完整目标参数，省略项使用 SDK 默认值)
        """
        try:
            if not isinstance(settings, dict):
                raise ToolInputError("settings must be a dict (settings 必须为字典)")
            provider.configure_check_analysis(kind, settings)
            changed = ", ".join(f"{k}={v}" for k, v in settings.items()) or "(SDK defaults)"
            return (
                f"Analysis setting '{kind}' replaced: {changed}; omitted fields use SDK defaults "
                "(检算分析设置已完整替换；省略项使用 SDK 默认值)"
            )
        except ValueError as e:
            raise ToolInputError(
                f"{e}. See tool description for valid kinds (未知设置类别，请查阅工具说明)"
            ) from e
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error configuring '{kind}' (配置检算分析设置失败): {e}") from e

    @mcp.tool()
    def manage_check_stirrup(
        action: Literal["update", "remove"],
        stirrup_id: int = -1,
        name: str = "",
        stirrup_type: Literal[1, 2] = 1,
        material_id: int = 1,
        limbs_number: int = 2,
        loops_number: int = 2,
        diameter: float = 0.020,
        spacing: float = 0.2,
        core_diameter: float = 0.0,
    ) -> str:
        """
        Update or remove a model checking stirrup definition
        (修改或删除模型中的检算箍筋定义).

        Use add_check_stirrup to create a definition, assign_element_stirrup to
        change element assignments, and set_check_stirrup_snapshot to write a
        model-side snapshot. This writes model checking definitions, not the
        imported CSAN snapshot; it does not regenerate a case or run verification.

        update requires name and sends every property, including defaults:
        read get_check_data(kind="stirrups") and carry forward values to retain.
        This is a full definition update, not a patch of supplied fields.
        The bridge tries stirrup_id first and falls back to name if not found;
        keep both identifiers consistent to avoid targeting another definition.

        remove sends only the ID/name selector; the shape fields are ignored.
        Inspect element references before removing a shared definition, because
        this wrapper does not reassign dependents or provide an undo operation.
        Length arguments use meters; only diameter is converted to millimeters
        for the backend. Returns a confirmation; read the definition and
        assignments back before the next concrete check.

        Args:
            action: "update" (修改) or "remove" (删除)
            stirrup_id: Definition ID; the bridge falls back to name if the ID is
                        nonpositive or not found (编号优先，未找到时按名称匹配)
            name: Stirrup definition name (箍筋定义名称)
            stirrup_type: 1=普通箍筋 (normal), 2=螺旋式箍筋 (spiral)
            material_id: Rebar material ID (钢筋材料号)
            limbs_number: Limbs, for normal stirrups (普通箍筋肢数)
            loops_number: Loops, for spiral stirrups (螺旋式箍筋环数)
            diameter: Stirrup diameter in meters (箍筋直径, 单位 m)
            spacing: Stirrup spacing in meters (箍筋间距, 单位 m)
            core_diameter: Spiral core diameter in meters (螺旋箍筋核心直径, 单位 m)
        """
        try:
            if action == "update":
                if not name:
                    raise ToolInputError("update requires name (修改需提供箍筋名称)")
                provider.update_check_stirrup(
                    stirrup_id=stirrup_id,
                    name=name,
                    stirrup_type=stirrup_type,
                    rebar_material_id=material_id,
                    limbs_number=limbs_number,
                    loops_number=loops_number,
                    diameter_m=diameter,
                    spacing_m=spacing,
                    core_diameter_m=core_diameter,
                )
                return f"Stirrup '{name}' updated (箍筋定义已修改)"
            if action == "remove":
                if stirrup_id <= 0 and not name:
                    raise ToolInputError(
                        "remove requires stirrup_id or name (删除需提供编号或名称)"
                    )
                provider.remove_check_stirrup(stirrup_id=stirrup_id, name=name)
                target = name or f"#{stirrup_id}"
                return f"Stirrup '{target}' removed (箍筋定义已删除)"
            raise ToolInputError(f"Unknown action '{action}'; use update/remove (未知操作)")
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error managing stirrup (管理箍筋定义失败): {e}") from e

    @mcp.tool()
    def assign_element_stirrup(
        action: Literal["shear", "torsion", "remove"],
        element_id: int = -1,
        stirrup_i_y: int = 1,
        stirrup_i_x: int = 1,
        stirrup_j_y: int = 1,
        stirrup_j_x: int = 1,
        stirrup_i: int = 1,
        stirrup_j: int = 1,
    ) -> str:
        """
        Assign or remove shear/torsion stirrup references on checking elements
        (指定或删除检算单元的抗剪/抗扭箍筋引用).

        Create the stirrup definitions with add_check_stirrup first. This changes
        element assignments, not the definitions themselves; manage_check_stirrup
        updates/removes definitions. set_element_stirrups handles bulk model
        snapshots with a different row schema.

        This writes model checking definitions. Imported CSAN snapshots can
        retain old assignments; use a newly generated case or native model export
        for readback after changing them.

        shear requires a positive element_id and uses the four I/J, vertical/
        transverse stirrup IDs. torsion also requires a positive element_id but
        uses only stirrup_i and stirrup_j. Each assignment sends the complete set
        for that action, including default ID 1 for omitted fields; other-action
        fields are ignored. Supply all intended IDs when replacing assignments.

        remove deletes assignments on one positive element_id; zero, negative
        or the default -1 removes assignments for ALL elements. Read the current
        checking data before a broad removal. Returns a confirmation without
        running checks or deleting the referenced stirrup definitions.
        (不同 action 使用不同字段；分配时省略编号采用 1，remove 的默认目标是全部单元。)

        Args:
            action: "shear" (抗剪箍筋), "torsion" (抗扭箍筋), or "remove" (删除)
            element_id: Element ID (单元号); for "remove", <=0 removes all elements
            stirrup_i_y: I-end vertical stirrup ID, shear only (I端竖向箍筋号)
            stirrup_i_x: I-end transverse stirrup ID, shear only (I端横向箍筋号)
            stirrup_j_y: J-end vertical stirrup ID, shear only (J端竖向箍筋号)
            stirrup_j_x: J-end transverse stirrup ID, shear only (J端横向箍筋号)
            stirrup_i: I-end stirrup ID, torsion only (I端抗扭箍筋号)
            stirrup_j: J-end stirrup ID, torsion only (J端抗扭箍筋号)
        """
        try:
            if action == "shear":
                if element_id <= 0:
                    raise ToolInputError("shear requires element_id (需提供单元号)")
                provider.set_element_shear_stirrup(
                    element_id=element_id,
                    stirrup_i_y=stirrup_i_y,
                    stirrup_i_x=stirrup_i_x,
                    stirrup_j_y=stirrup_j_y,
                    stirrup_j_x=stirrup_j_x,
                )
                return f"Shear stirrup assigned to element {element_id} (单元抗剪箍筋已指定)"
            if action == "torsion":
                if element_id <= 0:
                    raise ToolInputError("torsion requires element_id (需提供单元号)")
                provider.set_element_torsion_stirrup(
                    element_id=element_id, stirrup_i=stirrup_i, stirrup_j=stirrup_j
                )
                return f"Torsion stirrup assigned to element {element_id} (单元抗扭箍筋已指定)"
            if action == "remove":
                provider.remove_element_stirrup(element_id=element_id)
                scope = f"element {element_id}" if element_id > 0 else "all elements"
                return f"Stirrups removed from {scope} (单元箍筋已删除)"
            raise ToolInputError(
                f"Unknown action '{action}'; use shear/torsion/remove (未知操作)"
            )
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error assigning element stirrup (指定单元箍筋失败): {e}") from e

    @mcp.tool()
    def manage_check_case_file(
        action: Literal["open", "save"], name: str = "", file_path: str = "",
    ) -> str:
        """
        Open or save a concrete check case file (打开或保存混凝土检算工况文件).

        Use for the current checking data, including checkpoints before changing
        its settings. open_model_file/save_model_file handle the entire structural
        model instead; setup_concrete_check creates a new checking case definition.

        For open, file_path takes priority over name; with only name the backend
        resolves its default check-data directory. Opening replaces current
        checking data, so save existing work first if needed. For save, a nonempty
        file_path means save-as; otherwise the current case is saved in place.
        name is ignored on save. Existing destination files may be overwritten.

        Paths belong to the machine running QiaoTong. No file is uploaded or
        downloaded by the MCP process, and no automatic backup is created.
        Returns an operation confirmation without solving the case.
        (路径属于桥通主机；打开会替换当前检算数据，保存可能覆盖文件，不传输文件到 MCP 主机。)

        Args:
            action: "open" (打开) or "save" (保存)
            name: Check case name; for "open", resolves to the default check data
                  directory when file_path is empty (工况名称)
            file_path: Full path to the case file. For "open" it takes priority over
                       name; for "save" a non-empty value means save-as
                       (工况文件完整路径；保存时非空表示另存为)
        """
        try:
            if action == "open":
                if not name and not file_path:
                    raise ToolInputError("open requires name or file_path (需提供名称或路径)")
                provider.open_check_case(name=name, file_path=file_path)
                return f"Check case '{name or file_path}' opened (检算工况已打开)"
            if action == "save":
                provider.save_check_case(file_path=file_path)
                where = f" to {file_path}" if file_path else ""
                return f"Check case saved{where} (检算工况已保存)"
            raise ToolInputError(f"Unknown action '{action}'; use open/save (未知操作)")
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error managing check case file (管理检算工况文件失败): {e}") from e
