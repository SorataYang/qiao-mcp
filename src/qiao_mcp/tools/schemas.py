"""Shared input constraints and structured MCP response schemas."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PositiveInteger = Annotated[int, Field(ge=1)]
ViewPreset = Literal["iso", "front", "side", "top", "right", "back", "bottom"]
ViewAngle = Literal[ViewPreset, "current"]
ViewSelection = Literal[ViewPreset, "custom"]
PlotResultKind = Literal[
    "displacement", "reaction", "beam_force", "beam_stress", "truss_force", "truss_stress",
    "plate_force", "plate_stress", "modal",
]


class ObjectResult(BaseModel):
    """Common structured envelope; backend-owned fields are preserved."""

    model_config = ConfigDict(extra="allow")
    status: str = Field(description="Operation outcome or backend state; execution failures use MCP isError.")


class MessageResult(ObjectResult):
    """Text responses wrapped with a machine-readable status and message."""

    status: Literal["success"] = Field(description="The tool completed without an execution error.")
    message: str = Field(description="Operation summary, diagnostics, or next-step guidance.")


class ConnectionResult(MessageResult):
    connection_status: str = Field(description="Backend connection state, e.g. connected, server_busy, or software_not_running.")
    connected: bool = Field(description="Whether the bridge endpoint was reached.")
    compatible: bool | None = Field(description="Version compatibility reported by the backend, or null if unknown.")
    client: dict[str, Any] = Field(description="Client package version and endpoint diagnostics.")
    server: dict[str, Any] = Field(description="QiaoTong API version and other server-reported metadata.")
    action: str = Field(description="Recommended recovery action; empty when no action is needed.")


class ModelStateResult(ObjectResult):
    connected: bool | None = Field(default=None, description="Whether QiaoTong is connected, when reported.")
    compatible: bool | None = Field(default=None, description="Backend compatibility, when reported.")
    model_state: dict[str, Any] | None = Field(
        default=None,
        description="Backend snapshot: lifecycle, capabilities, result availability, and optional model_instance_id, model_revision, history_revision, and pending_command_count.",
    )
    message: str | None = Field(default=None, description="State explanation or reason state reporting is unavailable.")


class ModelEditReadinessResult(ObjectResult):
    readiness: dict[str, Any] | None = Field(
        default=None,
        description="Unmodified bridge readiness response, including any opaque preparation_token; null when unknown.",
    )
    connection: dict[str, Any] | None = Field(
        default=None,
        description="Connection diagnostic when the readiness query cannot be sent.",
    )
    message: str | None = Field(default=None, description="Diagnostic explanation; success does not itself mean editable.")
    action: str | None = Field(default=None, description="Suggested manual action; no automatic state changes are performed.")


class ModelSummaryResult(MessageResult):
    summary: dict[str, Any] = Field(description="Entity counts and native model summary metadata.")


class CodeExecutionResult(MessageResult):
    stdout: str = Field(default="", description="Captured standard output from the executed code.")
    result: Any = Field(default=None, description="Optional JSON-serializable value assigned to `result` in the script.")
    safe_mode: bool = Field(description="Whether AST static safety checks were enforced for this execution.")
    model_instance_id: str | None = Field(default=None, description="Observed QiaoTong model instance ID bound for this execution.")
    model_revision: str | None = Field(default=None, description="Observed model revision at execution entry.")
