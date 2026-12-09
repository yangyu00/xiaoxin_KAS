"""get_nengkai_info：能开余额 / 包月费查询，subsid 走注入的连接池。"""
import logging
from datetime import datetime
from typing import Annotated

from langchain.tools import tool
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.core.tools.base.registry import tool_registry
from app.core.tools.base.result import tool_command
from app.infra.resources import AppResources
from app.services.nengkai.baoyuefei import extract_busiinfos, to_display

logger = logging.getLogger(__name__)


class NengkaiQueryArgs(BaseModel):
    api_name: str = Field(..., description="能开接口名称：balance / baoyuefei")


@tool_registry.register("executor_tools")
@tool(args_schema=NengkaiQueryArgs)
async def get_nengkai_info(
    api_name: str,
    state: Annotated[dict, InjectedState],
    tool_call_id: Annotated[str, InjectedToolCallId],
) -> Command:
    """调用能开 API 接口查询用户具体数据。"""
    resources: AppResources = state["resources"]
    nk_params = state.get("nk_query_parameter") or {}
    tel = str(nk_params.get("TELNUM") or "")
    if not tel:
        return tool_command(tool_call_id, error="缺少必要的 手机号 查询参数")

    try:
        if api_name == "balance":
            data = await resources.nengkai.query_balance(tel)
            return tool_command(tool_call_id, data=data)

        if api_name == "baoyuefei":
            cycle = str(nk_params.get("CYCLE") or datetime.now().replace(day=1).strftime("%Y%m%d"))
            subsid = await resources.gbase.fetch_subsid(tel)
            if not subsid:
                return tool_command(
                    tool_call_id, error=f"未能根据手机号 {tel} 查询到有效的 subsid"
                )
            raw = await resources.nengkai.query_baoyuefei(tel, subsid, cycle)
            items = extract_busiinfos(raw)
            return tool_command(
                tool_call_id,
                data=to_display(items),
                needs_chart=True,
                chart_type=3,
                chart_content=items,
            )

        # 原实现在此隐式返回 None，会让工具调用链路崩溃
        return tool_command(tool_call_id, error=f"不支持的能开接口名称：{api_name}")
    except Exception as exc:
        logger.exception("调用 get_nengkai_info 工具失败 api_name=%s", api_name)
        return tool_command(tool_call_id, error=f"调用 get_nengkai_info 工具获取数据失败：{exc}")
