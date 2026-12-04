import json
import logging
from typing import Annotated, Dict, Optional, Sequence, TypedDict, Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ToolRetryMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, AnyMessage, AIMessageChunk
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph

from app.config.settings import settings
from app.core.agent.middleware.executor_middleware import ExecutorMiddleware
from app.core.tools.base.registry import tool_registry
from app.services.rag_service import RAGService

logger = logging.getLogger(__name__)


# ==================================================
# 1. 定义 State Schema (保持不变)
# ==================================================
class GraphState(TypedDict):
    session_id: str
    access_key: str
    user_query: str
    additional_info: Optional[str]
    zc_query_parameter: Dict[str, Any]
    nk_query_parameter: Dict[str, Any]
    region_num: Optional[str]
    main_sop: str
    messages: Annotated[Sequence[AnyMessage], add_messages]
    next_action: Literal["EXTRACT", "EXECUTE", "FINISH"]


class MultiAPIWorkflow:
    def __init__(self, exec_llm_client: BaseChatModel):

        self.exec_llm_client = exec_llm_client
        self.executor_agent = self._build_executor_agent()
        self.app = self._build_graph()

    def _build_executor_agent(self) -> CompiledStateGraph:
        # 创建 Agent
        executor_agent = create_agent(
            model=self.exec_llm_client,
            tools=tool_registry.get_all_tools("executor_tools"),
            middleware=[
                ExecutorMiddleware(),
                ToolRetryMiddleware(
                    max_retries=3,  # 最多重试 3 次
                    backoff_factor=2.0,  # 指数回退乘数
                    initial_delay=1.0,  # 从 1 秒延迟开始
                    max_delay=20.0,  # 将延迟上限设置为 60 秒
                    jitter=True,  # 添加随机抖动以避免“惊群”问题
                )
            ],
        )

        return executor_agent

    # ==================================================
    # 3. 定义 Nodes (核心逻辑单元)
    # ==================================================
    async def _node_integrate_info(self, state: GraphState) -> Dict:
        """节点1：抽取手机号、区域编码、受理日期等信息 """
        rag_service = RAGService()
        writer = get_stream_writer()
        writer({"type": "logs", "content": "🧠 正在进入信息整合节点 _node_integrate_info\n"})
        access_key = state['access_key']
        if not access_key:
            writer({"type": "logs", "content": f"❌ 缺少 access_key \n"})
        try:
            qa_list = await rag_service.spec_query(ids=[access_key])
            main_sop = qa_list[0].get("answer", "")

            writer({"type": "logs", "content": f"已提取 {access_key} 相关信息\n"})
            writer({"type": "logs", "content": f"main_sop: {main_sop} \n"})

            return {
                "main_sop": main_sop,
                "next_action": "EXECUTE"
            }
        except Exception as e:
            writer({"type": "logs", "content": f"❌ 整合 {access_key} 相关信息时出错: {e}\n"})
            return {
                "main_sop": "",
                "next_action": "FINISH"
            }
        finally:
            # 关闭客户端连接
            await rag_service.close()

    async def _node_execute(self, state: GraphState, config: Optional[RunnableConfig] = None) -> Dict:
        """
        节点3：执行排查任务
        """
        writer = get_stream_writer()
        writer({"type": "logs", "content": "🚀 正在进入执行节点 _node_execute\n"})

        try:
            async for mode, chunk in self.executor_agent.astream(
                    {
                        "user_query": state["user_query"],
                        "additional_info": state["additional_info"],
                        "zc_query_parameter": state["zc_query_parameter"],
                        "nk_query_parameter": state["nk_query_parameter"],
                        "main_sop": state["main_sop"],
                        "needs_chart": False,
                        "chart_type": 0,
                        "chart_content": {}
                    },
                    stream_mode=["messages", "custom"],
            ):
                # 1. 处理自定义事件（如 tool_monitor）
                if mode == "custom":
                    if isinstance(chunk, dict) and chunk.get("type") in ["tool_monitor", "redirection", "formTable",
                                                                         "warning"]:
                        writer(chunk)  # 透传给外层

                        if settings.RUN_MODE == "TEST" and chunk.get("type") == "tool_monitor":
                            if chunk.get("tool_name") == "get_knowledge" and "access_key" in chunk.get("input_args",
                                                                                                       {}).keys():
                                input_args = chunk.get("input_args", {})
                                access_key = input_args.get("access_key")
                                writer({"type": "messages", "content": f"已加载id为 {access_key} 的知识\n"})
                            if chunk.get("tool_name") == "get_zhice_info" and "api_code" in chunk.get("input_args",
                                                                                                      {}).keys():
                                input_args = chunk.get("input_args", {})
                                api_code = input_args.get("api_code")
                                writer({"type": "messages",
                                        "content": f"已加载智策接口api_code为 {api_code} 的用户信息\n"})
                # 2. 处理 LLM 的 Token 流
                elif mode == "messages":
                    token, metadata = chunk
                    if isinstance(token, AIMessageChunk) and token.content:
                        writer({"type": "messages", "content": f"{token.content}"})

            return {
                "messages": HumanMessage(content="执行节点正常退出"),
                "next_action": "FINISH"
            }

        except Exception as e:
            logger.error(f"❌ 执行阶段出错: {e}")
            return {
                "messages": HumanMessage(content=f"执行节点出错: {str(e)}"),
                "next_action": "FINISH"
            }

    # ==================================================
    # 4. 构建 Graph (保持不变)
    # ==================================================
    def _build_graph(self):
        builder = StateGraph(GraphState)
        builder.add_node("integrate_info", self._node_integrate_info)
        builder.add_node("executor", self._node_execute)

        builder.add_edge(START, "integrate_info")

        def route_after_integrate_info(state: GraphState) -> str:
            if state.get("next_action") == "EXECUTE":
                return "executor"

            return END

        builder.add_conditional_edges(
            "integrate_info",
            route_after_integrate_info,
            {
                "executor": "executor",
                END: END
            }
        )
        builder.add_edge("executor", END)

        return builder.compile()

    async def astream(self, access_key, session_id, user_query, region_num, additional_info,
                      zc_query_parameter, nk_query_parameter):
        initial_state: GraphState = {
            "access_key": access_key,
            "session_id": session_id,
            "user_query": user_query,
            "region_num": region_num,
            "additional_info": additional_info,
            "zc_query_parameter": zc_query_parameter,
            "nk_query_parameter": nk_query_parameter,
            "main_sop": "",
            "messages": [],
            "next_action": "EXTRACT",
        }

        async for event in self.app.astream(initial_state, stream_mode="custom"):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        yield "data: [DONE]\n\n"
