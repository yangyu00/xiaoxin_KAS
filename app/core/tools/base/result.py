"""统一构造工具返回的 Command / ToolMessage，消除各工具重复的 json.dumps。"""
import json
from typing import Any, Dict, Optional

from langchain_core.messages import ToolMessage
from langgraph.types import Command

_UNSET = object()


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def tool_command(
    tool_call_id: str,
    *,
    payload: Any = _UNSET,
    data: Any = None,
    error: Optional[str] = None,
    code: int = 1,
    needs_chart: bool = False,
    chart_type: int = 0,
    chart_content: Optional[Dict[str, Any]] = None,
) -> Command:
    """payload 用于保持上游原始返回结构；否则包装成 {code,msg,data}。"""
    if error is not None:
        content = dumps({"code": code, "msg": error})
        update: Dict[str, Any] = {
            "needs_chart": False,
            "messages": [ToolMessage(content=content, tool_call_id=tool_call_id)],
        }
    else:
        content = dumps(payload if payload is not _UNSET else {"code": 0, "msg": "success", "data": data})
        update = {"messages": [ToolMessage(content=content, tool_call_id=tool_call_id)]}
        if needs_chart:
            update.update(
                {
                    "needs_chart": True,
                    "chart_type": chart_type,
                    "chart_content": chart_content or {},
                }
            )
    return Command(update=update)
