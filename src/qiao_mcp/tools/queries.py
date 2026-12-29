"""
MCP Query Tools — read-only information retrieval from the bridge model.
桥梁模型只读信息查询工具（合并版）

The four consolidated tools replace the former 52 single-purpose wrappers;
query_model_data adds native server filtering and pagination:
    query_model_data    — server-side typed filters and native query pages (服务端筛选分页)
    get_model_data      — entity/load/stage data by kind (按类型查询模型数据)
    find_entities       — locate nodes/elements by coordinates or attributes (按条件定位)
    calc_section_property — compute properties from raw geometry (按几何计算截面特性)
    get_special_results — post-analysis special results (专项分析结果)

All list outputs are paginated (limit/offset) to protect the LLM context window.
"""

import json
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import StrictInt, TypeAdapter

from qiao_mcp.providers import BridgeProvider
from qiao_mcp.results import data_result
from qiao_mcp.tools.envelope import ToolError, ToolInputError
from qiao_mcp.tools.schemas import (
    DataResult,
    EntitySearch,
    FiveNumbers,
    ModelDataKind,
    ModelQuery,
    ModelQueryResult,
    NonnegativeNumber,
    PageLimit,
    PageOffset,
    PositiveInteger,
    SpecialResultKind,
)

# 输出保护：单次返回的最大条数上限
MAX_LIMIT = 500

# qtmodel 2.8 新增的轻量概览接口；旧 SDK 缺少方法时明确报错。
_OVERVIEW_KINDS = frozenset(
    {"summary", "analysis_context", "project_metadata", "check_context", "structure_group_summaries"}
)


_CATALOG_KINDS = frozenset({
    "material_summaries", "material_detail", "load_case_summaries", "load_case_detail",
    "load_combination_summaries", "load_combination_detail", "construction_stage_summaries",
    "element_section", "spans", "tendon_material_statistics", "taper_section_groups",
})
_DETAIL_ID_PARAMETERS = {
    "material_detail": "material_id", "load_case_detail": "load_case_id",
    "load_combination_detail": "combination_id", "element_section": "ele_id",
}
_SERVER_PAGED_DETAILS = frozenset({"load_case_detail", "load_combination_detail"})
_MODEL_QUERY_ADAPTER: TypeAdapter[ModelQuery] = TypeAdapter(ModelQuery)


def _fmt(obj: Any) -> str:
    """Pretty-print any object as compact JSON for MCP responses."""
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


def register_query_tools(mcp: MCPServer, provider: BridgeProvider) -> None:
    """Register consolidated read-only query tools."""

    @mcp.tool()
    def query_model_data(request: ModelQuery) -> ModelQueryResult:
        """Filter and paginate model records on the bridge (服务端筛选分页查询).

        Unlike get_model_data, this never downloads all records for local
        filtering. Requires a qtmodel/QiaoTong build supporting the chosen
        endpoint; missing APIs fail explicitly. Filters are intersected by the
        server. IDs accept a positive integer or list (section_summaries: list
        only), not range strings. Names must be lists, not a single string.
        Node queries require at least one filter; near/tolerance are paired.
        Qiao-MCP caps input lists/pages at 500, or 100 for section summaries.
        The data object preserves native pagination fields without inventing
        totals or slicing again. Consult has_more/truncated when present.

        Args:
            request: Typed query selected by kind: nodes, elements, boundaries,
                loads, node_local_axes or section_summaries. Each kind has its
                own filters and limit/offset; see the nested input Schema.
        """
        try:
            query = _MODEL_QUERY_ADAPTER.validate_python(request)
            filters = query.model_dump(exclude={"kind"}, exclude_none=True)
            return ModelQueryResult(status="success", data=provider.query_model_data(query.kind, **filters))
        except ToolError:
            raise
        except ValueError as e:
            raise ToolInputError(f"Invalid model query (查询参数无效): {e}") from e
        except Exception as e:
            raise ToolError(f"Error querying model data (服务端查询失败): {e}") from e

    @mcp.tool()
    def get_model_data(
        kind: ModelDataKind,
        ids: StrictInt | list[StrictInt] | str | None = None,
        name: str = "",
        sec_id: int | None = None,
        position: Literal[0, 1] = 0,
        stage_id: int | None = None,
        limit: PageLimit = 100,
        offset: PageOffset = 0,
    ) -> DataResult:
        """
        Query model data by kind (按类型查询模型数据) — the single read tool for
        entities, loads, groups and stages. List results are paginated.

        Args:
            kind: What to query (查询类型):
                ── 实体 Entities ──
                "nodes" (节点, 可选 ids), "elements" (单元, 可选 ids),
                "materials" (材料), "sections" (截面列表),
                "section_detail" (截面详情, 需 sec_id, 可选 position 0=起端 1=末端),
                "section_shape" (截面形状, 需 sec_id),
                "section_property" (截面特性, 需 sec_id),
                "thickness" (板厚), "boundaries" (全部边界条件),
                "node_local_axis" (节点局部坐标), "constraint_equations" (约束方程),
                "effective_widths" (有效宽度), "reinforcement" (配筋数据)
                ── 组 Groups ──
                "structure_groups" (结构组名列表),
                "group_elements" (结构组内单元, 需 name),
                "group_nodes" (结构组内节点, 需 name)
                ── 荷载 Loads ──
                "load_cases" (荷载工况名), "nodal_force_loads" (节点力),
                "nodal_displacement_loads" (节点位移/沉降), "beam_element_loads" (梁单元荷载),
                "plate_element_loads" (板单元荷载), "initial_tension_loads" (初拉力),
                "cable_length_loads" (索长荷载), "pre_stress_loads" (预应力荷载；
                force/tension_stress 为张拉控制应力 Pa，tension_force 为单根钢束张拉力 N；
                新字段仅在后端提供时返回，不据此推断已求解损失),
                "node_masses" (节点质量；旧版 mass_info 为 [X质量, X惯量, Y惯量, Z惯量]，
                不含 Y/Z 平动质量，不可当作完整六自由度质量或直接写回),
                "tendon_properties" (钢束特性；后端可附 strength 及 strength_unit="Pa"),
                "tendon_material_statistics" (钢束材料用量汇总，按材料、特性、钢束组统计，
                可用 name 精确选择单束，重量单位 N。逐束明细和组合筛选用 mdb.get_tendon_material_statistics),
                "deviation_parameters" (制造偏差参数), "deviation_loads" (制造偏差荷载)
                ── 施工阶段 Stages ──
                "stages" (施工阶段名), "stage_elements" (阶段内单元, 需 stage_id),
                "stage_nodes" (阶段内节点, 需 stage_id), "stage_groups" (阶段内组, 需 stage_id)
                ── 概览 Overview (qtmodel 2.8+, 单次往返的轻量摘要; 旧版本返回无数据) ──
                "summary" (模型状态与实体数量), "analysis_context" (分析设置与已求解阶段),
                "project_metadata" (工程名称/单位/人员/日期), "check_context" (设计活载与检算上下文),
                "structure_group_summaries" (各结构组的节点/单元数量, 不展开成员)
                ── 轻量目录与详情 Native catalogs (需支持对应 API; 不支持时明确报错) ──
                "material_summaries" / "material_detail" (材料摘要/详情),
                "load_case_summaries" / "load_case_detail" (荷载工况摘要/分页详情),
                "load_combination_summaries" / "load_combination_detail" (组合摘要/分页详情),
                "construction_stage_summaries" (施工阶段摘要, stage_id 随阶段顺序变化),
                "taper_section_groups" (变截面组原始定义，保留参数短码，列表分页),
                "element_section" (单元插值后的实际端部截面, 需 ids 和可选 position),
                "spans" (跨度定义及单元/支承成员)。摘要不是无损写回快照。
            ids: Entity IDs for nodes/elements, int/list/range string "1to10" (编号).
                New *_detail and element_section require one positive integer
                or a one-item integer list, not a range string (新详情仅接受单个正整数编号).
            name: Group name for group_elements/group_nodes or exact tendon name for
                tendon_material_statistics (结构组名或钢束名称)
            sec_id: Section ID, for section_detail/section_shape/section_property (截面号)
            position: Tapered section end, for section_detail (变截面位置 0起/1末)
            stage_id: Stage ID, for stage_* kinds (施工阶段号)
            limit: Max items per page, default 100, max 500 (单页条数上限)
            offset: Skip count for pagination (翻页偏移)
        """
        try:
            if kind == "nodes":
                data = provider.get_node_data(ids=ids)
            elif kind == "elements":
                data = provider.get_element_data(ids=ids)
            elif kind == "materials":
                data = provider.get_material_data()
            elif kind == "sections":
                data = provider.get_section_names()
            elif kind == "section_detail":
                if sec_id is None:
                    raise ToolInputError("section_detail requires sec_id (需要提供 sec_id)")
                data = provider.get_section_data(sec_id=sec_id, position=position)
            elif kind == "section_shape":
                if sec_id is None:
                    raise ToolInputError("section_shape requires sec_id (需要提供 sec_id)")
                data = provider.get_section_shape(sec_id)
            elif kind == "section_property":
                if sec_id is None:
                    raise ToolInputError("section_property requires sec_id (需要提供 sec_id)")
                data = provider.get_section_property(sec_id)
            elif kind == "thickness":
                data = provider.get_thickness_data()
            elif kind == "boundaries":
                data = provider.get_boundary_data()
            elif kind == "node_local_axis":
                data = provider.get_node_local_axis_data()
            elif kind == "constraint_equations":
                data = provider.get_constraint_equation_data()
            elif kind == "effective_widths":
                data = provider.get_effective_width_data()
            elif kind == "reinforcement":
                data = provider.get_reinforcement_data()
            elif kind == "structure_groups":
                data = provider.get_structure_group_names()
            elif kind == "group_elements":
                if not name:
                    raise ToolInputError("group_elements requires name (需要提供结构组名 name)")
                data = provider.get_structure_group_elements(name=name)
            elif kind == "group_nodes":
                if not name:
                    raise ToolInputError("group_nodes requires name (需要提供结构组名 name)")
                data = provider.get_group_nodes(name)
            elif kind == "load_cases":
                data = provider.get_load_case_names()
            elif kind == "nodal_force_loads":
                data = provider.get_nodal_force_load_data()
            elif kind == "nodal_displacement_loads":
                data = provider.get_nodal_displacement_load_data()
            elif kind == "beam_element_loads":
                data = provider.get_beam_element_load_data()
            elif kind == "plate_element_loads":
                data = provider.get_plate_element_load_data()
            elif kind == "initial_tension_loads":
                data = provider.get_initial_tension_load_data()
            elif kind == "cable_length_loads":
                data = provider.get_cable_length_load_data()
            elif kind == "pre_stress_loads":
                data = provider.get_pre_stress_load_data()
            elif kind == "node_masses":
                data = provider.get_node_mass_data()
            elif kind == "tendon_properties":
                data = provider.get_tendon_property_data()
            elif kind == "deviation_parameters":
                data = provider.get_deviation_parameters()
            elif kind == "deviation_loads":
                data = provider.get_deviation_load_data()
            elif kind == "stages":
                data = provider.get_stage_names()
            elif kind == "stage_elements":
                if stage_id is None:
                    raise ToolInputError("stage_elements requires stage_id (需要提供 stage_id)")
                data = provider.get_elements_of_stage(stage_id)
            elif kind == "stage_nodes":
                if stage_id is None:
                    raise ToolInputError("stage_nodes requires stage_id (需要提供 stage_id)")
                data = provider.get_nodes_of_stage(stage_id)
            elif kind == "stage_groups":
                if stage_id is None:
                    raise ToolInputError("stage_groups requires stage_id (需要提供 stage_id)")
                data = provider.get_groups_of_stage(stage_id)
            elif kind in _CATALOG_KINDS:
                options: dict[str, Any] = {}
                if kind in _DETAIL_ID_PARAMETERS:
                    entity_id = ids[0] if isinstance(ids, list) and len(ids) == 1 else ids
                    if type(entity_id) is not int or entity_id <= 0:
                        raise ToolInputError(f"{kind} requires one positive integer in ids (需要单个正整数编号)")
                    options[_DETAIL_ID_PARAMETERS[kind]] = entity_id
                if kind == "element_section":
                    options["position"] = position
                if kind == "tendon_material_statistics":
                    options.update(tendon_names=name or None, include_details=False)
                if kind in _SERVER_PAGED_DETAILS:
                    options.update(limit=limit, offset=offset)
                data = provider.get_model_catalog_data(kind, **options)
                if kind in _SERVER_PAGED_DETAILS:
                    return data_result(provider, "get_model_data", data, f"{kind}:\n{_fmt(data)}", selectors={"kind": kind, "ids": ids, "name": name, "sec_id": sec_id, "position": position, "stage_id": stage_id}, limit=limit, offset=offset, backend_page=kind in _SERVER_PAGED_DETAILS)
            elif kind in _OVERVIEW_KINDS:
                data = provider.get_model_overview(kind)
            else:
                raise ToolInputError(f"Unknown kind '{kind}'. See tool description for the full list "
                    f"(未知查询类型，请查阅工具说明)")

            if data is None or data == [] or data == {}:
                if kind in _OVERVIEW_KINDS:
                    return (
                        data_result(provider, "get_model_data", data, f"No data for kind='{kind}' (无数据). These overview kinds need "
                        "qtmodel 2.8+ and a QiaoTong build that serves them; on older "
                        "versions fall back to nodes/elements/… kinds "
                        "(概览接口需 qtmodel 2.8+ 与对应桥通版本，旧版本请改用具体实体类型).", selectors={"kind": kind, "ids": ids, "name": name, "sec_id": sec_id, "position": position, "stage_id": stage_id}, limit=limit, offset=offset, backend_page=kind in _SERVER_PAGED_DETAILS)
                    )
                return data_result(provider, "get_model_data", data, f"No data for kind='{kind}' (无数据). Model may be empty or analysis not run.", selectors={"kind": kind, "ids": ids, "name": name, "sec_id": sec_id, "position": position, "stage_id": stage_id}, limit=limit, offset=offset, backend_page=kind in _SERVER_PAGED_DETAILS)
            return data_result(provider, "get_model_data", data, f"{kind}:\n{_paginate(data, limit, offset)}", selectors={"kind": kind, "ids": ids, "name": name, "sec_id": sec_id, "position": position, "stage_id": stage_id}, limit=limit, offset=offset, backend_page=kind in _SERVER_PAGED_DETAILS)
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error querying {kind} (查询失败): {e}") from e

    @mcp.tool()
    def find_entities(
        by: EntitySearch,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        tolerance: NonnegativeNumber = 1e-3,
        name: str = "",
        index: int | None = None,
        ids: StrictInt | list[StrictInt] | str | None = None,
        span_info_name: str = "",
        limit: PageLimit = 100,
        offset: PageOffset = 0,
    ) -> str:
        """
        Locate nodes/elements by coordinates or attributes (按坐标或属性定位节点/单元).

        Use to resolve IDs or inspect one selected attribute before editing the
        model. get_model_data lists full entity records; query_model_data offers
        typed combined filters. Choose one by mode and supply its required
        selector from the schema; unrelated selectors are ignored for that mode.

        Point modes use all three coordinates and the search tolerance. Material
        searches use a name, section searches use an ID, and span modes use an
        existing span-info name. element_type accepts one positive ID; element_weight
        accepts a selection and returns force-weight in N, including material
        construction factors, independently of displayed units.

        Reads without modifying or refreshing the model. Returns a named text
        result with local pagination for lists, or "Nothing found" when empty.
        A missing required mode selector is an input error, not an empty match.
        (按模式选择参数；列表本地分页，缺少必需筛选条件会报错，查询不改模型。)

        Args:
            by: Search mode (查找方式):
                "node_at_point" (按坐标找节点, 需 x/y/z, 可选 tolerance),
                "elements_at_point" (按坐标找单元, 需 x/y/z, 可选 tolerance),
                "elements_by_material" (按材料名找单元, 需 name),
                "elements_by_section" (按截面号找单元, 需 index),
                "element_type" (查单个单元类型, ids 须为一个正整数),
                "element_weight" (查单元重量，固定 N、包含材料构造系数，不随显示单位变化；需 ids),
                "span_supports" (跨径支承信息, 需 span_info_name),
                "span_elements" (跨径单元信息, 需 span_info_name)
            x: X coordinate, used by the point-search modes (点查找坐标X)
            y: Y coordinate, used by the point-search modes (点查找坐标Y)
            z: Z coordinate, used by the point-search modes (点查找坐标Z)
            tolerance: Search tolerance (容差)
            name: Material name (材料名)
            index: Section ID (截面号)
            ids: Element IDs; element_type accepts one positive integer only
                (单元编号；element_type 仅接受单个正整数)
            span_info_name: Span info name (跨径信息名)
            limit: Max items per page (单页条数上限)
            offset: Pagination offset (翻页偏移)
        """
        try:
            if by == "node_at_point":
                data = provider.get_node_id(x, y, z, tolerance)
            elif by == "elements_at_point":
                data = provider.get_elements_by_point(x, y, z, tolerance)
            elif by == "elements_by_material":
                if not name:
                    raise ToolInputError("elements_by_material requires name (需要材料名)")
                data = provider.get_elements_by_material(name)
            elif by == "elements_by_section":
                if index is None:
                    raise ToolInputError("elements_by_section requires index (需要截面号)")
                data = provider.get_elements_by_section(index)
            elif by == "element_type":
                element_id = ids[0] if isinstance(ids, list) and len(ids) == 1 else ids
                if type(element_id) is not int or element_id <= 0:
                    raise ToolInputError("element_type requires one positive integer ID (单元类型查询需要单个正整数编号)")
                data = provider.get_element_type(element_id)
            elif by == "element_weight":
                if ids is None:
                    raise ToolInputError("element_weight requires ids (需要单元编号)")
                data = provider.get_element_weight(ids)
            elif by == "span_supports":
                if not span_info_name:
                    raise ToolInputError("span_supports requires span_info_name (需要跨径信息名)")
                data = provider.get_span_supports(span_info_name)
            elif by == "span_elements":
                if not span_info_name:
                    raise ToolInputError("span_elements requires span_info_name (需要跨径信息名)")
                data = provider.get_span_elements(span_info_name)
            else:
                raise ToolInputError(f"Unknown search mode '{by}' (未知查找方式，请查阅工具说明)")

            if data is None or data == []:
                return f"Nothing found for by='{by}' (未找到匹配项)"
            return f"{by}:\n{_paginate(data, limit, offset)}"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error finding entities (查找失败): {e}") from e

    @mcp.tool()
    def calc_section_property(
        loop_segments: list[dict] | None = None,
        sec_lines: list[FiveNumbers] | None = None,
    ) -> str:
        """
        Compute section properties from raw geometry, without creating a section
        (按几何直接计算截面特性，不创建截面).

        Use to evaluate a candidate polygon or line-width shape before storing
        it in the model. Returns calculated values in the message; existing
        model sections are unchanged. To read an existing section, use
        get_model_data(kind="section_property", sec_id=...). To recompute and
        store properties for every model section, use calculate_section_property.
        (用于候选几何试算；读取已有截面用 get_model_data，重新计算并保存模型中
        全部截面特性用 calculate_section_property。)

        Provide EXACTLY ONE of loop_segments or sec_lines (二者恰选其一).

        Args:
            loop_segments: Polygon loops [{"main": [[x,y],...], "sub": ...}, ...]
                           (多边形环定义)
            sec_lines: Line-width segments [[x1,y1,x2,y2,width], ...] (线宽定义)
        """
        try:
            if (loop_segments is None) == (sec_lines is None):
                raise ToolInputError("Provide exactly one of loop_segments / sec_lines (两者恰选其一)")
            if loop_segments is not None:
                data = provider.get_section_property_by_loops(loop_segments)
            else:
                data = provider.get_section_property_by_lines(sec_lines)
            return f"Section properties:\n{_fmt(data)}"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error calculating section property (计算截面特性失败): {e}") from e

    @mcp.tool()
    def get_special_results(
        kind: SpecialResultKind,
        ids: int | list[int] | str | None = None,
        case_name: str = "",
        node_id: int | None = None,
        mode: PositiveInteger = 1,
        stage_id: int = 1,
        result_kind: int = 1,
        envelop_type: int = 1,
        increment_type: int = 1,
        limit: PageLimit = 100,
        offset: PageOffset = 0,
    ) -> DataResult:
        """
        Get special post-analysis results (专项分析结果查询) — beyond the basic
        deformation/force/stress/reaction of get_analysis_results.

        Args:
            kind: Result kind (结果类型):
                "vibration_modal" (自振振型, 需 mode), "buckling_modal" (屈曲振型, 需 mode),
                "period_vibration" (周期与振型汇总), "buckling_eigenvalue" (屈曲特征值),
                "self_concurrent_reaction" (自并发反力, 需 node_id + case_name),
                "all_concurrent_reaction" (全并发反力, 需 node_id + case_name),
                "concurrent_force" (单元自身并发内力, 需 ids + 完整 case_name;
                each element uses its own controlling extreme, not a shared
                loading position; all requested IDs require native results),
                "elastic_link_force" (弹性连接内力, 需 ids),
                "constraint_equation_force" (约束方程内力, 需 ids),
                "cable_element_length" (索单元无应力长度, 需 ids)
            ids: Element/link IDs (单元/连接编号)
            case_name: Load case name (荷载工况名). Boundary forces accept full
                result names such as ST:运营:边界; a name without its result prefix
                must be unique. Preserve colons within the actual case name.
            node_id: For self_concurrent_reaction, the queried support node.
                For all_concurrent_reaction, the controlling support node;
                returned rows retain each affected support node's own node_id
                (完全并发请求指定控制节点，返回各支承节点的同时反力).
            mode: Mode number for modal results (振型阶数)
            stage_id: For boundary forces: positive=construction stage,
                0=construction envelope, negative=operation (正数施工阶段，0包络，负数运营)
                For cable_element_length: positive=construction stage; negative=
                configured completed-bridge stage, which need not be the last.
                Cable length has no envelope: stage_id=0 is rejected.
            result_kind: For elastic_link_force / constraint_equation_force:
                construction-stage component 1=total, 2=prestress, 3=creep/shrinkage,
                4=dead load; ignored by other kinds (施工阶段分量：合计/预应力/收缩徐变/恒载)
            envelop_type: For elastic_link_force / constraint_equation_force:
                1=maximum, 2=minimum; ignored by other kinds
                (连接/约束方程力的包络：1最大、2最小，其他种类不使用)
                Boundary envelopes require result_kind=1 and increment_type=1.
                Missing native components are unavailable, not zero-valued results.
                All boundary-force selections must have native rows for every
                requested ID; missing IDs reject the whole query in construction,
                envelope and operation results. IDs are never silently dropped.
            increment_type: For elastic_link_force / constraint_equation_force /
                cable_element_length: 1=total, 2=increment. Operation-stage cable
                length requires 1 and returns the completed-bridge total; use a
                positive stage_id for increments. A first-stage cable increment
                equals its total; later native increments contain length changes
                with zero geometry fields. Missing requested cable IDs are rejected,
                never substituted or silently omitted. Other kinds ignore this flag
                (1全量、2增量；运营索长只接受全量，不提供施工包络).
            limit: Max items per page (单页条数上限)
            offset: Pagination offset (翻页偏移)
        """
        try:
            if kind == "vibration_modal":
                data = provider.get_vibration_modal_results(mode=mode)
            elif kind == "buckling_modal":
                data = provider.get_buckling_modal_results(mode=mode)
            elif kind == "period_vibration":
                data = provider.get_period_and_vibration_results()
            elif kind == "buckling_eigenvalue":
                data = provider.get_buckling_eigenvalue()
            elif kind == "self_concurrent_reaction":
                if node_id is None or not case_name:
                    raise ToolInputError("self_concurrent_reaction requires node_id and case_name")
                data = provider.get_self_concurrent_reaction(node_id, case_name)
            elif kind == "all_concurrent_reaction":
                if node_id is None or not case_name:
                    raise ToolInputError("all_concurrent_reaction requires node_id and case_name")
                data = provider.get_all_concurrent_reaction(node_id, case_name)
            elif kind == "concurrent_force":
                if ids is None or not case_name:
                    raise ToolInputError("concurrent_force requires ids and case_name")
                data = provider.get_concurrent_force(ids, case_name)
            elif kind == "elastic_link_force":
                if ids is None:
                    raise ToolInputError("elastic_link_force requires ids")
                data = provider.get_elastic_link_force(
                    ids, result_kind, stage_id, envelop_type, increment_type, case_name
                )
            elif kind == "constraint_equation_force":
                if ids is None:
                    raise ToolInputError("constraint_equation_force requires ids")
                data = provider.get_constrain_equation_force(
                    ids, result_kind, stage_id, envelop_type, increment_type, case_name
                )
            elif kind == "cable_element_length":
                if ids is None:
                    raise ToolInputError("cable_element_length requires ids")
                data = provider.get_cable_element_length(ids, stage_id, increment_type)
            else:
                raise ToolInputError(f"Unknown result kind '{kind}' (未知结果类型，请查阅工具说明)")

            if data is None or data == []:
                return data_result(provider, "get_special_results", data, f"No results for kind='{kind}' (无结果). Has the analysis been run?", selectors={"kind": kind, "ids": ids, "case_name": case_name, "node_id": node_id, "mode": mode, "stage_id": stage_id, "result_kind": result_kind, "envelop_type": envelop_type, "increment_type": increment_type}, limit=limit, offset=offset)
            return data_result(provider, "get_special_results", data, f"{kind}:\n{_paginate(data, limit, offset)}", selectors={"kind": kind, "ids": ids, "case_name": case_name, "node_id": node_id, "mode": mode, "stage_id": stage_id, "result_kind": result_kind, "envelop_type": envelop_type, "increment_type": increment_type}, limit=limit, offset=offset)
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error getting special results (查询专项结果失败): {e}") from e
