"""工具返回协议与注册包装。

统一约定（供全部 @mcp.tool() 使用）：
- 成功：返回 dict/BaseModel（结构化内容），或返回 str（自动包裹为 {status, message}）；
- 失败：raise ToolError(...)（经 MCPServer 变为 isError 响应，客户端可识别）；
- 校验拒绝：raise ToolInputError(...)，语义同 ToolError，便于区分输入不合法与后端执行失败。
"""

from __future__ import annotations

import functools
import inspect
import re
import textwrap
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from typing import Annotated, Any

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from qiao_mcp.execution import deferred_headless_operation
from qiao_mcp.tools.schemas import MessageResult, ObjectResult


class ToolInputError(ToolError):
    """Invalid tool input (无效的工具输入/参数)。语义上区别于后端执行失败。"""


_READONLY_NAMES = frozenset({
    "check_qiaotong_connection",
    "get_model_status",
    "get_model_edit_readiness",
    "get_model_summary",
})

_DESTRUCTIVE_NAMES = frozenset({
    "save_model_screenshot",  # PNG 目标路径已存在时会覆盖
    "plot_analysis_result",   # PNG 目标路径已存在时会覆盖
    "execute_qtmodel_code",   # 任意 qtmodel Python 代码可能修改模型或文件
})

_OPEN_WORLD_NAMES = frozenset({
    "execute_qtmodel_code",
})

_IDEMPOTENT_NAMES = _READONLY_NAMES | frozenset({
    "set_view_angle",
})

_OPERATION_MAP = {
    "check_qiaotong_connection": "connection",
    "get_model_status": "connection",
    "get_model_edit_readiness": "connection",
    "get_model_summary": "model_read",
    "save_model_screenshot": "view",
    "set_view_angle": "view",
    "plot_analysis_result": "result_read",
    "execute_qtmodel_code": "model_write",
}


def _operation_for(name: str) -> str:
    """Map each minimal MCP tool to the bridge capability it requires."""
    return _OPERATION_MAP.get(name, "model_write")


def _annotations_for(name: str) -> ToolAnnotations:
    """Classify a tool by name into read-only / destructive / open-world hints."""
    return ToolAnnotations(
        read_only_hint=name in _READONLY_NAMES,
        destructive_hint=name in _DESTRUCTIVE_NAMES,
        idempotent_hint=name in _IDEMPOTENT_NAMES,
        open_world_hint=name in _OPEN_WORLD_NAMES,
    )


def _normalize(result: Any) -> Any:
    """Normalize a tool return value to structured content."""
    if isinstance(result, BaseModel):
        result = result.model_dump(mode="json", exclude_unset=True)
    if isinstance(result, dict):
        return {"status": "success", **result}
    if result is None:
        return {"status": "success"}
    if isinstance(result, str):
        return {"status": "success", "message": result}
    return result


_OUTCOME_UNKNOWN_ERRORS = frozenset({"CommandOutcomeUnknownError"})


def _outcome_unknown(error: BaseException) -> bool:
    """Whether a lost-reply write error appears anywhere in the exception chain."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        if type(current).__name__ in _OUTCOME_UNKNOWN_ERRORS:
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False


def _outcome_unknown_error(error: BaseException) -> ToolError:
    return ToolError(
        f"{error} — OUTCOME UNKNOWN: the command was sent but its reply was lost, so "
        "the model may or may not have changed. Do NOT retry automatically: read the "
        "affected objects back (or call get_model_status) and let the user decide. "
        "(写命令已发出但未收到结果，模型可能已改也可能未改；切勿自动重试，"
        "先回读相关对象或调用 get_model_status，再由用户决定。)"
    )


# ── docstring Args → JSON Schema 参数描述 ────────────────────────────────

_ARG_HEADERS = frozenset({"Args:", "Arguments:", "Parameters:"})
_DOC_SECTION_RE = re.compile(
    r"^(?:Args|Arguments|Parameters|Returns?|Raises?|Yields?"
    r"|Examples?|Notes?|Warnings?|See Also|References?)\s*:\s*$"
)
_DOC_ARG_RE = re.compile(r"^(\s*)([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s*:\s?(.*)$")


def _parse_arg_descriptions(doc: str | None) -> dict[str, str]:
    """解析 Google 风格 docstring 的 Args 段，返回 {参数名: 说明}。"""
    if not doc:
        return {}
    lines = doc.splitlines()
    start: int | None = None
    header_indent = 0
    for idx, line in enumerate(lines):
        if line.strip() in _ARG_HEADERS:
            start, header_indent = idx + 1, len(line) - len(line.lstrip())
            break
    if start is None:
        return {}

    result: dict[str, str] = {}
    arg_indent: int | None = None
    name: str | None = None
    first = ""
    cont: list[str] = []

    def flush() -> None:
        nonlocal name, first, cont
        if name is not None:
            block = textwrap.dedent("\n".join(cont)).strip("\n") if cont else ""
            desc = "\n".join(p for p in (first.rstrip(), block) if p).strip()
            if desc:
                result[name] = desc
        name, first, cont = None, "", []

    for line in lines[start:]:
        if not line.strip():
            if name is not None:
                cont.append("")
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= header_indent:
            break
        if _DOC_SECTION_RE.match(line.strip()):
            break
        m = _DOC_ARG_RE.match(line)
        if m and (arg_indent is None or len(m.group(1)) == arg_indent):
            arg_indent = len(m.group(1))
            flush()
            name, first, cont = m.group(2), m.group(3), []
        elif name is not None:
            cont.append(line)
    flush()
    return result


def _is_context_annotation(annotation: Any) -> bool:
    """MCPServer 注入的 Context 参数必须保持原注解(它不进 schema)。"""
    return isinstance(annotation, type) and issubclass(annotation, Context)


def _describe_params(fn: Callable, sig: inspect.Signature) -> inspect.Signature:
    """把 docstring Args 的说明注入签名各形参的 Annotated Field(description=...)。"""
    descriptions = _parse_arg_descriptions(getattr(fn, "__doc__", None))
    if not descriptions:
        return sig
    new_params = []
    changed = False
    for param in sig.parameters.values():
        desc = descriptions.get(param.name)
        if not desc or _is_context_annotation(param.annotation):
            new_params.append(param)
            continue
        base = (
            param.annotation
            if param.annotation is not inspect.Parameter.empty
            else Any
        )
        new_params.append(
            param.replace(annotation=Annotated[base, Field(description=desc)])
        )
        changed = True
    return sig.replace(parameters=new_params) if changed else sig


def _compact_description(fn: Callable, sig: inspect.Signature) -> str | None:
    """Remove only an Args block that is fully represented in the input schema."""
    doc = inspect.getdoc(fn)
    if not doc:
        return None
    lines = doc.splitlines()
    headers = [i for i, line in enumerate(lines) if line.strip() in _ARG_HEADERS]
    if len(headers) != 1:
        return None
    start = headers[0]
    header_indent = len(lines[start]) - len(lines[start].lstrip())
    names = {
        p.name for p in sig.parameters.values()
        if not _is_context_annotation(p.annotation)
    }
    descriptions = _parse_arg_descriptions(doc)
    if not names or set(descriptions) != names:
        return None

    arg_indent: int | None = None
    seen: set[str] = set()
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= header_indent or _DOC_SECTION_RE.match(line.strip()):
            end = i
            break
        match = _DOC_ARG_RE.match(line)
        if arg_indent is None:
            if not match:
                return None
            arg_indent = indent
        if indent < arg_indent:
            return None
        if match and indent == arg_indent:
            name = match.group(2)
            if name not in descriptions or name in seen:
                return None
            seen.add(name)
    if seen != names:
        return None
    compact = "\n\n".join(
        part for part in ("\n".join(lines[:start]).rstrip(), "\n".join(lines[end:]).strip())
        if part
    )
    return compact or None


def _wrap(fn: Callable, provider: Any = None, operation: str = "connection") -> Callable:
    """Preserve the tool signature; normalize the return to structured content."""
    try:
        sig = inspect.signature(fn, eval_str=True)
    except Exception:
        sig = inspect.signature(fn)
    sig = _describe_params(fn, sig)

    @contextmanager
    def allowed_operation():
        with ExitStack() as stack:
            try:
                context = getattr(provider, "operation_context", None)
                if callable(context):
                    stack.enter_context(context(operation))
                else:
                    guard = getattr(provider, "ensure_operation_allowed", None)
                    if callable(guard):
                        guard(operation)
            except ToolError:
                raise
            except Exception as e:
                raise ToolError(f"Operation blocked by QiaoTong state (桥通状态禁止操作): {e}") from e
            yield

    if inspect.iscoroutinefunction(fn):

        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                if getattr(provider, "is_headless", False):
                    with deferred_headless_operation(operation):
                        return _normalize(await fn(*args, **kwargs))
                with allowed_operation():
                    return _normalize(await fn(*args, **kwargs))
            except Exception as e:
                if not _outcome_unknown(e):
                    raise
                raise _outcome_unknown_error(e) from e

    else:

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            def _run() -> Any:
                with allowed_operation():
                    return _normalize(fn(*args, **kwargs))

            try:
                if getattr(provider, "is_headless", False):
                    runner = getattr(provider, "run_in_session", None)
                    if callable(runner):
                        return runner(_run)
                return _run()
            except Exception as e:
                if not _outcome_unknown(e):
                    raise
                raise _outcome_unknown_error(e) from e

    original_return = sig.return_annotation
    if isinstance(original_return, type) and issubclass(original_return, BaseModel):
        output_type = original_return
    elif original_return is str:
        output_type = MessageResult
    else:
        output_type = ObjectResult
    wrapper.__signature__ = sig.replace(return_annotation=output_type)  # type: ignore[attr-defined]
    annotations = dict(getattr(fn, "__annotations__", {}))
    annotations["return"] = output_type
    wrapper.__annotations__ = annotations
    if hasattr(wrapper, "__wrapped__"):
        del wrapper.__wrapped__
    return wrapper


def register_tools_with_envelope(mcp, register_fn, provider) -> None:
    """Call a register_* function with mcp.tool patched to wrap every tool."""
    original_tool = mcp.tool

    def patched_tool(*t_args: Any, **t_kwargs: Any):
        def apply(fn: Callable):
            name = t_kwargs.get("name") or fn.__name__
            options = dict(t_kwargs)
            if "annotations" not in options:
                options["annotations"] = _annotations_for(name)
            wrapped = _wrap(fn, provider, _operation_for(name))
            if not t_args and "description" not in options:
                description = _compact_description(fn, inspect.signature(wrapped))
                if description is not None:
                    options["description"] = description
            decorator = original_tool(*t_args, **options)
            return decorator(wrapped)

        return apply

    mcp.tool = patched_tool
    try:
        register_fn(mcp, provider)
    finally:
        mcp.tool = original_tool
