"""get_zhice_info：智策中枢查询工具，参数归一化在 domain 层完成。"""
import logging
from typing import Annotated, Optional

from langchain.tools import tool
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.core.tools.base.registry import tool_registry
from app.core.tools.base.result import tool_command
from app.infra.resources import AppResources

logger = logging.getLogger(__name__)


class ZhiceQueryArgs(BaseModel):
    api_code: str = Field(..., description="接口编码，apiCode")
    servnumber: Optional[str] = Field("", description="服务号码，即用户手机号")
    operid: Optional[str] = Field("", description="工号")
    region: Optional[str] = Field("999", description="区域编码")
    starttime: Optional[str] = Field("", description="查询开始时间")
    endtime: Optional[str] = Field("", description="查询截至时间")
    time_tj: Optional[str] = Field("", description="停机时间")
    time_jf: Optional[str] = Field("", description="缴费时间")
    prodid: Optional[str] = Field("", description="产品ID编码")
    errinfo: Optional[str] = Field("", description="自定义错误信息")
    inv_id: Optional[str] = Field("", description="资源序号")
    cycle: Optional[str] = Field("", description="账期日期")


@tool_registry.register("executor_tools")
@tool(args_schema=ZhiceQueryArgs)
async def get_zhice_info(
    api_code: str,
    operid: str,
    servnumber: str,
    region: str,
    starttime: str,
    endtime: str,
    time_tj: str,
    time_jf: str,
    prodid: str,
    errinfo: str,
    inv_id: str,
    cycle: str,
    state: Annotated[dict, InjectedState],
    tool_call_id: Annotated[str, InjectedToolCallId],
) -> Command:
    """调用智策中枢 API 查询用户具体数据。"""
    resources: AppResources = state["resources"]
    zc_params = state.get("zc_query_parameter") or {}
    params = {
        "operid": operid,
        "servnumber": servnumber,
        "region": region,
        "starttime": starttime,
        "endtime": endtime,
        "time_tj": time_tj,
        "time_jf": time_jf,
        # LLM 传参优先，预提取参数仅作兜底（原实现无条件覆盖）
        "prodid": prodid or zc_params.get("prodid") or "",
        "errinfo": errinfo,
        "inv_id": inv_id,
        "cycle": cycle,
    }

    try:
        result = await resources.zhice.query(api_code, params)
        logger.info("智策接口调用完成 api_code=%s", api_code)
        return tool_command(
            tool_call_id,
            payload=result.data,
            needs_chart=result.chart is not None,
            chart_type=result.chart_type or 0,
            chart_content=result.chart,
        )
    except Exception as exc:
        logger.exception("调用 get_zhice_info 工具失败 api_code=%s", api_code)
        return tool_command(tool_call_id, error=f"调用 get_zhice_info 工具获取数据失败：{exc}")
