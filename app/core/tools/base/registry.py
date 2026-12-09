"""工具注册表：按命名空间显式注册，避免重复注册与隐式扫描。"""
from typing import Callable, Dict, List, Optional


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, List[Callable]] = {}

    def register(self, namespace: str = "default") -> Callable:
        def decorator(tool_func: Callable) -> Callable:
            tools = self._tools.setdefault(namespace, [])
            if tool_func not in tools:
                tools.append(tool_func)
            return tool_func

        return decorator

    def get_all_tools(self, namespace: Optional[str] = None) -> List[Callable]:
        if namespace is None:
            return [tool for tools in self._tools.values() for tool in tools]
        return list(self._tools.get(namespace, []))

    def get_namespaces(self) -> List[str]:
        return list(self._tools.keys())

    def clear(self, namespace: Optional[str] = None) -> None:
        if namespace is None:
            self._tools.clear()
        elif namespace in self._tools:
            self._tools[namespace].clear()


tool_registry = ToolRegistry()
