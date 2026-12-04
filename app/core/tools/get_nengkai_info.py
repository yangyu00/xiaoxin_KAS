import json
import logging
from datetime import datetime
from typing import Optional, Annotated

import httpx
from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field
from langchain.tools import tool

from app.core.tools.base.registry import tool_registry
from app.services.nengkai.get_baoyuefei_data import get_baoyuefei_data, get_subsid_by_tel
from app.services.nengkai.get_balance_data import get_balance_data

logger = logging.getLogger(__name__)
api_client = httpx.AsyncClient(timeout=300)


# 1. 定义输入 Schema (BusinessInfo)
class BusinessInfo(BaseModel):
    """
    Input schema for calling get_nengkai_info.
    """
    api_name: Optional[str] = Field(..., description="能开接口名称")


# 2. 使用 @tool 装饰器定义工具
@tool_registry.register("executor_tools")
@tool(args_schema=BusinessInfo)
async def get_nengkai_info(api_name: str,
                           state: Annotated[dict, InjectedState],
                           tool_call_id: Annotated[str, InjectedToolCallId]) -> Command:
    """
    调用能开API接口查询，用于获取用户的具体数据。
    """

    nk_query_parameter = state.get("nk_query_parameter", {})
    logger.info(f"正在调用能开接口...")
    logger.info(f"能开接口参数为 {nk_query_parameter}")

    try:
        tel = nk_query_parameter.get("TELNUM")
        if not tel:
            return Command(
                update={
                    "needs_chart": False,
                    "messages": [
                        ToolMessage(
                            content=json.dumps({"code": 1, "msg": "缺少必要的 手机号 查询参数"},
                                               ensure_ascii=False, indent=2),
                            tool_call_id=tool_call_id
                        )
                    ]
                }
            )

        if api_name == "baoyuefei":
            # 1. 从 state 中获取基础查询参数
            cycle = nk_query_parameter.get("CYCLE")
            if not cycle:
                now = datetime.now()
                # 构造当月1号的日期对象
                first_day_of_month = datetime(now.year, now.month, 1)
                cycle = first_day_of_month.strftime('%Y%m%d')

            # 2. 通过手机号查询 subsid
            logger.info(f"正在通过手机号 {tel} 查询 subsid...")
            subsid = await get_subsid_by_tel(tel)

            if not subsid:
                return Command(
                    update={
                        "needs_chart": False,
                        "messages": [
                            ToolMessage(
                                content=json.dumps({"code": 1, "msg": f"未能根据手机号 {tel} 查询到有效的 subsid"},
                                                   ensure_ascii=False, indent=2),
                                tool_call_id=tool_call_id
                            )
                        ]
                    }
                )

            logger.info(f"查询到 subsid: {subsid}")

            # 3. 调用主函数获取包月费数据
            data, pprint_data = await get_baoyuefei_data(tel, subsid, cycle)

            return Command(
                update={
                    # 更新你的自定义状态
                    "needs_chart": True,
                    "chart_type": 3,
                    "chart_content": data,
                    "messages": [
                        ToolMessage(
                            content=json.dumps({"code": 0, "msg": "success", "data": pprint_data},
                                               ensure_ascii=False, indent=2),
                            tool_call_id=tool_call_id
                        )
                    ]
                }
            )

        if api_name == "balance":
            data = await get_balance_data(tel)
            return Command(
                update={
                    "messages": [
                        ToolMessage(
                            content=json.dumps({"code": 0, "msg": "success", "data": data},
                                               ensure_ascii=False, indent=2),
                            tool_call_id=tool_call_id
                        )
                    ]
                }
            )

    except Exception as e:
        error_content = json.dumps(
            {"code": 1, "msg": f"调用 get_nengkai_info 工具获取数据失败：：{str(e)}"},
            ensure_ascii=False,
            indent=2
        )
        return Command(
            update={
                "needs_chart": False,
                "messages": [
                    ToolMessage(
                        content=error_content,
                        tool_call_id=tool_call_id
                    )
                ]
            }
        )
