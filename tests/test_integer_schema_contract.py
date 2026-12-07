"""Published integer bounds must agree with validation of native numeric rows."""

import asyncio
import json
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from qiao_mcp.domain_server import DomainMCPServer
from qiao_mcp.tools.catalog import register_tool_catalog


def _cases():
    calls = json.loads((Path(__file__).parent / "fixtures/check_snapshots.json").read_text(encoding="utf-8"))["calls"]
    stirrup = deepcopy(next(row["kwargs"] for row in calls if row["method"] == "set_check_stirrup"))
    stirrup["definition"].update(LoopsNumber=3, CoreDiameter=.5)
    section = next(row["kwargs"] for row in calls if row["method"] == "set_section_reinforcement")
    vehicle = {"request": {
        "action": "add", "standard": "EN1991", "name": "native bounds",
        "vehicle_type": 5, "definition_mode": 2, "parameters": {}, "load_items": [],
        "consider_point_load": False, "consider_displacement_bias": False,
    }}
    return [
        ("set_check_stirrup_snapshot", stirrup, ("original_id",), 1, 2147483647),
        ("set_check_stirrup_snapshot", stirrup, ("definition", "LimbsNumber"), 0, 2147483647),
        ("set_check_stirrup_snapshot", stirrup, ("definition", "StirrupType"), 0, 1),
        ("set_section_reinforcement", section, ("definition", "generation_method"), 0, 2),
        ("set_section_reinforcement", section, ("definition", "outer_type"), 0, 1),
        ("set_section_reinforcement", section, ("definition", "outer", 0, 1), 1, 2147483647),
        ("set_section_reinforcement", section, ("definition", "outer", 0, 3), 0, 2147483647),
        ("set_element_stirrups", {"request": {"shear": [[1, 0, 0, 0, 0]]}}, ("request", "shear", 0, 0), 1, 2147483647),
        ("set_element_stirrups", {"request": {"shear": [[1, 0, 0, 0, 0]]}}, ("request", "shear", 0, 1), 0, 2147483647),
        ("manage_check_material", {"request": {"action": "reset", "index": 1}}, ("request", "index"), 1, 2147483647),
        ("manage_check_case_definition", {"request": {"action": "remove", "family": "concrete", "index": 1}}, ("request", "index"), 1, 2147483647),
        ("set_international_vehicle", vehicle, ("request", "parameters", "load_number"), -2147483648, 2147483647),
        ("set_international_vehicle", vehicle, ("request", "parameters", "hslm_a_kind"), 1, 10),
        ("create_en1991_vehicle", {"request": {"source": "standard", "name": "HSLM bounds"}}, ("request", "hslm_a_kind"), 1, 10),
    ]


@pytest.fixture
def public_server(fake_provider):
    server = DomainMCPServer("integer-schema-contract")
    register_tool_catalog(server, fake_provider)
    return server


@pytest.mark.parametrize("case", _cases(), ids=lambda case: case[0] + ":" + ".".join(map(str, case[2])))
def test_discovery_bounds_match_runtime_including_integer_valued_floats(public_server, case):
    operation, template, path, lower, upper = case
    reply = asyncio.run(public_server.call_tool("get_operation_schema", {"operation": operation}))
    schema = reply.structured_content["inputSchema"]
    validator = Draft202012Validator(schema)
    argument_model = public_server.registered_tools[operation].fn_metadata.arg_model
    values = [
        (lower - 1, False), (lower, True), (upper, True), (upper + 1, False),
        (float(lower), True), (float(upper), True), (lower + .25, False),
        (True, False), (False, False), (str(lower), False),
    ]
    for value, expected in values:
        arguments = deepcopy(template)
        parent = arguments
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = value
        assert validator.is_valid(arguments) is expected, (operation, path, value, "published schema")
        try:
            argument_model.model_validate(arguments)
        except ValueError:
            accepted = False
        else:
            accepted = True
        assert accepted is expected, (operation, path, value, "runtime validation")


def test_numeric_bounds_do_not_publish_pydantic_constraint_names(public_server):
    def visit(value, operation):
        if isinstance(value, dict):
            if value.get("type") in ("integer", "number"):
                assert not {"ge", "gt", "le", "lt"}.intersection(value), (operation, value)
            for child in value.values():
                visit(child, operation)
        elif isinstance(value, list):
            for child in value:
                visit(child, operation)

    for operation, tool in public_server.registered_tools.items():
        visit(tool.parameters, operation)
