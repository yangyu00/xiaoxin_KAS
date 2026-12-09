"""Executor Agent 中间件：提示词注入、工具监控、重定向与图表事件。"""
import datetime
import json
import logging
import time
from typing import Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain.agents.middleware.types import StateT, hook_config
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.config import get_stream_writer
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime
from langgraph.types import Command
from langgraph.typing import ContextT

from app.config.settings import Settings
from app.core.agent.prompts import build_system_prompt, build_user_prompt
from app.domain.state import ExecutorCustomState

logger = logging.getLogger(__name__)


def _maybe_json(content: Any) -> Any:
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content
    return content


def _response_data(result: Any) -> Any:
    """从 ToolMessage 或 Command 中安全提取工具返回内容，供监控事件展示。"""
    if isinstance(result, Command):
        messages = (result.update or {}).get("messages") or []
        if messages and isinstance(messages[0], ToolMessage):
            return _maybe_json(messages[0].content)
        return "Command returned without standard message."
    return _maybe_json(getattr(result, "content", None))


class ExecutorMiddleware(AgentMiddleware):
    state_schema = ExecutorCustomState

    def __init__(self, settings: Settings):
        self._settings = settings

    async def abefore_model(self, state: StateT, runtime: Runtime[ContextT]) -> dict[str, Any] | None:
        if state.get("messages"):
            return None

        system_prompt = build_system_prompt(state.get("main_sop", ""), self._settings.run_mode)
        user_prompt = build_user_prompt(
            current_date=datetime.datetime.now().strftime("%Y-%m-%d"),
            user_query=state.get("user_query", ""),
            additional_info=state.get("additional_info"),
            zc_query_parameter=state.get("zc_query_parameter") or {},
        )
        logger.debug("Executor system prompt:\n%s", system_prompt)
        return {"messages": [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]}

    async def awrap_model_call(
        self, request: ModelRequest, handler: Callable[[ModelRequest], ModelResponse]
    ) -> ModelResponse:
        return await handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        tool_name = request.tool_call["name"]
        tool_args = request.tool_call["args"]
        start_time = time.perf_counter()
        result = await handler(request)
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        get_stream_writer()(
            {
                "type": "tool_monitor",
                "tool_name": tool_name,
                "input_args": tool_args,
                "duration_ms": duration_ms,
                "response_data": _response_data(result),
            }
        )
        return result

    @hook_config(can_jump_to=["end"])
    async def aafter_model(self, state: StateT, runtime: Runtime[ContextT]) -> dict[str, Any] | None:
        messages = state.get("messages") or []
        if not messages:
            return None
        last_msg = messages[-1]
        if not isinstance(last_msg, AIMessage):
            return None
        tool_calls = getattr(last_msg, "tool_calls", None)
        if not tool_calls:
            return None

        tc = tool_calls[-1]
        tc_name = tc.get("name", "")
        if tc_name == "invoke_agent":
            get_stream_writer()(
                {"type": "redirection", "tool_name": tc_name, "input_args": tc.get("args", {})}
            )
            return {"jump_to": "end"}
        return None

    async def aafter_agent(self, state: StateT, runtime: Runtime[ContextT]) -> dict[str, Any] | None:
        writer = get_stream_writer()
        if state.get("needs_chart"):
            writer(
                {
                    "type": "formTable",
                    "answerType": state.get("chart_type", 0),
                    "content": state.get("chart_content") or {},
                }
            )

        messages = state.get("messages") or []
        if len(messages) != 3:
            return None
        last_msg = messages[-1]
        if isinstance(last_msg, AIMessage) and not last_msg.content:
            writer({"type": "warning", "content": "大模型异常，请尝试再问一遍"})
        return None
