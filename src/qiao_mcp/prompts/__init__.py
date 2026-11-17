"""
MCP Prompts for bridge design workflows.
桥梁设计工作流模板

Provides guided workflow templates for common bridge design scenarios.
"""

from mcp.server.mcpserver import MCPServer


def register_prompts(mcp: MCPServer):
    """Register all MCP prompts."""

    @mcp.prompt()
    def analyze_transversal(case_name: str = "横向工况") -> str:
        """Guide a transversal definition, solve and verified result-query workflow.

        Args:
            case_name: Intended transversal case name (横向工况名称).
        """
        return f"""Set up and analyze the transversal case {case_name!r} in QiaoTong.
This is a guided workflow, not an automatic model replacement. Fixed load units
are kN; lengths and node distribution widths are m, independent of display units.

1. Inspect `get_model_status`. If blocked, use `get_model_edit_readiness` to
   explain the bridge's requirements. Let the user prepare the model in QiaoTong;
   never switch stages or delete results automatically.
2. Read `get_model_data` with kind="analysis_context" to inspect settings, and
   explicitly use `configure_live_load_system` with system="china_transversal".
   Keep clear_existing=False unless the user explicitly chose clearing old loads.
   A rejected switch must not be retried with clearing enabled automatically.
3. Use `query_model_data` to identify the existing nodes/beam elements. Keep the
   lane's intended node order; each adjacent pair must already have a direct beam.
4. Use `set_transversal_vehicle` and `set_transversal_lane` with complete physical
   definitions and explicit add/update actions. distribution_widths are meters.
   Capture each returned data.index; inspect `get_transversal_data` if needed.
5. Use those actual IDs in `set_transversal_case`. Supply impact multiplier,
   positive factors for 1..N lanes, the factor above N lanes, and the description.
   Query the case back. Definitions do not switch systems or run a solve.
6. If a load combination is needed, use `add_load_combine` with the documented
   TV component type. That combination code does not establish a result prefix.
7. Use `configure_operation_stage` with the final construction stage and all four
   explicit case lists. Include existing cases that should remain enabled;
   [] deliberately disables a family. Include {case_name!r} in transversal_load_cases.
8. After reviewing the definitions/settings with the user, call `run_analysis`
   explicitly. Only proceed when the solve completes successfully.
9. Obtain the exact complete result case identifier from QiaoTong's results/UI
   or a verified backend query. If it is unavailable, report that missing input.
   Do not guess a TV:/MV: prefix from the definition or combination name.
10. Use `get_analysis_results` with case_name_mode="full" and that exact identifier
    for force, deformation and reaction. State the result units and the queried
    stage/case when reviewing values. Offline transport tests do not prove
    engineering accuracy; validate a dedicated test model against known results.
"""

    @mcp.prompt()
    def design_simple_beam(
        span_length: float = 20.0,
        beam_height: float = 1.5,
        material: str = "C50",
    ) -> str:
        """
        Guided workflow for designing a simple beam bridge (简支梁桥设计流程).

        Args:
            span_length: Span length in meters (跨径，单位m)
            beam_height: Beam height in meters (梁高，单位m)
            material: Concrete grade (混凝土等级)
        """
        return f"""You are a bridge structural engineer assistant. Please help design a simple beam bridge
with the following parameters:

## Design Parameters (设计参数)
- Span length (跨径): {span_length}m
- Beam height (梁高): {beam_height}m
- Material (材料): {material}

## Workflow Steps (工作流步骤)

0. **Inspect State (检查状态)**: Use `get_model_status` and work in an editable model.
1. **Create Material (创建材料)**: Use `create_material` with name/database {material}; inspect existing names before replacing one.
2. **Create Section (创建截面)**: Use `create_section` tool to create the beam cross-section
3. **Create Nodes (创建节点)**: Use `create_nodes_linear` for equal spacing or `create_nodes` for explicit coordinates; read actual IDs back.
4. **Create Elements (创建单元)**: Use `create_beam_element`, or `create_beam_elements_linear` only for verified consecutive node IDs.
5. **Set Supports (设置支承)**: Use `set_support` tool to add boundary conditions
   - Left support: pin (铰接) - fix DX, DY, DZ
   - Right support: roller (滑动) - fix DY, DZ
6. **Apply Loads (施加荷载)**: Create the load group/case, then use `apply_nodal_force` for node point loads or `apply_beam_distributed_load` for beam line loads. Verify native units. Activate structure groups with `add_construction_stage` and configure self-weight with `set_self_weight_stage`. Stage merging requires `construction_stage_definition=1` and is unavailable on the current restricted API.
7. **Validate Model (验证模型)**: Use `validate_model` to check for issues
8. **Configure Analysis (配置分析)**: Use `configure_analysis` to set up the analysis
9. **Solve and Review (求解及查看结果)**: Call `run_analysis`; only after success use `get_analysis_results` to check deformation and forces.

Please proceed step by step, explaining each action and its engineering rationale.
请按步骤进行，解释每个操作及其工程依据。
"""

    @mcp.prompt()
    def design_continuous_beam(
        spans: str = "30+50+30",
        material: str = "C50",
    ) -> str:
        """
        Guided workflow for designing a continuous beam bridge (连续梁桥设计流程).

        Args:
            spans: Span arrangement, e.g. '30+50+30' in meters (跨径布置)
            material: Concrete grade (混凝土等级)
        """
        return f"""You are a bridge structural engineer assistant. Please help design a continuous beam bridge.

## Design Parameters (设计参数)
- Span arrangement (跨径布置): {spans}m
- Material (材料): {material}

## Workflow Steps (工作流步骤)

1. **Parse Span Info**: Parse span arrangement "{spans}" to determine support locations
2. **Create Material**: Add concrete material {material} with creep/shrinkage parameters
3. **Create Sections**: Use `create_tapered_section` for end sections, then `add_tapper_section_group` for the variation law; `calc_section_property` only evaluates candidate geometry, while `calculate_section_property` rewrites all stored section properties.
4. **Create Nodes**: Create nodes at supports, quarter-points, and midspan
5. **Create Elements**: Connect with beam elements, assign tapered sections
6. **Set Supports**: Apply appropriate boundary conditions at each pier/abutment
7. **Define Construction Stages**: Set up cantilever construction stages if applicable
8. **Apply Dead/Live Loads**: Activate structure groups with `add_construction_stage` and configure automatic self-weight with `set_self_weight_stage`; create cases for secondary dead load and other loads. Stage merging requires `construction_stage_definition=1` and is unavailable on the current restricted API.
9. **Add Prestressing**: Define tendon profiles and use `apply_prestress`; cable axial-force and unstressed-length inputs use `add_initial_tension_load` and `add_cable_length_load`. Read tendon definitions with `get_tendon_info`; computed losses require `get_tendon_loss_results` after a successful solve.
10. **Validate & Analyze**: Use `validate_model`, `configure_analysis` and then `run_analysis`; settings alone do not run a solve.
11. **Review Results**: Check stresses, deformations at critical sections

请注意连续梁的关键设计要点：跨中和支座处的弯矩分布、预应力筋布置、施工阶段分析。
"""

    @mcp.prompt()
    def check_structure(
        check_standard: str = "JTG3362-2018",
    ) -> str:
        """
        Guided workflow for structural code checking (结构检算工作流).

        Args:
            check_standard: Design code standard (检算规范),
                           e.g. 'JTG3362-2018' (公路), 'TB10092-2017' (铁路)
        """
        return f"""You are a bridge structural engineer assistant. Please help perform structural code checking.

## Check Standard (检算规范): {check_standard}

## Workflow Steps (工作流步骤)

1. **Review Model**: First use `get_model_info` to understand the current model
2. **Review Results**: Use `get_analysis_results` to check critical force/stress values
3. **Identify Critical Sections**: Determine governing sections based on force envelopes
4. **Set Up Load Combinations**: Define code-required load combinations
5. **Configure Check Cases**: Set up concrete/steel check cases per {check_standard}
6. **Add Reinforcement if needed**: Configure reinforcement for concrete members
7. **Run Check**: Execute structural verification
8. **Evaluate Results**: Review check results against allowable limits

请确保所有检算工况覆盖了规范 {check_standard} 要求的所有组合。
"""

    @mcp.prompt()
    def construction_stage_analysis() -> str:
        """
        Guided workflow for construction stage analysis (施工阶段分析工作流).
        """
        return """You are a bridge structural engineer assistant. Please help set up construction stage analysis.

## Workflow Steps (工作流步骤)

1. **Review Model Structure**: Use `get_model_info` to understand the model components
2. **Define Structure Groups**: Use `add_to_structure_group` for nodes/elements; `add_elements_to_group` is the element-only convenience. Removing membership uses `remove_from_structure_group`, not deletion of the group or entities (按施工顺序组织结构组).
3. **Define Boundary Groups**: Group boundaries that change during construction
4. **Define Load Groups**: Group loads by application stage
5. **Create Construction Stages**: Use `add_construction_stage` to define each stage with:
   - Duration (时长)
   - Activated structure groups, ages and self-weight stages (激活结构组、龄期和计自重阶段)
   - Activated boundary groups and load groups (激活边界组及荷载组)
   The dedicated tool exposes activation only. For deactivation or temporary
   loads, discover `mdb.add_construction_stage` with `list_qtmodel_api` and use
   `call_qtmodel_api` with its actual signature (钝化/临时荷载需经网关，先查签名).
6. **Configure Creep/Shrinkage**: Enable time-dependent analysis if concrete
7. **Set Analysis Parameters**: Configure construction stage analysis settings
8. **Validate**: Run `validate_model` before analysis
9. **Analyze**: Call `run_analysis` explicitly and check successful completion.
10. **Review Stage Results**: Use `get_analysis_results` with the required stage.
    `switch_display_stage` selects the modeling view by name;
    `change_construct_stage` selects the display by index in preprocessing and
    rejects solving/postprocessing. Neither computes results or selects a result query.

For temperature loads select uniform element temperature (`add_system_temperature`),
linear gradient (`add_gradient_temperature`), code-based section parameters
(`add_beam_section_temperature`) or an explicit profile (`add_custom_temperature`).
Verify the relevant native units and temperature convention before applying values.

关键要点：确保施工顺序逻辑正确，龄期设置合理，安装方法选择正确（变形法/无应力法）。
"""
