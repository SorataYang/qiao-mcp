"""Environment-driven headless QiaoTong session management.

qtmodel's ``HeadlessSession`` binds its ``ContextVar`` and thread affinity to
the single Python thread that created it. This module owns a lazy, single-worker
thread executor so every synchronous tool, async solve, durable job, and MCP
resource runs on that exact thread without deadlocking on re-entrant calls.
"""

from __future__ import annotations

import asyncio
import atexit
import math
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from os import environ
from typing import Any, TypeVar

T = TypeVar("T")

HEADLESS_ENV = "QIAOTONG_HEADLESS"
HEADLESS_EXE_ENV = "QIAOTONG_HEADLESS_EXE"
HEADLESS_TIMEOUT_ENV = "QIAOTONG_HEADLESS_TIMEOUT"
HEADLESS_PORT_ENV = "QIAOTONG_HEADLESS_PORT"
HEADLESS_LOG_DIR_ENV = "QIAOTONG_HEADLESS_LOG_DIR"
HEADLESS_SHOW_CONSOLE_ENV = "QIAOTONG_HEADLESS_SHOW_CONSOLE"
HEADLESS_REUSABLE_ENV = "QIAOTONG_HEADLESS_REUSABLE"

_TRUTHY = frozenset({"1", "true", "yes", "on"})
_FALSY = frozenset({"", "0", "false", "no", "off"})


def _parse_bool(raw: str | None, *, env_name: str, default: bool = False) -> bool:
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in _TRUTHY:
        return True
    if value in _FALSY:
        return False
    raise ValueError(
        f"Invalid boolean value {raw!r} for {env_name}; expected 1/0/true/false "
        f"({env_name} 布尔值无效，请使用 1/0/true/false)."
    )


def _parse_timeout(raw: str | None) -> float:
    if raw is None or not raw.strip():
        return 60.0
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValueError(
            f"Invalid float value {raw!r} for {HEADLESS_TIMEOUT_ENV} "
            f"({HEADLESS_TIMEOUT_ENV} 必须为正数)."
        ) from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(
            f"{HEADLESS_TIMEOUT_ENV} must be a finite positive number (必须为有限正数)."
        )
    return value


def _parse_port(raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(
            f"Invalid integer port {raw!r} for {HEADLESS_PORT_ENV} "
            f"({HEADLESS_PORT_ENV} 必须为整数端口)."
        ) from exc
    if not (1024 <= value <= 65535) or 55125 <= value <= 55585:
        raise ValueError(
            f"{HEADLESS_PORT_ENV} must be in 1024..65535 and outside desktop range 55125..55585 "
            f"(端口须在 1024-65535 且避开桌面发现范围 55125-55585)."
        )
    return value


@dataclass(frozen=True)
class HeadlessConfig:
    """Validated configuration for a managed headless QiaoTong session."""

    exe_path: str | None = None
    timeout: float = 60.0
    port: int | None = None
    log_dir: str | None = None
    show_console: bool = False
    strict: bool = True

    def __post_init__(self) -> None:
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("timeout must be a finite positive number (timeout 必须为有限正数).")
        if self.port is not None and (
            type(self.port) is not int
            or not (1024 <= self.port <= 65535)
            or 55125 <= self.port <= 55585
        ):
            raise ValueError(
                "port must be an integer in 1024..65535 outside 55125..55585 "
                "(端口须在 1024-65535 且避开 55125-55585)."
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> HeadlessConfig | None:
        """Return a HeadlessConfig when QIAOTONG_HEADLESS is enabled, else None."""
        source = environ if env is None else env
        if not _parse_bool(source.get(HEADLESS_ENV), env_name=HEADLESS_ENV, default=False):
            return None
        return cls.from_options(source)

    @classmethod
    def from_options(cls, source: Mapping[str, str]) -> HeadlessConfig:
        """Parse session options once headless mode has been selected by either entry point."""
        exe = (source.get(HEADLESS_EXE_ENV) or "").strip() or None
        log_dir = (source.get(HEADLESS_LOG_DIR_ENV) or "").strip() or None
        show_console = _parse_bool(
            source.get(HEADLESS_SHOW_CONSOLE_ENV),
            env_name=HEADLESS_SHOW_CONSOLE_ENV,
            default=False,
        )
        reusable = _parse_bool(
            source.get(HEADLESS_REUSABLE_ENV),
            env_name=HEADLESS_REUSABLE_ENV,
            default=False,
        )
        return cls(
            exe_path=exe,
            timeout=_parse_timeout(source.get(HEADLESS_TIMEOUT_ENV)),
            port=_parse_port(source.get(HEADLESS_PORT_ENV)),
            log_dir=log_dir,
            show_console=show_console,
            strict=not reusable,
        )


def _default_session_factory(config: HeadlessConfig) -> Any:
    import qtmodel

    starter = getattr(qtmodel, "start_headless", None) or getattr(qtmodel, "headless_session", None)
    if not callable(starter):
        raise RuntimeError(
            "HEADLESS_SDK_UNSUPPORTED: installed qtmodel does not expose start_headless "
            "(当前 qtmodel 版本不支持无界面启动，请升级至 qtmodel 2.10.1 及以上)."
        )
    return starter(
        config.exe_path,
        timeout=config.timeout,
        port=config.port,
        show_console=config.show_console,
        log_dir=config.log_dir,
        strict=config.strict,
    )


class HeadlessSessionManager:
    """Lazy, single-thread owner of one qtmodel HeadlessSession."""

    def __init__(
        self,
        config: HeadlessConfig,
        *,
        session_factory: Callable[[HeadlessConfig], Any] | None = None,
    ) -> None:
        self.config = config
        self._factory = session_factory or _default_session_factory
        self._lock = threading.RLock()
        self._executor: ThreadPoolExecutor | None = None
        self._worker_thread: threading.Thread | None = None
        self._session: Any = None
        self._closed = False
        self._atexit_registered = False

    def _ensure_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._closed:
                raise RuntimeError(
                    "HEADLESS_CLOSED: headless session manager has been closed "
                    "(无界面会话管理器已关闭)."
                )
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=1,
                    thread_name_prefix="qiao-headless",
                )
            return self._executor

    def _bind_worker(self, fn: Callable[[], T]) -> T:
        if self._worker_thread is None:
            self._worker_thread = threading.current_thread()
        return fn()

    def run(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """Execute fn synchronously on the headless session's owning thread."""
        call = (lambda: fn(*args, **kwargs)) if (args or kwargs) else fn
        if self._worker_thread is not None and threading.current_thread() is self._worker_thread:
            return call()
        executor = self._ensure_executor()
        return executor.submit(self._bind_worker, call).result()

    async def run_async(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """Execute fn on the headless worker thread without copying caller ContextVars."""
        call = (lambda: fn(*args, **kwargs)) if (args or kwargs) else fn
        executor = self._ensure_executor()
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(executor, self._bind_worker, call)

    def ensure_session(self) -> Any:
        """Start the headless QiaoTong process lazily on the owning worker thread."""
        return self.run(self.require_session_on_worker)

    def require_session_on_worker(self) -> Any:
        """Only the owning thread may proceed into an SDK call after this check."""
        if threading.current_thread() is not self._worker_thread:
            raise RuntimeError(
                "HEADLESS_SCOPE_MISMATCH: run the entire operation on the headless session thread "
                "(请在无界面会话线程执行完整操作)."
            )
        if self._closed:
            raise RuntimeError("HEADLESS_CLOSED: headless session has been closed (无界面会话已关闭).")
        if self._session is None:
            session = self._factory(self.config)
            if session is None:
                raise RuntimeError("HEADLESS_START_FAILED: qtmodel returned no headless session.")
            self._session = session
            with self._lock:
                if not self._atexit_registered:
                    atexit.register(self.close)
                    self._atexit_registered = True
        if getattr(self._session, "closed", False):
            raise RuntimeError(
                "HEADLESS_DISCONNECTED: headless QiaoTong session has exited "
                "(无界面桥通进程已退出，未连接其他桥通)."
            )
        return self._session

    def diagnostics(self) -> dict[str, Any]:
        """Return non-sensitive session metadata suitable for connection diagnostics."""
        session = self._session
        info: dict[str, Any] = {
            "enabled": True,
            "started": session is not None,
            "closed": self._closed or bool(getattr(session, "closed", False)),
            "strict": self.config.strict,
            "show_console": self.config.show_console,
        }
        if session is not None:
            pid = getattr(session, "pid", None)
            if pid is not None:
                info["pid"] = pid
            log_path = getattr(session, "log_path", None)
            if log_path is not None:
                info["log_path"] = str(log_path)
            run_status = getattr(session, "run_status", None)
            if isinstance(run_status, dict):
                info["run_status"] = dict(run_status)
        if self.config.port is not None:
            info["port"] = self.config.port
        return info

    def close(self) -> None:
        """Close the managed headless process on its owning thread and stop the worker."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            executor = self._executor
            self._executor = None
            session = self._session
            if self._atexit_registered:
                atexit.unregister(self.close)
                self._atexit_registered = False

        def _close_session() -> None:
            if session is not None and not getattr(session, "closed", False):
                close_fn = getattr(session, "close", None)
                if callable(close_fn):
                    close_fn()

        try:
            if session is not None:
                if self._worker_thread is not None and threading.current_thread() is self._worker_thread:
                    _close_session()
                elif executor is not None:
                    executor.submit(_close_session).result(timeout=20)
                else:
                    _close_session()
        finally:
            if executor is not None:
                executor.shutdown(wait=True)
            self._worker_thread = None
