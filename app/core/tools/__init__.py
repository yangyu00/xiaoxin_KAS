"""工具包导入即完成注册（替代原 pkgutil 动态扫描，行为可预测）。"""
from . import get_knowledge, get_nengkai_info, get_zhice_info, invoke_agent  # noqa: F401

__all__ = ["get_knowledge", "get_nengkai_info", "get_zhice_info", "invoke_agent"]
