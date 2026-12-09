"""LangGraph 工作流：integrate_info -> executor -> END，对外产出 SSE 事件。"""
import json
import logging
from typing import Any, Dict, Optional

from langchain.agents import create_agent
from langchain.agents.middleware import ToolRetryMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

import app.core.tools  # noqa: F401  # 显式触发工具注册
from app.config.settings import Settings
from app.core.agent.middleware import ExecutorMiddleware
from app.core.tools.base.registry import tool_registry
from app.domain.state import GraphState
from app.infra.resources import AppResources

logger = logging.getLogger(__name__)


class MultiAPIWorkflow:
    def __init__(self, exec_llm_client: BaseChatModel, resources: AppResources, settings: Settings):
        self.exec_llm_client = exec_llm_client
        self._resources = resources
        self._settings = settings
        self.executor_agent = self._build_executor_agent()
        self.app = self._build_graph()

    def _build_executor_agent(self) -> CompiledStateGraph:
        return create_agent(
            model=self.exec_llm_client,
            tools=tool_registry.get_all_tools("executor_tools"),
            middleware=[
                ExecutorMiddleware(self._settings),
                ToolRetryMiddleware(
                    max_retries=3,
                    backoff_factor=2.0,
                    initial_delay=1.0,
                    max_delay=20.0,
                    jitter=True,
                ),
            ],
        )

    async def _node_integrate_info(self, state: GraphState) -> Dict[str, Any]:
        """按 access_key 取回主 SOP。"""
        writer = get_stream_writer()
        writer({"type": "logs", "content": "🧠 正在进入信息整合节点 _node_integrate_info\n"})
        access_key = state.get("access_key") or ""
        if not access_key:
            writer({"type": "error", "content": "缺少 access_key，无法加载 SOP\n"})
            return {"main_sop": "", "next_action": "FINISH"}

        try:
            qa_list = await self._resources.rag.spec_query(
                ids=[access_key], region_num=state.get("region_num")
            )
            if not qa_list:
                writer(
                    {"type": "warning", "content": f"未找到 access_key={access_key} 对应的 SOP 知识\n"}
                )
                return {"main_sop": "", "next_action": "FINISH"}

            main_sop = qa_list[0].get("answer") or ""
            writer({"type": "logs", "content": f"已提取 {access_key} 相关信息\n"})
            writer({"type": "logs", "content": f"main_sop: {main_sop} \n"})
            return {"main_sop": main_sop, "next_action": "EXECUTE"}
        except Exception as exc:
            logger.exception("整合 access_key=%s 相关信息时出错", access_key)
            writer({"type": "error", "content": f"整合 {access_key} 相关信息时出错: {exc}\n"})
            return {"main_sop": "", "next_action": "FINISH"}

    @staticmethod
    def _emit_test_hint(chunk: Dict[str, Any], writer) -> None:
        """TEST 模式下把关键工具命中转成可读提示，与原行为一致。"""
        if chunk.get("type") != "tool_monitor":
            return
        input_args = chunk.get("input_args") or {}
        tool_name = chunk.get("tool_name")
        if tool_name == "get_knowledge" and "access_key" in input_args:
            writer(
                {"type": "messages", "content": f"已加载id为 {input_args['access_key']} 的知识\n"}
            )
        if tool_name == "get_zhice_info" and "api_code" in input_args:
            writer(
                {
                    "type": "messages",
                    "content": f"已加载智策接口api_code为 {input_args['api_code']} 的用户信息\n",
                }
            )

    async def _node_execute(
        self, state: GraphState, config: Optional[RunnableConfig] = None
    ) -> Dict[str, Any]:
        writer = get_stream_writer()
        writer({"type": "logs", "content": "🚀 正在进入执行节点 _node_execute\n"})

        agent_input: Dict[str, Any] = {
            "user_query": state["user_query"],
            "additional_info": state.get("additional_info"),
            "zc_query_parameter": state.get("zc_query_parameter") or {},
            "nk_query_parameter": state.get("nk_query_parameter") or {},
            "main_sop": state.get("main_sop") or "",
            "needs_chart": False,
            "chart_type": 0,
            "chart_content": {},
            "resources": self._resources,
        }
        try:
            async for mode, chunk in self.executor_agent.astream(
                agent_input, stream_mode=["messages", "custom"]
            ):
                if mode == "custom":
                    if isinstance(chunk, dict) and chunk.get("type") in (
                        "tool_monitor",
                        "redirection",
                        "formTable",
                        "warning",
                        "error",
                    ):
                        writer(chunk)
                        if self._settings.run_mode == "TEST":
                            self._emit_test_hint(chunk, writer)
                elif mode == "messages":
                    token, _metadata = chunk
                    if isinstance(token, AIMessageChunk) and token.content:
                        writer({"type": "messages", "content": str(token.content)})

            return {"messages": HumanMessage(content="执行节点正常退出"), "next_action": "FINISH"}
        except Exception as exc:
            logger.exception("执行阶段出错")
            writer({"type": "error", "content": f"执行节点出错: {exc}\n"})
            return {"messages": HumanMessage(content=f"执行节点出错: {exc}"), "next_action": "FINISH"}

    def _build_graph(self) -> CompiledStateGraph:
        builder = StateGraph(GraphState)
        builder.add_node("integrate_info", self._node_integrate_info)
        builder.add_node("executor", self._node_execute)
        builder.add_edge(START, "integrate_info")

        def route_after_integrate_info(state: GraphState) -> str:
            return "executor" if state.get("next_action") == "EXECUTE" else END

        builder.add_conditional_edges(
            "integrate_info",
            route_after_integrate_info,
            {"executor": "executor", END: END},
        )
        builder.add_edge("executor", END)
        return builder.compile()

    async def astream(
        self,
        access_key: str,
        session_id: str,
        user_query: str,
        region_num: str,
        additional_info: Optional[str],
        zc_query_parameter: Dict[str, Any],
        nk_query_parameter: Dict[str, Any],
    ):
        initial_state: GraphState = {
            "access_key": access_key,
            "session_id": session_id,
            "user_query": user_query,
            "region_num": region_num,
            "additional_info": additional_info,
            "zc_query_parameter": zc_query_parameter or {},
            "nk_query_parameter": nk_query_parameter or {},
            "main_sop": "",
            "messages": [],
            "next_action": "EXTRACT",
            "resources": self._resources,
        }

        async for event in self.app.astream(initial_state, stream_mode="custom"):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
