"""invoke_agent：由中间件拦截并 jump_to end，工具本身只回传智能体名称。"""
from typing import Literal

from langchain.tools import tool
from pydantic import BaseModel, Field

from app.core.tools.base.registry import tool_registry

AgentName = Literal["账单智能体", "余额溯源智能体", "家庭宽带智能体"]


class InvokeAgentArgs(BaseModel):
    agent_name: AgentName = Field(..., description="智能体名称，必须是预定义的几种之一")


@tool_registry.register("executor_tools")
@tool(args_schema=InvokeAgentArgs)
async def invoke_agent(agent_name: AgentName) -> str:
    """调用指定智能体查询用户具体业务数据（仅限 SOP 明确指定的名称）。"""
    return agent_name
