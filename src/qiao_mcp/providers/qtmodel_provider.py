"""
QTModel Provider — minimal adapter for 桥通 (QiaoTong) bridge analysis software.

Wraps the `qtmodel` Python API (`mdb` / `odb` / `cdb`) for connection diagnostics,
lifecycle and instance guards, headless session routing, lightweight model
summary/resource reads, visual captures, and controlled code execution.
"""

from __future__ import annotations

import ast
import base64
import inspect
import json
import time
from collections.abc import Callable, Mapping
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from qiao_mcp.headless import HeadlessConfig, HeadlessSessionManager
from qiao_mcp.providers import BridgeProvider


class QtModelProvider(BridgeProvider):
    """Minimal provider for QiaoTong bridge analysis software via `qtmodel`."""

    # 连通性探测结果的缓存时长（秒）
    _PROBE_TTL = 3.0

    # 类级默认值：便于单测通过 __new__ 注入假 mdb/odb/cdb
    _probe_cache: dict[str, Any] | None = None
    _probe_at: float = 0.0
    _headless: HeadlessSessionManager | None = None
    _bound_model_instance: ContextVar[str | None] = ContextVar(
        "qiao_mcp_bound_model_instance", default=None,
    )
    _checking_snapshot: ContextVar[tuple[int, dict[str, Any]] | None] = ContextVar(
        "qiao_mcp_checking_snapshot", default=None,
    )
    _operation_snapshot: ContextVar[tuple[int, dict[str, Any]] | None] = ContextVar(
        "qiao_mcp_operation_snapshot", default=None,
    )

    def __init__(
        self,
        *,
        headless: HeadlessConfig | HeadlessSessionManager | bool | None = None,
    ):
        """Initialize the qtmodel provider without eager network probing."""
        self._mdb: Any = None
        self._odb: Any = None
        self._cdb: Any = None
        self._available = False
        self._unavailable_reason = ""
        self._probe_cache: dict[str, Any] | None = None
        self._probe_at = 0.0
        self._headless: HeadlessSessionManager | None = None
        if isinstance(headless, HeadlessSessionManager):
            self._headless = headless
        elif isinstance(headless, HeadlessConfig):
            self._headless = HeadlessSessionManager(headless)
        elif headless is True:
            self._headless = HeadlessSessionManager(HeadlessConfig())
        elif headless is None:
            config = HeadlessConfig.from_env()
            if config is not None:
                self._headless = HeadlessSessionManager(config)
        self._try_import()

    # ── Headless Session Routing ───────────────────────────────────────

    @property
    def is_headless(self) -> bool:
        """Whether this provider routes backend calls to a managed headless session."""
        return self._headless is not None

    def configure_headless(self, config: HeadlessConfig | HeadlessSessionManager) -> None:
        """Configure headless mode before any session has started (e.g. from CLI args)."""
        if self._headless is not None:
            self._headless.close()
        self._headless = (
            config
            if isinstance(config, HeadlessSessionManager)
            else HeadlessSessionManager(config)
        )
        self._probe_cache = None
        self._probe_at = 0.0

    def run_in_session(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Route work to its owner thread. Local-only operations need no running process."""
        manager = self._headless
        if manager is None:
            return fn(*args, **kwargs)
        return manager.run(fn, *args, **kwargs)

    async def run_in_session_async(
        self, fn: Callable[..., Any], *args: Any, **kwargs: Any,
    ) -> Any:
        """Run fn on the headless session thread from async code without copying ContextVars."""
        manager = self._headless
        if manager is None:
            return fn(*args, **kwargs)
        return await manager.run_async(fn, *args, **kwargs)

    def close(self) -> None:
        """Release any managed headless QiaoTong process."""
        manager = self._headless
        if manager is not None:
            manager.close()
            self._probe_cache = None

    def _ensure_headless_ready(self) -> None:
        manager = self._headless
        if manager is not None:
            manager.require_session_on_worker()

    # ── Import & Connection Diagnostics ────────────────────────────────

    def _try_import(self) -> None:
        """Import qtmodel and bind mdb/odb/cdb without issuing HTTP requests."""
        try:
            import qtmodel
            self._mdb = qtmodel.mdb
            self._odb = qtmodel.odb
            self._cdb = qtmodel.cdb
            self._available = True
        except ImportError as exc:
            self._available = False
            if exc.name == "qtmodel":
                self._unavailable_reason = (
                    "qtmodel package not found. Run: uv add qtmodel "
                    "(qtmodel 包未安装，请运行: uv add qtmodel)"
                )
            else:
                self._unavailable_reason = (
                    f"qtmodel import failed ({type(exc).__name__}: {exc}). "
                    "Install a complete qtmodel release and its dependencies. "
                    "(qtmodel 导入失败，请安装完整发行版并检查缺失的模块或依赖)"
                )
        except Exception as e:
            if self.is_headless:
                self._available = False
                self._unavailable_reason = f"Headless qtmodel import failed ({type(e).__name__}: {e})."
                return
            self._available = False
            detail = self._handshake_detail()
            self._unavailable_reason = detail or (
                f"qtmodel imported but connection failed ({type(e).__name__}: {e}). "
                "Please ensure QiaoTong software is running. "
                "(qtmodel 已安装，但连接失败，请确保桥通软件已启动)"
            )

    @staticmethod
    def _handshake_detail() -> str:
        """Return a precise reason from qtmodel's version handshake, or "" if unavailable."""
        try:
            from qtmodel.core.qt_server import QtServer

            probe = getattr(QtServer, "get_connection_status", None)
            if probe is None:
                return ""
            status = probe()
        except Exception:
            return ""
        if not isinstance(status, dict) or status.get("status") == "connected":
            return ""
        message = str(status.get("message", "")).strip()
        action = str(status.get("action", "")).strip()
        return " ".join(p for p in (message, action) if p)

    def get_connection_status(self) -> dict[str, Any]:
        """Probe QiaoTong and return an actionable, structured connection status."""
        try:
            from qtmodel.core.qt_server import QtServer
        except ImportError:
            return {
                "status": "qtmodel_not_installed",
                "connected": False,
                "compatible": None,
                "message": "qtmodel 包未安装。",
                "action": "运行 uv add qtmodel 或重装 qiao-mcp。",
            }

        probe = getattr(QtServer, "get_connection_status", None)
        if not callable(probe):
            if self.is_headless:
                return self._unsupported_headless_probe("get_connection_status")
            return {
                "status": "unknown",
                "connected": self._available,
                "compatible": None,
                "message": (
                    f"当前 qtmodel {self.version} 不提供连接状态查询"
                    "（2.6 起可用）。"
                ),
                "action": self._unavailable_reason or "无需处理。",
                "client": {"qtmodel_version": self.version},
            }

        def _query() -> dict[str, Any]:
            if self._headless is not None:
                try:
                    self._headless.ensure_session()
                except Exception as e:
                    return {
                        "status": "headless_start_failed",
                        "connected": False,
                        "compatible": None,
                        "message": f"无界面桥通会话不可用（{type(e).__name__}: {e}）。",
                        "action": (
                            "确认 QIAOTONG_HEADLESS_EXE 指向支持 --no-gui 的配套 Qiaotong.exe，"
                            "且本机已完成桥通授权验证。"
                        ),
                        "client": {
                            "qtmodel_version": self.version,
                            "headless": self._headless.diagnostics(),
                        },
                    }
            try:
                result = self._retry_disconnected_probe(probe)
            except Exception as e:
                return {
                    "status": "probe_failed",
                    "connected": False,
                    "compatible": None,
                    "message": f"探测桥通服务失败（{type(e).__name__}: {e}）。",
                    "action": (
                        "确认无界面桥通进程正常运行。"
                        if self._headless is not None
                        else "确认桥通软件已启动，并检查 QIAOTONG_HTTP_URL 是否指向正确端口。"
                    ),
                    "client": {
                        "qtmodel_version": self.version,
                        **(
                            {"headless": self._headless.diagnostics()}
                            if self._headless is not None
                            else {}
                        ),
                    },
                }
            if self._headless is not None and isinstance(result, dict):
                client = dict(result.get("client") or {})
                client["headless"] = self._headless.diagnostics()
                result = {**result, "client": client}
            return result

        return self.run_in_session(_query)

    @staticmethod
    def _retry_disconnected_probe(probe: Callable[[], Any]) -> Any:
        """Re-read a missing connection once; never reuse stale state or replay a write."""
        result = probe()
        if (
            isinstance(result, dict)
            and result.get("status") == "software_not_running"
            and result.get("connected") is False
        ):
            time.sleep(0.1)
            return probe()
        return result

    @staticmethod
    def _unsupported_headless_probe(method: str) -> dict[str, Any]:
        return {
            "status": "headless_sdk_unsupported",
            "connected": False,
            "compatible": None,
            "message": f"HEADLESS_SDK_UNSUPPORTED: 当前 qtmodel 缺少 {method}，无法确认无界面会话。",
            "action": "请安装支持无界面模式的 qtmodel 和配套桥通。",
        }

    # ── Model State, Edit Readiness & Instance Guard ───────────────────

    def get_model_state(self) -> dict[str, Any]:
        """Return the bridge-owned lifecycle and operation-capability snapshot."""
        try:
            from qtmodel.core.qt_server import QtServer
        except ImportError:
            return {
                "status": "qtmodel_not_installed",
                "connected": False,
                "compatible": None,
                "message": "qtmodel 包未安装。",
                "action": "运行 uv add qtmodel 或重装 qiao-mcp。",
            }

        probe = getattr(QtServer, "get_model_state", None)
        if not callable(probe):
            if self.is_headless:
                return self._unsupported_headless_probe("get_model_state")
            return {
                "status": "guard_unavailable",
                "connected": self._available,
                "compatible": None,
                "message": (
                    f"当前安装的 qtmodel {self.version} 不提供模型状态查询 API，"
                    "已跳过状态守卫。"
                ),
                "action": (
                    "如需状态感知保护，请安装带 get_model_state 的 qtmodel 构建"
                    "（2.9.0 起的 PyPI 正式发布）并同步升级桥通。"
                ),
            }

        def _query_state() -> dict[str, Any]:
            try:
                self._ensure_headless_ready()
                result = self._retry_disconnected_probe(probe)
                return result if isinstance(result, dict) else {
                    "status": "state_unknown",
                    "message": "qtmodel 返回了无效的模型状态。",
                    "action": "请升级 qtmodel 和桥通软件。",
                }
            except Exception as e:
                return {
                    "status": "probe_failed",
                    "connected": False,
                    "compatible": None,
                    "message": f"探测模型状态失败（{type(e).__name__}: {e}）。",
                    "action": (
                        "确认无界面桥通会话已就绪并检查 QIAOTONG_HEADLESS_EXE 配置。"
                        if self._headless is not None
                        else "确认桥通软件已启动并重试。"
                    ),
                }

        return self.run_in_session(_query_state)

    def get_model_edit_readiness(self) -> dict[str, Any]:
        """Read edit preparation diagnostics without requiring edit permission."""
        method = getattr(self._mdb, "get_model_edit_readiness", None)
        if not callable(method):
            return {
                "status": "api_unavailable",
                "message": "当前 qtmodel 不提供 get_model_edit_readiness，无法判断编辑就绪状态。",
                "action": "请安装支持该 API 的 qtmodel；不要据此尝试修改模型。",
            }
        connection = self.get_connection_status()
        server = connection.get("server") or {}
        if connection.get("status") == "server_busy" or server.get("ui_busy") is True:
            return {
                "status": "server_busy" if not connection.get("connected") else "ui_busy",
                "connection": connection,
                "message": connection.get("message"),
                "action": connection.get("action"),
            }
        if connection.get("status") == "probe_failed":
            return {
                "status": "probe_failed",
                "connection": connection,
                "message": "连接探测失败，编辑就绪状态未知。",
            }
        if connection.get("connected") is not True or connection.get("compatible") is False:
            return {
                "status": "not_connected",
                "connection": connection,
                "message": "桥通连接不可用，编辑就绪状态未知。",
            }
        try:
            result = self._parse(self.run_in_session(method))
        except NotImplementedError as e:
            return {
                "status": "server_unsupported",
                "message": str(e),
                "action": "请升级桥通以支持编辑就绪诊断。",
            }
        except Exception as e:
            return {
                "status": "probe_failed",
                "message": f"编辑就绪探测失败（{type(e).__name__}: {e}）。",
            }
        if not isinstance(result, dict) or not result:
            return {
                "status": "state_unknown",
                "message": "桥通未返回有效编辑就绪数据，服务端可能不支持该接口；不能认定可编辑。",
                "action": "请检查桥通版本；不要自动切换阶段或删除结果。",
            }
        return {"status": "success", "readiness": result}

    def ensure_operation_allowed(self, operation: str) -> None:
        """Fail closed when the current bridge state rejects an MCP operation."""
        if operation == "connection":
            return

        checking = self._checking_snapshot.get()
        result = checking[1] if checking is not None and checking[0] == id(self) else self.get_model_state()
        if result.get("status") == "guard_unavailable":
            if self.is_headless:
                raise RuntimeError(self._unsupported_headless_probe("get_model_state")["message"])
            return

        state = result.get("model_state")
        if not isinstance(state, dict):
            message = str(result.get("message") or "桥通未提供模型状态快照。").strip()
            action = str(result.get("action") or "请先调用 get_model_status。").strip()
            raise RuntimeError(f"模型状态不可用：{message} {action}".strip())

        if operation == "lifecycle":
            if state.get("is_solving") is not False:
                raise RuntimeError(
                    "桥通当前正在求解，不能初始化模型或打开模型文件。"
                    "或当前求解状态未知，请等待求解结束并刷新状态后重试。"
                )
            return

        capability_by_operation = {
            "model_read": "read_model",
            "model_write": "modify_model",
            "stage_write": "modify_stage_data",
            "result_read": "query_results",
            "check_read": "check_model",
            "check_write": "check_model",
            "check_run": "run_check",
            "analysis_run": "run_analysis",
            "view": "view_model",
        }
        capability = capability_by_operation.get(operation)
        if capability is None:
            raise RuntimeError(f"未知的模型操作类型：{operation}")

        capabilities = state.get("capabilities")
        if isinstance(capabilities, dict) and capabilities.get(capability) is True:
            if operation != "check_write" or "modify_check_data" not in capabilities:
                return
            capability = "modify_check_data"
            if capabilities[capability] is True:
                return

        raise RuntimeError(
            "桥通当前状态不允许该操作："
            f"operation={operation}, capability={capability}, "
            f"model_opened={state.get('model_opened')}, "
            f"phase={state.get('phase')}, stage_name={state.get('stage_name')}, "
            f"is_base_stage={state.get('is_base_stage')}, "
            f"is_solving={state.get('is_solving')}, "
            f"has_result_data={state.get('has_result_data')}。"
            "请先调用 get_model_status，并由用户在桥通中切换到满足条件的状态。"
        )

    @contextmanager
    def operation_context(
        self, operation: str, *, guard_revision: bool = False, bind_model: bool = True,
    ):
        """Keep supported operations bound to the model instance checked at tool entry."""
        snapshot = self.get_model_state() if operation != "connection" else None
        snapshot_token = self._checking_snapshot.set((id(self), snapshot) if snapshot is not None else None)
        try:
            self.ensure_operation_allowed(operation)
        finally:
            self._checking_snapshot.reset(snapshot_token)
        state = snapshot.get("model_state") if snapshot is not None else None
        with ExitStack() as stack:
            if bind_model and snapshot is not None and isinstance(state, dict) and operation in {
                "model_write", "stage_write", "check_write", "check_run", "analysis_run", "view",
            }:
                from qtmodel.core.qt_server import QtServer

                server = snapshot.get("server")
                server = server if isinstance(server, dict) else {}
                instance_guard = server.get("model_instance_guard", snapshot.get("model_instance_guard"))
                bind_instance = getattr(QtServer, "require_model_instance", None)
                if instance_guard not in (None, 0) and callable(bind_instance):
                    if type(instance_guard) is not int or instance_guard != 1:
                        raise RuntimeError("MODEL_IDENTITY_UNAVAILABLE: 桥通的模型实例保护协议无效，请更新并重启桥通。")
                    instance = state.get("model_instance_id")
                    if not isinstance(instance, str) or not instance.strip() or len(instance) > 128:
                        raise RuntimeError("MODEL_IDENTITY_UNAVAILABLE: 桥通未返回有效的 model_instance_id，请重新检查模型状态。")
                    bound = self._bound_model_instance.get()
                    if bound is not None and bound != instance:
                        raise RuntimeError("MODEL_INSTANCE_MISMATCH: 工程在本次操作期间已切换，请检查当前工程，勿重复写入。")
                    if bound is None:
                        instance_token = self._bound_model_instance.set(instance)
                        stack.callback(self._bound_model_instance.reset, instance_token)
                        stack.enter_context(bind_instance(instance))

                revision_schema = server.get("model_revision_schema", snapshot.get("model_revision_schema"))
                bind_revision = getattr(QtServer, "require_model_revision", None)
                if guard_revision and revision_schema not in (None, 0) and callable(bind_revision):
                    if (
                        type(revision_schema) is not int or revision_schema != 1
                        or any(
                            not isinstance(state.get(key), str) or not state[key].strip()
                            for key in ("model_revision", "history_revision")
                        )
                        or type(state.get("pending_command_count")) is not int
                        or state["pending_command_count"] < 0
                        or ("model_revision_uncertain" in state and type(state["model_revision_uncertain"]) is not bool)
                    ):
                        raise RuntimeError("MODEL_REVISION_UNAVAILABLE: 桥通未返回有效的模型与命令历史修订号，无法执行撤销。")
                    if state.get("model_revision_uncertain") is True or state["pending_command_count"]:
                        raise RuntimeError("MODEL_REVISION_UNCERTAIN: 存在待提交或状态不确定的修改，请先在桥通中核对，勿自动撤销。")
                    stack.enter_context(bind_revision(state["model_revision"], state["history_revision"]))
            token = self._operation_snapshot.set((id(self), snapshot) if snapshot is not None else None)
            try:
                yield
            finally:
                self._operation_snapshot.reset(token)

    def get_result_observation(self) -> dict[str, Any]:
        """State observed at tool entry, not proof of numerical result freshness."""
        bound = self._operation_snapshot.get()
        state = bound[1].get("model_state", {}) if bound and bound[0] == id(self) else {}
        return {
            "observed_model_instance_id": state.get("model_instance_id"),
            "observed_model_revision": state.get("model_revision"),
        }

    # ── Identity & Availability ────────────────────────────────────────

    @property
    def name(self) -> str:
        return "qtmodel"

    @property
    def version(self) -> str:
        try:
            import qtmodel
            return getattr(qtmodel, "__version__", "unknown")
        except ImportError:
            return "not installed"

    def _probe_connection(self, force: bool = False) -> dict[str, Any] | None:
        """Probe QiaoTong's HTTP service, caching the result for _PROBE_TTL seconds."""
        now = time.monotonic()
        cache = self._probe_cache
        if not force and cache is not None and now - self._probe_at < self._PROBE_TTL:
            return cache
        try:
            from qtmodel.core.qt_server import QtServer

            probe = getattr(QtServer, "get_connection_status", None)
            if probe is None:
                return None

            def _do_probe() -> Any:
                self._ensure_headless_ready()
                return probe()

            status = self.run_in_session(_do_probe)
        except Exception:
            return None
        if not isinstance(status, dict):
            return None
        self._probe_cache = status
        self._probe_at = now
        return status

    def is_available(self) -> bool:
        """Report whether the backend is usable right now."""
        if not self._available:
            return False
        status = self._probe_connection()
        if status is None:
            return not self.is_headless
        usable = bool(status.get("connected")) and status.get("compatible") is not False
        if not usable:
            detail = " ".join(
                p
                for p in (
                    str(status.get("message", "")).strip(),
                    str(status.get("action", "")).strip(),
                )
                if p
            )
            if detail:
                self._unavailable_reason = detail
        return usable

    def get_software_name(self) -> str:
        return "QiaoTong (桥通)"

    def get_llm_instructions(self) -> str:
        return """
        ### QiaoTong (桥通) Core Conventions
        - Always inspect `check_qiaotong_connection` and `get_model_status` before modifying a model.
          If editing is blocked, call `get_model_edit_readiness` and report the reason to the user;
          never switch stages or clear results silently to bypass a block.
        - Self-weight in QiaoTong is computed automatically from geometry, material density, and gravity
          via construction stage self-weight activation (`weight_stage_id`); do NOT model self-weight
          as a separate dead-load case or manual distributed load.
        - Commit batched `mdb` edits with `mdb.update_model()` once after a logical group of mutations.
        - After modeling or analysis changes, use `save_model_screenshot` / `plot_analysis_result`
          to visually verify geometry, boundary conditions, and contours.
        """ + (
            """
        ### Headless Mode (无界面模式)
        This server manages a dedicated headless QiaoTong process (`--no-gui`).
        - Never overwrite an existing `.bfmd`: save to a new path before solving.
        - Keep `show_view=False` when calling analysis routines in headless mode.
        - Desktop-only view/screenshot/GUI commands return `HEADLESS_UNSUPPORTED`.
        """
            if self.is_headless
            else ""
        )

    # ── Internal Helpers ───────────────────────────────────────────────

    def _require_imported(self) -> None:
        if not self._available:
            raise RuntimeError(f"qtmodel provider unavailable: {self._unavailable_reason}")

    def _require_available(self) -> None:
        self._require_imported()
        self._ensure_headless_ready()

    def _resolve_api_object(self, api_object: str):
        mapping = {"mdb": self._mdb, "odb": self._odb, "cdb": self._cdb}
        if api_object not in mapping:
            raise ValueError(f"Unknown api_object '{api_object}'. Must be one of: mdb, odb, cdb")
        return mapping[api_object]

    def get_execution_namespace(self) -> dict[str, Any]:
        """Return pre-injected `qtmodel` handles for `execute_qtmodel_code`."""
        self._require_available()
        namespace: dict[str, Any] = {
            "mdb": self._mdb,
            "odb": self._odb,
            "cdb": self._cdb,
        }
        try:
            import qtmodel
            namespace["qtmodel"] = qtmodel
        except ImportError:
            pass
        return namespace

    def _validated_method(self, api_object: str, method: str, kwargs: dict[str, Any]):
        """Resolve an explicit capability and bind every argument before calling."""
        self._require_available()
        fn = getattr(self._resolve_api_object(api_object), method, None)
        if not callable(fn):
            raise ValueError(
                f"Installed qtmodel does not support {api_object}.{method} "
                "(当前 qtmodel 缺少该接口，请安装支持此功能的版本)"
            )
        try:
            inspect.signature(fn).bind(**kwargs)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Installed qtmodel does not support these {api_object}.{method} arguments "
                f"(当前接口参数不兼容，尚未执行): {exc}"
            ) from exc
        return fn

    @staticmethod
    def _parse(result: Any) -> Any:
        """Parse qtmodel strings and normalize typed query objects recursively."""
        if isinstance(result, str):
            cleaned = result.strip()
            if not cleaned:
                return cleaned
            try:
                result = json.loads(cleaned)
            except ValueError:
                try:
                    result = ast.literal_eval(cleaned)
                except (ValueError, SyntaxError):
                    return result
        return QtModelProvider._normalize_result(result)

    @staticmethod
    def _normalize_result(result: Any) -> Any:
        to_dict = getattr(result, "to_dict", None)
        if callable(to_dict):
            result = to_dict()
        elif not isinstance(result, (Mapping, type)) and hasattr(result, "__dict__"):
            fields = {key: value for key, value in vars(result).items() if not key.startswith("_")}
            if fields:
                result = fields
        if isinstance(result, Mapping):
            return {key: QtModelProvider._normalize_result(value) for key, value in result.items()}
        if isinstance(result, (list, tuple)):
            return [QtModelProvider._normalize_result(item) for item in result]
        return result

    @staticmethod
    def _to_dicts(result: Any) -> list[dict]:
        result = QtModelProvider._normalize_result(result)
        if isinstance(result, dict):
            return [result]
        return result if isinstance(result, list) else []

    def _model_query_method(self, fn_name: str):
        mdb_name = "get_model_section_shape" if fn_name == "get_section_shape" else fn_name
        method = getattr(self._mdb, mdb_name, None)
        return method if callable(method) else getattr(self._odb, fn_name, None)

    def _query_model(self, fn_name: str, *args: Any, **kwargs: Any) -> Any:
        method = self._model_query_method(fn_name)
        if not callable(method):
            raise AttributeError(f"qtmodel has no model query '{fn_name}'")
        return self._parse(method(*args, **kwargs))

    def _first_model_query(self, *methods: str) -> Any:
        for method in methods:
            if callable(self._model_query_method(method)):
                return self._query_model(method)
        raise AttributeError(f"qtmodel has none of these model queries: {', '.join(methods)}")

    @staticmethod
    def _query_list(result: Any, method: str) -> list:
        if not isinstance(result, list):
            raise RuntimeError(f"{method} returned no valid list (查询未返回有效列表，不能视为空模型)")
        return result

    @staticmethod
    def _count(result: Any) -> int:
        if isinstance(result, (list, dict)):
            return len(result)
        raise RuntimeError("Cannot count an unavailable query result (无法对失败的查询计数)")

    # ── Model Summary & Read-Only Resources ────────────────────────────

    def _read_project_metadata(self) -> dict[str, Any] | None:
        """Best-effort read of native project metadata without breaking older SDKs."""
        method = self._model_query_method("get_project_metadata")
        if not callable(method):
            return None
        try:
            meta = self._parse(method())
            return meta if isinstance(meta, dict) and meta else None
        except Exception:
            return None

    def get_model_summary(self) -> dict[str, Any]:
        self._require_available()
        metadata = self._read_project_metadata()
        if callable(self._model_query_method("get_model_summary")):
            native = self._query_model("get_model_summary")
            if not isinstance(native, dict) or native.get("error") or native.get("has_project") is False:
                raise RuntimeError("get_model_summary returned no valid model summary")
            names = {
                "node_count": "nodes",
                "element_count": "elements",
                "material_count": "materials",
                "section_count": "sections",
                "stage_count": "construction_stages",
                "load_case_count": "load_cases",
                "structure_group_count": "structure_groups",
                "boundary_group_count": "boundary_groups",
            }
            counts = native.get("counts", {})
            if not isinstance(counts, dict):
                raise RuntimeError("get_model_summary returned invalid counts")
            normalized = {}
            for field, key in names.items():
                value = counts.get(key, native.get(field))
                if type(value) is not int or value < 0:
                    raise RuntimeError(f"get_model_summary missing/invalid count: {key}")
                normalized[field] = value
            result = {**native, **normalized, "summary_source": "native"}
            if metadata is not None:
                result["project_metadata"] = metadata
            return result
        result = {
            "summary_source": "legacy_collections",
            "node_count": self._count(self.get_node_data()),
            "element_count": self._count(self.get_element_data()),
            "material_count": self._count(self.get_material_data()),
            "section_count": self._count(self.get_section_names()),
            "stage_count": self._count(self.get_stage_names()),
            "load_case_count": self._count(self.get_load_case_names()),
            "structure_group_count": self._count(self.get_structure_group_names()),
            "boundary_group_count": self._count(self._query_model("get_boundary_group_names")),
        }
        if metadata is not None:
            result["project_metadata"] = metadata
        return result

    def get_node_data(self, ids: Any = None) -> list[dict]:
        self._require_available()
        result = self._query_model("get_node_data", ids=ids)
        if not isinstance(result, (dict, list)):
            raise RuntimeError("get_node_data returned no valid node records (节点查询无有效返回)")
        return self._to_dicts(result)

    def get_element_data(self, ids: Any = None) -> list[dict]:
        self._require_available()
        result = self._query_model("get_element_data", ids=ids)
        if not isinstance(result, (dict, list)):
            raise RuntimeError("get_element_data returned no valid element records (单元查询无有效返回)")
        return self._to_dicts(result)

    def get_material_data(self) -> list[dict]:
        self._require_available()
        result = self._query_model("get_material_data")
        return self._query_list(result, "get_material_data")

    def get_section_names(self) -> dict[str, str] | list:
        self._require_available()
        result = self._first_model_query("get_section_names", "get_section_ids", "get_all_section_data")
        if isinstance(result, dict):
            if any(not isinstance(value, str) for value in result.values()):
                raise RuntimeError("Section names must be an ID-to-name mapping (截面名称映射无效)")
            return {str(key): value for key, value in result.items()}
        if isinstance(result, list):
            for row in result:
                if isinstance(row, dict):
                    values = [row.get(key) for key in ("id", "index", "sec_id", "section_id")]
                    if not any(type(value) is int and value > 0 for value in values) or not isinstance(row.get("name"), str):
                        raise RuntimeError("Section record is missing its actual ID/name (截面记录缺少实际编号或名称)")
                elif not ((type(row) is int and row > 0) or (isinstance(row, str) and row.isdecimal() and int(row) > 0)):
                    raise RuntimeError("Section list is missing actual IDs (截面列表缺少实际编号)")
            return result
        raise RuntimeError("Cannot read section names (无法读取截面名称)")

    def get_boundary_data(self) -> dict[str, list[dict]]:
        self._require_available()
        methods = {
            "general_supports": "get_general_support_data",
            "elastic_links": "get_elastic_link_data",
            "elastic_supports": "get_elastic_support_data",
            "master_slave_links": "get_master_slave_link_data",
            "beam_constraints": "get_beam_constraint_data",
        }
        return {
            kind: self._query_list(self._query_model(method), method)
            for kind, method in methods.items()
        }

    def get_load_case_names(self) -> list[str]:
        self._require_available()
        result = self._first_model_query("get_load_case_names", "get_case_names")
        return self._query_list(result, "get_load_case_names")

    def get_stage_names(self) -> list[str]:
        self._require_available()
        result = self._first_model_query("get_stage_names", "get_stage_name")
        return self._query_list(result, "get_stage_names")

    def get_structure_group_names(self) -> list[str]:
        self._require_available()
        result = self._query_model("get_structure_group_names")
        return self._query_list(result, "get_structure_group_names")

    # ── Visualization & Captures ───────────────────────────────────────

    def set_view_direction(self, **kwargs: Any) -> None:
        self._require_available()
        self._odb.set_view_direction(**kwargs)

    def save_model_image(self, file_path: str) -> str:
        self._require_available()
        return self._save_png_result(self._odb.save_png(file_path=""), file_path)

    @staticmethod
    def _save_png_result(result: Any, file_path: str) -> str:
        if not isinstance(result, str):
            raise ValueError("QiaoTong did not return PNG Base64 (桥通未返回图片内容)")
        encoded = result.strip().removeprefix("data:image/png;base64,")
        try:
            data = base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise ValueError("QiaoTong returned invalid PNG Base64 (图片内容不是有效Base64)") from exc
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("QiaoTong did not return a PNG image (返回内容不是PNG图片)")
        path = Path(file_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def plot_result(self, result_type: str, file_path: str, **kwargs: Any) -> str:
        self._require_available()
        plot_methods = {
            "displacement": "plot_displacement_result",
            "reaction": "plot_reaction_result",
            "beam_force": "plot_beam_element_force",
            "beam_stress": "plot_beam_element_stress",
            "truss_force": "plot_truss_element_force",
            "truss_stress": "plot_truss_element_stress",
            "plate_force": "plot_plate_element_force",
            "plate_stress": "plot_plate_element_stress",
            "modal": "plot_modal_result",
        }
        method_name = plot_methods.get(result_type)
        if method_name is None:
            raise ValueError(
                f"Unknown result_type '{result_type}'. "
                f"Available types: {list(plot_methods.keys())}"
            )
        stage_id = kwargs.pop("stage_id", -1)
        case_name = kwargs.pop("case_name", "")
        component = kwargs.pop("component", "")
        mode = kwargs.pop("mode", 1)
        mode_kind = kwargs.pop("mode_kind", 1)
        if result_type == "modal":
            if stage_id != -1 or case_name or component not in (None, ""):
                raise ValueError("Modal plots use mode/mode_kind, not stage_id/case_name/component")
            kwargs.update(mode=mode, mode_kind=mode_kind)
        else:
            if mode != 1 or mode_kind != 1:
                raise ValueError("mode/mode_kind apply only to modal plots")
            kwargs["stage_id"] = stage_id
            if case_name:
                kwargs["case_name"] = case_name
            if component not in (None, ""):
                components = {
                    "displacement": {
                        "dx": 1, "dy": 2, "dz": 3, "ux": 1, "uy": 2, "uz": 3,
                        "rx": 4, "ry": 5, "rz": 6,
                    },
                    "reaction": {
                        "fx": 1, "fy": 2, "fz": 3, "fxyz": 4,
                        "mx": 5, "my": 6, "mz": 7, "mxyz": 8,
                    },
                    "beam_force": {"fx": 1, "fy": 2, "fz": 3, "mx": 4, "my": 5, "mz": 6},
                    "beam_stress": {
                        "axial": 1, "mz": 2, "my": 3, "envelope": 4,
                        "upper_left": 5, "upper_right": 6,
                        "lower_right": 7, "lower_left": 8,
                    },
                    "truss_force": {"n": 0, "fx": 1, "fy": 2, "fz": 3},
                    "plate_force": {"fxx": 1, "fyy": 2, "fxy": 3, "mxx": 4, "myy": 5, "mxy": 6},
                    "plate_stress": {"fxx": 1, "fyy": 2, "fxy": 3, "mxx": 4, "myy": 5, "mxy": 6},
                }.get(result_type, {})
                if isinstance(component, str):
                    token = component.strip().lower()
                    component = int(token) if token.isdecimal() else components.get(token)
                if isinstance(component, bool) or component not in components.values():
                    raise ValueError(
                        f"Invalid component for {result_type}; allowed names/IDs: {components}. "
                        "truss_stress has no component parameter."
                    )
                kwargs["component"] = component
        arguments = {"file_path": "", **kwargs}
        method = self._validated_method("odb", method_name, arguments)
        if result_type == "modal":
            query_name = (
                "get_vibration_modal_results" if mode_kind == 1
                else "get_buckling_modal_results"
            )
            query = self._validated_method("odb", query_name, {"mode": mode})
            try:
                modal_data = self._query_list(self._parse(query(mode=mode)), query_name)
            except Exception as exc:
                raise ValueError(
                    f"Modal data is unavailable; no plot was requested (振型数据不可读，未执行绘图): {exc}"
                ) from exc
            if not modal_data:
                raise ValueError("Modal data is empty; no plot was requested (振型数据为空，未执行绘图)")
        return self._save_png_result(method(**arguments), file_path)
