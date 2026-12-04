from typing import List, Callable, Dict


class ToolRegistry:
    def __init__(self):
        # 将原本的列表改为字典
        # 结构：{namespace: [tool_func1, tool_func2, ...]}
        self._tools: Dict[str, List[Callable]] = {}

    def register(self, namespace: str = "default") -> Callable:
        """
        装饰器：注册工具到指定命名空间

        Args:
            namespace: 命名空间名称，默认为 "default"
        """

        def decorator(tool_func: Callable) -> Callable:
            # 如果该命名空间不存在，先初始化一个空列表
            if namespace not in self._tools:
                self._tools[namespace] = []
            # 将工具添加到对应命名空间的列表中
            self._tools[namespace].append(tool_func)
            return tool_func

        return decorator

    def get_all_tools(self, namespace: str = None) -> List[Callable]:
        """
        获取指定命名空间的所有工具

        Args:
            namespace: 命名空间名称。如果为 None，则返回所有命名空间的工具合并列表

        Returns:
            工具函数列表
        """
        if namespace is None:
            # 如果没有指定命名空间，合并所有工具（用于兼容旧逻辑）
            all_tools = []
            for tools_list in self._tools.values():
                all_tools.extend(tools_list)
            return all_tools
        # 返回指定命名空间的工具，如果命名空间不存在则返回空列表
        return self._tools.get(namespace, [])

    def get_namespaces(self) -> List[str]:
        """获取所有已注册的命名空间列表"""
        return list(self._tools.keys())

    def clear(self, namespace: str = None):
        """
        清空工具列表

        Args:
            namespace: 如果指定，则只清空该命名空间；否则清空所有
        """
        if namespace is None:
            self._tools.clear()
        elif namespace in self._tools:
            self._tools[namespace].clear()


# 全局注册器实例
tool_registry = ToolRegistry()
