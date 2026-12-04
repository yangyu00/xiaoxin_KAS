import logging

from typing import Literal
import httpx
from pydantic import BaseModel, Field
from langchain.tools import tool

from app.core.tools.base.registry import tool_registry

logger = logging.getLogger(__name__)
api_client = httpx.AsyncClient(timeout=300)


# 1. 定义输入 Schema (BusinessInfo)
class BusinessInfo(BaseModel):
    """
    Input schema for calling invoke_agent.
    """
    agent_name: Literal[
        "账单智能体",
        "余额溯源智能体",
        "家庭宽带智能体"
    ] = Field(..., description="智能体名称，必须是预定义的几种之一。")


# 2. 使用 @tool 装饰器定义工具
@tool_registry.register("executor_tools")
@tool(args_schema=BusinessInfo)
async def invoke_agent(agent_name: Literal["账单智能体", "余额溯源智能体", "家庭宽带智能体"]) -> str:
    """
    调用指定智能体查询用户的具体业务数据。

    Args:
        agent_name: 必须是'账单智能体', '余额溯源智能体', '家庭宽带智能体' 中的一个。
    """
    return agent_name
