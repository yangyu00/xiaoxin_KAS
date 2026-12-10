"""LangGraph / Agent 状态 Schema。resources 由工作流注入，供工具层依赖注入使用。"""
from typing import Any, Dict, Optional, TypedDict

from langchain.agents import AgentState


class GraphState(TypedDict):
    session_id: str
    access_key: str
    user_query: str
    additional_info: Optional[str]
    zc_query_parameter: Dict[str, Any]
    nk_query_parameter: Dict[str, Any]
    region_num: Optional[str]
    main_sop: Optional[str]
    # access_key -> 该次请求已取回的 QA 条目，供 get_knowledge 复用，避免重复查 RAG
    sop_cache: Dict[str, Any]
    resources: Any  # AppResources


class ExecutorCustomState(AgentState):
    user_query: str
    additional_info: Optional[str]
    zc_query_parameter: Dict[str, Any]
    nk_query_parameter: Dict[str, Any]
    main_sop: str
    sop_cache: Dict[str, Any]
    resources: Any  # AppResources
