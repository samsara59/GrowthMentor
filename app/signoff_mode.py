"""Central P8 sign-off safety gate."""
from __future__ import annotations

import os
from functools import wraps

ENV_NAME = "GROWTHMENTOR_P8_SIGNOFF_MODE"


def p8_signoff_mode() -> bool:
    value = os.environ.get(ENV_NAME, "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def require_write_allowed(operation: str) -> None:
    if p8_signoff_mode():
        raise PermissionError(
            f"P8 人工签收模式已启用，禁止执行写操作：{operation}"
        )


def guard_write_methods(*method_names: str):
    """Protect service-level write methods against direct-call bypass."""
    if not method_names:
        raise ValueError("至少需要指定一个受保护方法")

    def decorate(cls):
        for method_name in method_names:
            original = getattr(cls, method_name, None)

            if not callable(original):
                raise TypeError(
                    f"{cls.__name__} 缺少受保护方法：{method_name}"
                )

            if getattr(original, "__p8_guarded__", False):
                continue

            operation = f"{cls.__name__}.{method_name}"

            @wraps(original)
            def guarded(
                self,
                *args,
                __original=original,
                __operation=operation,
                **kwargs
            ):
                require_write_allowed(__operation)
                return __original(self, *args, **kwargs)

            guarded.__p8_guarded__ = True
            setattr(cls, method_name, guarded)

        return cls

    return decorate
