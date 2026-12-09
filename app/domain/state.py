"""LangGraph / Agent 状态 Schema。resources 由工作流注入，供工具层依赖注入使用。"""
from typing import Annotated, Any, Dict, Literal, Optional, Sequence, TypedDict

from langchain.agents import AgentState
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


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
    resources: Any  # AppResources


class ExecutorCustomState(AgentState):
    user_query: str
    additional_info: Optional[str]
    zc_query_parameter: Dict[str, Any]
    nk_query_parameter: Dict[str, Any]
    main_sop: str
    needs_chart: bool
    chart_type: int
    chart_content: Dict[str, Any]
    resources: Any  # AppResources
