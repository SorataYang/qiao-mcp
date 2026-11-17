"""Validate stage payloads before native parsers can silently discard values."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

StageName = Annotated[str, Field(strict=True, min_length=1, pattern=r"\S")]
StageNewName = Annotated[str, Field(strict=True, pattern=r"^$|\S")]
StageNumber = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
StageInstallation = Annotated[int, Field(strict=True, ge=1, le=4)]
StagePosition = Annotated[int, Field(strict=True, ge=0, le=1)]
StageRelease = Annotated[int, Field(strict=True, ge=1, le=2)]
StageWeight = Annotated[int, Field(strict=True, ge=-1, le=2147483647)]
StageStructureRow = tuple[StageName, StageNumber, StageInstallation, StageWeight]
StagePairRow = tuple[StageName, StagePosition]


def _insertion_index(value: int) -> int:
    if value == 0:
        raise ValueError("index must be -1 to append or a positive one-based position")
    return value


StageInsertionIndex = Annotated[
    int, Field(strict=True, ge=-1, le=2147483647, json_schema_extra={"not": {"const": 0}}),
    AfterValidator(_insertion_index),
]


class _StageDefinitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StageName
    duration: StageNumber = 0
    active_structures: list[StageStructureRow] | None = None
    delete_structures: list[StageName] | None = None
    active_boundaries: list[StagePairRow] | None = None
    delete_boundaries: list[StageName] | None = None
    active_loads: list[StagePairRow] | None = None
    delete_loads: list[StagePairRow] | None = None
    temp_loads: list[StageName] | None = None
    tendon_cancel_loss: StageNumber = 0
    constraint_cancel_type: StageRelease = 2
    sub_steps: list[StageNumber] | None = None


class StageAddInput(_StageDefinitionInput):
    index: StageInsertionIndex = -1


class StageUpdateInput(_StageDefinitionInput):
    new_name: StageNewName = ""


def validate_stage_input(method: str, arguments: dict) -> None:
    """Validate without injecting defaults or changing replacement semantics."""
    if method == "add_construction_stage":
        StageAddInput.model_validate(arguments)
    elif method == "update_construction_stage":
        StageUpdateInput.model_validate(arguments)
