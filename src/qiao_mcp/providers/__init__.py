"""
Qiao-MCP Provider abstraction layer.
桥梁分析软件后端抽象层

BridgeProvider 定义后端适配器必须实现的稳定契约——身份、可用性、
面向 LLM 的软件规则，以及模型概要查询。
其余后端能力由具体 Provider 直接实现，工具层按需调用。
"""

import os
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any


class BridgeProvider(ABC):
    """Abstract base for bridge-analysis software adapters (桥梁分析软件后端抽象基类)."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name (e.g., 'qtmodel')."""
        ...

    @property
    @abstractmethod
    def version(self) -> str:
        """Provider version string."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the backend software is available and properly configured."""
        ...

    def unavailable_reason(self) -> str:
        """Actionable reason the backend is unusable, or "" when it is usable."""
        return getattr(self, "_unavailable_reason", "") or ""

    def get_model_state(self) -> dict[str, Any]:
        """Return the backend-owned model lifecycle state when supported."""
        return {
            "status": "state_unsupported",
            "message": f"{self.get_software_name()} does not expose model state.",
        }

    def ensure_operation_allowed(self, operation: str) -> None:
        """Reject an operation that is incompatible with the current backend state."""
        return None

    @property
    def is_headless(self) -> bool:
        """Whether this provider manages a headless backend session."""
        return False

    def close(self) -> None:
        """Release any backend resources owned by this provider."""
        return None

    @abstractmethod
    def get_software_name(self) -> str:
        """Human-readable backend name (e.g., 'QiaoTong (桥通)')."""
        ...

    @abstractmethod
    def get_llm_instructions(self) -> str:
        """Software-specific behavioral rules injected into the MCP system prompt."""
        ...

    @abstractmethod
    def get_model_summary(self) -> dict[str, Any]:
        """Return counts of nodes/elements/materials/... 模型概要统计。"""
        ...

    if False:  # 仅供静态分析；运行时由具体 Provider 的真实方法提供
        def __getattr__(self, name: str) -> Callable[..., Any]: ...


PROVIDER_ENV = "BRIDGE_PROVIDER"
DEFAULT_PROVIDER = "qtmodel"

_PROVIDERS: dict[str, tuple[str, str]] = {
    "qtmodel": ("qiao_mcp.providers.qtmodel_provider", "QtModelProvider"),
}


def available_providers() -> list[str]:
    """Return the registered provider keys (已注册的后端取值列表)."""
    return sorted(_PROVIDERS)


def create_provider(name: str | None = None) -> BridgeProvider:
    """Instantiate a backend adapter by name (按名称构造后端适配器)."""
    requested = name if name is not None else os.environ.get(PROVIDER_ENV, "")
    key = (requested or DEFAULT_PROVIDER).strip().lower()

    if key not in _PROVIDERS:
        raise ValueError(
            f"Unknown bridge provider {key!r}. "
            f"Available: {', '.join(available_providers())}. "
            f"Set the {PROVIDER_ENV} environment variable to one of these "
            f"(未知的后端名称，请设置 {PROVIDER_ENV} 为上述取值之一)."
        )

    module_path, class_name = _PROVIDERS[key]
    try:
        module = __import__(module_path, fromlist=[class_name])
    except ImportError as e:
        raise ImportError(
            f"Provider {key!r} is registered but its dependencies are missing "
            f"({type(e).__name__}: {e}). Install the backend package, or select "
            f"another provider via {PROVIDER_ENV} "
            f"(后端依赖缺失，请安装对应包或改用其它后端)."
        ) from e

    return getattr(module, class_name)()
