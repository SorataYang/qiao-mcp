"""Complete base-model definitions, separate from legacy CSAN editing tools."""

from mcp.server.mcpserver import MCPServer
from pydantic import TypeAdapter

from qiao_mcp.providers import BridgeProvider
from qiao_mcp.tools.check_schemas import (
    CheckCaseRequest,
    CheckCaseSnapshotResult,
    CheckMaterialRequest,
    CheckMaterialSnapshotResult,
    CheckStirrupDefinition,
    CheckStirrupSnapshotResult,
    ElementStirrupsDefinition,
    SectionReinforcementDefinition,
    SectionReinforcementId,
    SectionReinforcementSnapshotResult,
    SnapshotId,
)
from qiao_mcp.tools.envelope import ToolError, ToolInputError

_MATERIAL_ADAPTER: TypeAdapter[CheckMaterialRequest] = TypeAdapter(CheckMaterialRequest)
_CASE_ADAPTER: TypeAdapter[CheckCaseRequest] = TypeAdapter(CheckCaseRequest)


def register_check_snapshot_tools(mcp: MCPServer, provider: BridgeProvider) -> None:
    """Register fixed snapshot operations without changing legacy check contracts."""

    @mcp.tool()
    def manage_check_material(request: CheckMaterialRequest) -> CheckMaterialSnapshotResult:
        """Set a full check-material override or restore the base material (设置/恢复检算材料).

        set requires the complete UI-exported definition, including native model
        enums, stored modulus, properties and parameters. Keep all legal keys and
        units; do not build a replacement from an incomplete CSAN/material query.
        reset removes only the override for an explicit material ID. This is a
        base-model write with one commit, not a current-CSAN partial update.
        Requires cdb.get_check_material_snapshots and desktop capability
        check_material_snapshot=1. Commit once, then verify the complete native
        snapshot or absence of the reset override. A failed readback after commit
        must not be retried as a write. Inspect cdb.get_check_material_snapshots
        through call_qtmodel_api; this getter never reads the current CSAN window.

        Args:
            request: action=set with full definition, or action=reset with index.
        """
        try:
            spec = _MATERIAL_ADAPTER.validate_python(request)
        except ValueError as exc:
            raise ToolInputError(f"Invalid material snapshot request (检算材料请求无效): {exc}") from exc
        try:
            kwargs = {"definition": spec.definition.model_dump(mode="json")} if spec.action == "set" else {"index": spec.index}
            data = provider.write_check_material_snapshot(spec.action, **kwargs)
            return CheckMaterialSnapshotResult(status="success", committed=True, data=data,
                message="Check material override state verified (已核对基础模型检算材料覆盖状态)")
        except Exception as exc:
            raise ToolError(f"Error writing model check material (写入基础模型检算材料失败): {exc}") from exc

    @mcp.tool()
    def manage_check_case_definition(request: CheckCaseRequest) -> CheckCaseSnapshotResult:
        """Set/remove a complete base-model check case (完整设置或删除检算工况).

        Supports concrete, seismic and strengthening definitions. Native enums
        start at zero and all exported fields must be retained. Fields not stored
        by a family require their documented compatibility defaults (0 or six
        true flags); other values are rejected. Updating/removing a case
        invalidates its corresponding check file, including both names on rename.
        This does not import or solve a current CSAN case. For concrete only, use
        run_concrete_check after committing; it imports the named model case first.
        No seismic/strengthening solver is promised by that concrete tool.
        Requires cdb.get_check_case_snapshots and desktop capability
        check_case_snapshot=1. Commit once, then verify the full definition or
        absence of the removed family/ID. A failed readback after commit must not
        be retried as a write. Inspect cdb.get_check_case_snapshots through
        call_qtmodel_api; this getter reads the base model, not the current CSAN.

        Args:
            request: action=set plus full definition, or action=remove plus
                explicit family and index; both require model-write permission.
        """
        try:
            spec = _CASE_ADAPTER.validate_python(request)
        except ValueError as exc:
            raise ToolInputError(f"Invalid check-case snapshot request (检算工况请求无效): {exc}") from exc
        try:
            kwargs = ({"definition": spec.definition.model_dump(mode="json")} if spec.action == "set"
                      else {"family": spec.family, "index": spec.index})
            data = provider.write_check_case_snapshot(spec.action, **kwargs)
            return CheckCaseSnapshotResult(status="success", committed=True, data=data,
                message="Check case state verified (已核对基础模型检算工况状态)")
        except Exception as exc:
            raise ToolError(f"Error writing model check case (写入基础模型检算工况失败): {exc}") from exc

    @mcp.tool()
    def set_check_stirrup_snapshot(
        definition: CheckStirrupDefinition, original_id: SnapshotId | None = None,
    ) -> CheckStirrupSnapshotResult:
        """Set a complete base-model stirrup snapshot (完整设置箍筋快照).

        Retain exported field capitalization, stored dimensions and zero-based
        model enums. These differ from legacy check-stirrup tool arguments.
        When changing an ID, provide original_id so QiaoTong migrates element
        references; no source ID is inferred. Requires model-write permission.
        Requires cdb.get_model_stirrups and desktop check_stirrup_snapshot=1.
        Diameter is stored in mm; spacing/core diameter in m. Read the full base
        state, commit once, then verify all nine fields and every element
        reference, including unaffected definitions and zero/unassigned values.
        If readback fails after commit, do not repeat the write. Inspect
        cdb.get_model_stirrups through call_qtmodel_api; it reads the base model.

        Args:
            definition: Complete UI stirrup snapshot, including inactive fields.
            original_id: Explicit existing stirrup ID when renumbering; omitted
                uses the target StirrupTypeId without guessing a source ID.
        """
        try:
            spec = CheckStirrupDefinition.model_validate(definition)
        except ValueError as exc:
            raise ToolInputError(f"Invalid stirrup snapshot (箍筋快照不完整或无效): {exc}") from exc
        try:
            data = provider.write_check_stirrup_snapshot(definition=spec.model_dump(mode="json"), original_id=original_id)
            return CheckStirrupSnapshotResult(status="success", committed=True, data=data,
                message="Stirrup definition and element references verified (已核对箍筋完整定义及单元引用)")
        except Exception as exc:
            raise ToolError(f"Error writing model stirrup (写入基础模型箍筋失败): {exc}") from exc

    @mcp.tool()
    def set_element_stirrups(request: ElementStirrupsDefinition) -> CheckStirrupSnapshotResult:
        """Replace base-model stirrup assignments by family (批量完整替换单元配箍).

        shear and torsion are separate complete snapshots. None/omitted keeps a
        family; [] clears it. A zero stirrup ID means unassigned in that direction.
        The same element may occur in both families, but not twice in one family.
        References are validated by QiaoTong. Legacy assign_element_stirrup remains
        available for its existing current-CSAN workflow.
        Requires desktop element_stirrups_snapshot=1 and cdb.get_model_stirrups.
        Read the complete base state, commit once, then verify both families and
        unchanged definitions. Readback failure after commit must not trigger a
        repeated write; inspect cdb.get_model_stirrups through call_qtmodel_api.

        Args:
            request: shear five-entry rows and/or torsion three-entry rows, or
                explicit null to preserve a family. Both null changes no assignments.
        """
        try:
            spec = ElementStirrupsDefinition.model_validate(request)
        except ValueError as exc:
            raise ToolInputError(f"Invalid stirrup assignments (配箍快照无效): {exc}") from exc
        try:
            data = provider.write_element_stirrups_snapshot(**spec.model_dump(mode="json"))
            return CheckStirrupSnapshotResult(status="success", committed=True, data=data,
                message="Stirrup assignments verified (已核对配箍完整替换；None 保持、空列表清空)")
        except Exception as exc:
            raise ToolError(f"Error writing model stirrup assignments (写入基础模型配箍失败): {exc}") from exc

    @mcp.tool()
    def set_section_reinforcement(definition: SectionReinforcementDefinition) -> SectionReinforcementSnapshotResult:
        """Replace a complete base-model reinforcement snapshot (完整替换截面配筋).

        Use a full UI-exported definition including generation parameters AND
        actual bar points. Every field is required; empty arrays clear that part.
        Outer/inner rows have six entries, unlike the legacy five-entry tool.
        Lengths are in m. Native enum/type values must come from the model getter/export.
        Supports ordinary, I/J-end and tapered-group identifiers. This requires
        model-write permission and commits once. Existing get_check_data results
        describe current CSAN data and are not a lossless source for this snapshot.
        Requires cdb.get_section_reinforcement_snapshots and desktop capability
        section_reinforcement_snapshot=1. Read all definitions, commit once, then
        verify the full target and every unaffected definition. After a committed
        write, failed readback must not trigger a repeat. The getter can be called
        through call_qtmodel_api and does not read the current CSAN window.
        has_parameters=false requires empty global parameters, while parts/points
        remain independent. True preserves inactive rows. Actual points are stored
        as supplied; this tool does not generate reinforcement geometry.

        Args:
            definition: Complete exported section definition; retain inactive
                parameter rows, identity, native types and all actual points.
        """
        try:
            spec = SectionReinforcementDefinition.model_validate(definition)
        except ValueError as exc:
            raise ToolInputError(f"Invalid reinforcement snapshot (配筋快照不完整或无效): {exc}") from exc
        try:
            data = provider.write_section_reinforcement_snapshot("set", definition=spec.model_dump(mode="json"))
            return SectionReinforcementSnapshotResult(status="success", committed=True, data=data,
                message="Section reinforcement definitions verified (已核对截面完整配筋及无关定义保持)")
        except Exception as exc:
            raise ToolError(f"Error writing section reinforcement (写入截面配筋失败): {exc}") from exc

    @mcp.tool()
    def remove_section_reinforcement(section_id_name: SectionReinforcementId) -> SectionReinforcementSnapshotResult:
        """Delete reinforcement by complete base-model section identifier (按完整标识删除配筋).

        Uses the snapshot by-name endpoint, including tapered groups. It does not
        use the legacy current-CSAN sec_id/position endpoint or default to all sections.
        Requires cdb.get_section_reinforcement_snapshots and desktop capabilities
        section_reinforcement_readback=1 plus section_reinforcement_remove=1,
        or the complete section_reinforcement_snapshot=1 contract. Separate
        read/remove capabilities do not enable full replacement. Read before and after one commit; verify
        only the named reinforcement disappears and all other definitions remain.
        Missing targets are rejected. Failed readback after commit must not trigger
        a repeat; inspect the base-model getter through call_qtmodel_api.

        Args:
            section_id_name: Explicit exported identifier such as 1, 1-I, 1-J,
                or G7-2; obtain it from the model/export, not a guessed sequence.
        """
        try:
            data = provider.write_section_reinforcement_snapshot("remove", section_id_name=section_id_name)
            return SectionReinforcementSnapshotResult(status="success", committed=True, data=data,
                message="Section reinforcement removal verified (已核对指定配筋缺失及无关定义保持)")
        except Exception as exc:
            raise ToolError(f"Error removing section reinforcement (删除截面配筋失败): {exc}") from exc
