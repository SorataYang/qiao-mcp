"""合并查询工具行为测试：kind 分发、分页限流、必填参数校验。"""

from unittest.mock import Mock

import pytest
from conftest import tool_fns, tool_text

from qiao_mcp.tools.envelope import ToolError, ToolInputError
from qiao_mcp.tools.queries import MAX_LIMIT, register_query_tools


def _fns(fake_provider):
    return tool_fns(register_query_tools, fake_provider)


def test_five_query_tools_registered(fake_provider):
    fns = _fns(fake_provider)
    assert set(fns) == {
        "query_model_data",
        "get_model_data",
        "find_entities",
        "calc_section_property",
        "get_special_results",
    }


def test_kind_dispatch_nodes_with_ids(fake_provider, monkeypatch):
    monkeypatch.setattr(
        fake_provider, "get_node_data",
        lambda ids: [{"node_id": 1, "x": 0, "y": 0, "z": 0}],
    )
    fns = _fns(fake_provider)
    text = tool_text(fns["get_model_data"](kind="nodes", ids="1to10"))
    assert "node_id" in text


def test_pagination_truncates_and_reports(fake_provider, monkeypatch):
    monkeypatch.setattr(
        fake_provider, "get_node_data", lambda ids: [{"node_id": i} for i in range(250)]
    )
    fns = _fns(fake_provider)
    text = tool_text(fns["get_model_data"](kind="nodes", limit=100))
    assert "[1–100 of 250]" in text
    assert "TRUNCATED" in text and "offset=100" in text
    text2 = tool_text(fns["get_model_data"](kind="nodes", limit=100, offset=100))
    assert "[101–200 of 250]" in text2
    text3 = tool_text(fns["get_model_data"](kind="nodes", limit=100, offset=200))
    assert "[201–250 of 250]" in text3
    assert "TRUNCATED" not in text3


def test_limit_is_capped(fake_provider, monkeypatch):
    monkeypatch.setattr(
        fake_provider, "get_node_data", lambda ids: [{"node_id": i} for i in range(1000)]
    )
    fns = _fns(fake_provider)
    text = tool_text(fns["get_model_data"](kind="nodes", limit=99999))
    assert f"[1–{MAX_LIMIT} of 1000]" in text, "limit 必须被钳制到 MAX_LIMIT"


def test_required_param_guards(fake_provider):
    fns = _fns(fake_provider)
    for kind in ("section_detail", "group_elements", "stage_elements"):
        with pytest.raises(ToolInputError):
            fns["get_model_data"](kind=kind)
    assert fake_provider._mdb.calls == [], "缺必填参数时不得发起查询"
    assert fake_provider._odb.calls == [], "缺必填参数时不得发起查询"


def test_unknown_kind_rejected(fake_provider):
    fns = _fns(fake_provider)
    with pytest.raises(ToolInputError):
        fns["get_model_data"](kind="bogus")
    with pytest.raises(ToolInputError):
        fns["find_entities"](by="bogus")
    with pytest.raises(ToolInputError):
        fns["get_special_results"](kind="bogus")


def test_find_entities_point_search(fake_provider, monkeypatch):
    monkeypatch.setattr(fake_provider, "get_node_id", lambda x, y, z, tol: 42)
    fns = _fns(fake_provider)
    text = tool_text(fns["find_entities"](by="node_at_point", x=1.0, y=2.0, z=3.0))
    assert "42" in text


def test_calc_section_property_requires_exactly_one_input(fake_provider):
    fns = _fns(fake_provider)
    with pytest.raises(ToolInputError):
        fns["calc_section_property"]()
    with pytest.raises(ToolInputError):
        fns["calc_section_property"](
            loop_segments=[{"main": [[0, 0], [1, 0], [1, 1]]}],
            sec_lines=[[0, 0, 1, 0, 0.1]],
        )


def test_special_results_modal_dispatch(fake_provider, monkeypatch):
    monkeypatch.setattr(
        fake_provider, "get_vibration_modal_results",
        lambda mode: [{"mode": mode, "freq": 1.23}],
    )
    fns = _fns(fake_provider)
    text = tool_text(fns["get_special_results"](kind="vibration_modal", mode=2))
    assert "1.23" in text


@pytest.mark.parametrize("stage,increment", [(1, 1), (2, 2), (-2, 1)])
def test_cable_length_keeps_selectors_and_native_values(fake_provider, stage, increment):
    rows = [{"element_id": 9, "unstressed_length": -0.003125,
             "cos_a_xi": 0.0, "cos_a_yi": 0.0, "cos_a_zi": 0.0,
             "cos_a_xj": 0.0, "cos_a_yj": 0.0, "cos_a_zj": 0.0,
             "dx": 0.0, "dy": 0.0, "dz": 0.0}]
    fake_provider._odb.get_cable_element_length = Mock(return_value=rows)
    result = _fns(fake_provider)["get_special_results"](
        kind="cable_element_length", ids=[9], stage_id=stage, increment_type=increment)
    fake_provider._odb.get_cable_element_length.assert_called_once_with([9], stage, increment)
    assert result["data"] == rows
    assert result["source"]["selectors"]["stage_id"] == stage
    assert result["source"]["selectors"]["increment_type"] == increment
    assert fake_provider._mdb.calls == []


@pytest.mark.parametrize("stage,increment", [(0, 1), (-1, 2), (99, 1)])
def test_cable_length_backend_rejection_is_not_retried_or_replaced(fake_provider, stage, increment):
    fake_provider._odb.get_cable_element_length = Mock(side_effect=RuntimeError("Native cable result unavailable"))
    with pytest.raises(ToolError, match="Native cable result unavailable"):
        _fns(fake_provider)["get_special_results"](
            kind="cable_element_length", ids=[9], stage_id=stage, increment_type=increment)
    fake_provider._odb.get_cable_element_length.assert_called_once_with([9], stage, increment)
    assert fake_provider._mdb.calls == []


def test_concurrent_force_preserves_native_components_and_selection(fake_provider):
    rows = [{"element_id": 9, "force_i": {"Fx": -3.125, "Fy": 1.0, "Fz": 2.0,
             "Mx": 4.0, "My": 5.0, "Mz": 6.0}, "force_j": {"Fx": 7.0, "Fy": 8.0,
             "Fz": 9.0, "Mx": 10.0, "My": 11.0, "Mz": 12.0}}]
    name = "SM:并发:诊断_Mz最小"
    fake_provider._odb.get_concurrent_force = Mock(return_value=rows)
    result = _fns(fake_provider)["get_special_results"](kind="concurrent_force", ids=[9], case_name=name)
    fake_provider._odb.get_concurrent_force.assert_called_once_with([9], name)
    assert result["data"] == rows
    assert result["source"]["selectors"]["case_name"] == name
    assert fake_provider._mdb.calls == []


def test_concurrent_force_rejection_is_not_retried_with_fewer_ids(fake_provider):
    fake_provider._odb.get_concurrent_force = Mock(side_effect=RuntimeError("Native concurrent result missing"))
    with pytest.raises(ToolError, match="Native concurrent result missing"):
        _fns(fake_provider)["get_special_results"](kind="concurrent_force", ids=[9, 999], case_name="SM:诊断_Fx最大")
    fake_provider._odb.get_concurrent_force.assert_called_once_with([9, 999], "SM:诊断_Fx最大")
    assert fake_provider._mdb.calls == []


@pytest.mark.parametrize("kind,method", [
    ("elastic_link_force", "get_elastic_link_force"),
    ("constraint_equation_force", "get_constrain_equation_force"),
])
@pytest.mark.parametrize("stage,component,increment,envelope,name", [
    (2, 2, 2, 0, ""), (2, 3, 1, 0, ""),
    (0, 1, 1, 2, ""), (-1, 1, 1, 0, "ST:运营:边界"),
])
def test_boundary_force_rejection_preserves_every_id_without_retry(
    fake_provider, kind, method, stage, component, increment, envelope, name,
):
    query = Mock(side_effect=RuntimeError("Native boundary result incomplete"))
    setattr(fake_provider._odb, method, query)
    with pytest.raises(ToolError, match="Native boundary result incomplete"):
        _fns(fake_provider)["get_special_results"](
            kind=kind, ids=[7, 99999], stage_id=stage, result_kind=component,
            increment_type=increment, envelop_type=envelope, case_name=name,
        )
    query.assert_called_once_with([7, 99999], component, stage, envelope, increment, name)
    assert fake_provider._mdb.calls == []


# ── qtmodel 2.8 概览接口（mdb_model_overview / get_structure_group_summaries）──


def test_overview_kinds_pass_through_provider(fake_provider, monkeypatch):
    """概览 kind 原样透传：返回结构由桥通 C# 端定义，工具层不做字段映射。"""
    seen = []
    monkeypatch.setattr(
        fake_provider, "get_model_overview",
        lambda kind: seen.append(kind) or {"node_count": 3, "phase": "preprocessing"},
    )
    fns = _fns(fake_provider)
    text = tool_text(fns["get_model_data"](kind="summary"))
    assert seen == ["summary"]
    assert "node_count" in text and "preprocessing" in text


def test_missing_overview_is_reported_as_unavailable(fake_provider, monkeypatch):
    """Missing SDK methods must not be presented as empty model data."""
    monkeypatch.setattr(fake_provider, "_model_query_method", lambda name: None)
    fns = _fns(fake_provider)
    with pytest.raises(ToolError, match="has no model query"):
        fns["get_model_data"](kind="analysis_context")


def test_provider_overview_maps_kind_to_qtmodel_method(fake_provider):
    """provider 把每个 kind 落到新版 mdb 查询；未知 kind 拒绝。"""
    for kind, method in (
        ("summary", "get_model_summary"),
        ("analysis_context", "get_analysis_context"),
        ("project_metadata", "get_project_metadata"),
        ("check_context", "get_code_check_context"),
        ("structure_group_summaries", "get_structure_group_summaries"),
    ):
        def overview(*args, _method=method, **kwargs):
            fake_provider._mdb.calls.append((_method, args, kwargs))
            return {"model_opened": True}
        setattr(fake_provider._mdb, method, overview)
        fake_provider.get_model_overview(kind)
        assert fake_provider._mdb.last(method) is not None
    with pytest.raises(ValueError):
        fake_provider.get_model_overview("bogus")
