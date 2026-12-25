"""Non-blocking waits for synchronous desktop and headless operations."""

import asyncio
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar, copy_context
from typing import Any, TypeVar

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

T = TypeVar("T")
HEARTBEAT_SECONDS = 5.0

# Async tools in headless mode defer operation_context() entry onto the
# headless session's owning worker thread (where QtServer._headless_context
# lives) rather than entering it on the asyncio event-loop thread.
_DEFERRED_HEADLESS_OPERATION: ContextVar[str | None] = ContextVar(
    "qiao_mcp_deferred_headless_operation", default=None,
)


@contextmanager
def deferred_headless_operation(operation: str):
    """Record the MCP operation so wait_for_operation guards it on the worker thread."""
    token = _DEFERRED_HEADLESS_OPERATION.set(operation)
    try:
        yield
    finally:
        _DEFERRED_HEADLESS_OPERATION.reset(token)


async def run_in_provider_thread(
    provider: Any, fn: Callable[..., T], *args: Any, **kwargs: Any,
) -> T:
    """Run fn on the provider's headless session thread, or a threadpool in desktop mode."""
    if getattr(provider, "is_headless", False):
        runner = getattr(provider, "run_in_session_async", None)
        if callable(runner):
            return await runner(fn, *args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


async def wait_for_operation(
    operation: Callable[[], T],
    ctx: Context,
    *,
    label: str,
    total: float | None,
    provider: Any = None,
) -> T:
    """Keep SDK context in the worker; cancelling the wait does not stop the desktop."""
    is_headless = bool(provider is not None and getattr(provider, "is_headless", False))
    deferred_op = _DEFERRED_HEADLESS_OPERATION.get() if is_headless else None

    if is_headless:
        def _guarded_operation() -> T:
            with ExitStack() as stack:
                if deferred_op:
                    try:
                        context = getattr(provider, "operation_context", None)
                        if callable(context):
                            stack.enter_context(context(deferred_op))
                        else:
                            guard = getattr(provider, "ensure_operation_allowed", None)
                            if callable(guard):
                                guard(deferred_op)
                    except ToolError:
                        raise
                    except Exception as exc:
                        raise ToolError(
                            f"Operation blocked by QiaoTong state (桥通状态禁止操作): {exc}"
                        ) from exc
                return operation()

        future: asyncio.Future[T] = asyncio.ensure_future(
            provider.run_in_session_async(_guarded_operation)
        )
    else:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, copy_context().run, operation)

    elapsed = 0.0
    try:
        while True:
            done, _ = await asyncio.wait({future}, timeout=HEARTBEAT_SECONDS)
            if done:
                return await future
            elapsed += HEARTBEAT_SECONDS
            try:
                await ctx.report_progress(
                    progress=elapsed, total=total,
                    message=f"{label}: {elapsed:g}s elapsed",
                )
            except Exception:
                # Losing progress delivery must not replay or interrupt a write.
                pass
    finally:
        # A cancelled MCP waiter cannot cancel a synchronous SDK call. Retrieve
        # a later exception to avoid an unobserved Future warning; never retry.
        if not future.done():
            future.add_done_callback(lambda result: result.exception() if not result.cancelled() else None)
