"""Executor Agent 的工具清单：显式列表，无注册表、无 import 副作用。"""
from app.core.tools.get_knowledge import get_knowledge
from app.core.tools.get_nengkai_info import get_nengkai_info
from app.core.tools.get_zhice_info import get_zhice_info
from app.core.tools.invoke_agent import invoke_agent

TOOLS = [get_knowledge, get_nengkai_info, get_zhice_info, invoke_agent]
