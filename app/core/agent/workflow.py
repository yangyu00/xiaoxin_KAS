"""LangGraph 工作流：integrate_info -> executor -> END，对外产出 SSE 事件。"""
import json
import logging
from typing import Any, Dict, Optional

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.config.settings import Settings
from app.core.agent.middleware import ExecutorMiddleware
from app.core.tools import TOOLS
from app.domain.state import GraphState
from app.infra.resources import AppResources

logger = logging.getLogger(__name__)


class MultiAPIWorkflow:
    def __init__(self, exec_llm_client: BaseChatModel, resources: AppResources, settings: Settings):
        self._resources = resources
        self._settings = settings
        self.executor_agent = self._build_executor_agent(exec_llm_client)
        self.app = self._build_graph()

    def _build_executor_agent(self, exec_llm_client: BaseChatModel) -> CompiledStateGraph:
        return create_agent(
            model=exec_llm_client,
            tools=TOOLS,
            middleware=[ExecutorMiddleware(self._settings)],
        )

    async def _node_integrate_info(self, state: GraphState) -> Dict[str, Any]:
        """按 access_key 取回主 SOP；main_sop 为 None 表示不进入执行节点。"""
        writer = get_stream_writer()
        writer({"type": "logs", "content": "🧠 正在进入信息整合节点 _node_integrate_info\n"})
        access_key = state.get("access_key") or ""
        if not access_key:
            writer({"type": "error", "content": "缺少 access_key，无法加载 SOP\n"})
            return {"main_sop": None}

        try:
            qa_list = await self._resources.rag.spec_query(
                ids=[access_key], region_num=state.get("region_num")
            )
            if not qa_list:
                writer(
                    {"type": "warning", "content": f"未找到 access_key={access_key} 对应的 SOP 知识\n"}
                )
                return {"main_sop": None}

            qa_item = qa_list[0]
            main_sop = qa_item.get("answer") or ""
            writer({"type": "logs", "content": f"已提取 {access_key} 相关信息\n"})
            writer({"type": "logs", "content": f"main_sop: {main_sop} \n"})
            return {"main_sop": main_sop, "sop_cache": {access_key: qa_item}}
        except Exception as exc:
            logger.exception("整合 access_key=%s 相关信息时出错", access_key)
            writer({"type": "error", "content": f"整合 {access_key} 相关信息时出错: {exc}\n"})
            return {"main_sop": None}

    async def _node_execute(self, state: GraphState) -> Dict[str, Any]:
        writer = get_stream_writer()
        writer({"type": "logs", "content": "🚀 正在进入执行节点 _node_execute\n"})

        agent_input: Dict[str, Any] = {
            "user_query": state["user_query"],
            "additional_info": state.get("additional_info"),
            "zc_query_parameter": state.get("zc_query_parameter") or {},
            "nk_query_parameter": state.get("nk_query_parameter") or {},
            "main_sop": state.get("main_sop") or "",
            "sop_cache": state.get("sop_cache") or {},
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
                elif mode == "messages":
                    token, _metadata = chunk
                    if isinstance(token, AIMessageChunk) and token.content:
                        writer({"type": "messages", "content": str(token.content)})
            return {}
        except Exception as exc:
            logger.exception("执行阶段出错")
            writer({"type": "error", "content": f"执行节点出错: {exc}\n"})
            return {}

    def _build_graph(self) -> CompiledStateGraph:
        builder = StateGraph(GraphState)
        builder.add_node("integrate_info", self._node_integrate_info)
        builder.add_node("executor", self._node_execute)
        builder.add_edge(START, "integrate_info")

        def route_after_integrate_info(state: GraphState) -> str:
            return "executor" if state.get("main_sop") is not None else END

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
            "main_sop": None,
            "sop_cache": {},
            "resources": self._resources,
        }

        async for event in self.app.astream(initial_state, stream_mode="custom"):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
