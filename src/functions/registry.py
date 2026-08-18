"""
Function Calling 注册表

所有可被调用的函数在此注册，提供名字解析和参数校验。
"""
import inspect
from typing import Any, Callable

from src.logger import setup_logger

logger = setup_logger("registry")

_registry: dict[str, dict] = {}


def register(name: str = None, description: str = "", params: dict = None):
    """装饰器：将函数注册到全局注册表"""
    def decorator(fn: Callable):
        fn_name = name or fn.__name__
        fn_desc = description or fn.__doc__ or ""
        sig = inspect.signature(fn)
        param_schema = params or {
            p.name: str(p.annotation.__name__ if p.annotation != inspect.Parameter.empty else "any")
            for p in sig.parameters.values()
            if p.name != "self" and p.name != "cls"
        }
        _registry[fn_name] = {
            "fn": fn,
            "description": fn_desc.strip(),
            "params": param_schema,
        }
        logger.debug(f"registered function: {fn_name}")
        return fn
    return decorator


def register_function(name: str, fn: Callable, description: str = "", params: dict = None):
    """直接注册函数（非装饰器方式）"""
    fn_name = name or fn.__name__
    fn_desc = description or fn.__doc__ or ""
    sig = inspect.signature(fn)
    param_schema = params or {
        p.name: str(p.annotation.__name__ if p.annotation != inspect.Parameter.empty else "any")
        for p in sig.parameters.values()
        if p.name != "self" and p.name != "cls"
    }
    _registry[fn_name] = {
        "fn": fn,
        "description": fn_desc.strip(),
        "params": param_schema,
    }
    logger.debug(f"registered function (direct): {fn_name}")


def call_function(name: str, **kwargs) -> Any:
    """调用已注册的函数"""
    entry = _registry.get(name)
    if not entry:
        raise KeyError(f"Function '{name}' not found in registry")
    logger.info(f"calling function: {name} with kwargs={kwargs}")
    return entry["fn"](**kwargs)


def list_functions() -> dict[str, dict]:
    """列出所有已注册函数的信息（不含fn引用本身）"""
    return {
        name: {"description": info["description"], "params": info["params"]}
        for name, info in _registry.items()
    }


def get_registry_size() -> int:
    return len(_registry)
