"""get_knowledge：按 ID 取动态 SOP，并按元数据规则决定是否追加下一步指令。"""
import logging
from typing import Annotated

from langchain.tools import tool
from langgraph.prebuilt import InjectedState
from pydantic import BaseModel, Field

from app.core.knowledge_rules import check_match, parse_condition
from app.core.tools._json import dumps
from app.infra.resources import AppResources

logger = logging.getLogger(__name__)


class KnowledgeQueryArgs(BaseModel):
    access_key: str = Field("", description="知识 id")


@tool(args_schema=KnowledgeQueryArgs)
async def get_knowledge(access_key: str, state: Annotated[dict, InjectedState]) -> str:
    """调用后端接口查询知识 id 对应的信息与下一步行动指令。"""
    resources: AppResources = state["resources"]
    user_query = state.get("user_query") or ""

    # 主 SOP 已在 integrate_info 节点按同一个 access_key 取过，直接复用，
    # 避免 SOP 要求「再查本 ID」时对 RAG 发一次完全相同的请求。
    cached = (state.get("sop_cache") or {}).get(access_key)
    try:
        if cached is not None:
            logger.info("复用已取回的知识 access_key=%s", access_key)
            qa_list = [cached]
        else:
            logger.info("正在调用知识查询接口 access_key=%s", access_key)
            qa_list = await resources.rag.spec_query(
                ids=[access_key], region_num=state.get("region_num")
            )
        if not qa_list:
            return dumps({"code": 1, "msg": "未找到相关知识信息"})

        qa_item = qa_list[0]
        response_data = {"knowledge": qa_item.get("answer") or ""}
        metadata = qa_item.get("metadata") or {}

        pass_condition_str = metadata.get("接口关键匹配") or ""
        stop_condition_str = metadata.get("接口停止匹配") or ""
        if pass_condition_str or stop_condition_str:
            if check_match(user_query, parse_condition(stop_condition_str)):
                return dumps(response_data)
            if pass_condition_str and not check_match(user_query, parse_condition(pass_condition_str)):
                return dumps(response_data)

        query_interface = metadata.get("查询sql/接口") or ""
        if query_interface.startswith("接口-"):
            response_data.update(
                action="call_tool",
                tool_to_call="get_zhice_info",
                tool_parameters={"api_code": query_interface.removeprefix("接口-")},
            )
        elif query_interface.startswith("能开-"):
            response_data.update(
                action="call_tool",
                tool_to_call="get_nengkai_info",
                tool_parameters={"api_name": query_interface.removeprefix("能开-")},
            )
        return dumps(response_data)
    except Exception as exc:
        logger.exception("调用 get_knowledge 工具失败 access_key=%s", access_key)
        return dumps({"code": 1, "msg": f"调用 get_knowledge 工具获取数据失败：{exc}"})
