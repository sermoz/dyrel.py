import functools
import inspect
from collections.abc import Callable, Iterable

from .batch_debouncer import BatchDebouncer

__all__ = ("BatchDebouncer",)


def group_by(items: Iterable, key: Callable) -> dict:
    result = {}

    for item in items:
        result.setdefault(key(item), []).append(item)

    return result


def guess_callable_name(f: Callable) -> str:
    while True:
        f = inspect.unwrap(f)

        if isinstance(f, functools.partial):
            f = f.func
        else:
            break

    return getattr(f, "__qualname__", type(f).__name__)
