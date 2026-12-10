"""get_zhice_info：智策中枢查询工具，图表事件由工具直接写出。"""
import logging
from typing import Annotated, Optional

from langchain.tools import tool
from langgraph.config import get_stream_writer
from langgraph.prebuilt import InjectedState
from pydantic import BaseModel, Field

from app.core.tools._json import dumps
from app.infra.resources import AppResources

logger = logging.getLogger(__name__)


class ZhiceQueryArgs(BaseModel):
    api_code: str = Field(..., description="接口编码，apiCode")
    operid: Optional[str] = Field("", description="工号")
    servnumber: Optional[str] = Field("", description="服务号码，即用户手机号")
    region: Optional[str] = Field("999", description="区域编码")
    starttime: Optional[str] = Field("", description="查询开始时间")
    endtime: Optional[str] = Field("", description="查询截至时间")
    time_tj: Optional[str] = Field("", description="停机时间")
    time_jf: Optional[str] = Field("", description="缴费时间")
    prodid: Optional[str] = Field("", description="产品ID编码")
    errinfo: Optional[str] = Field("", description="自定义错误信息")
    inv_id: Optional[str] = Field("", description="资源序号")
    cycle: Optional[str] = Field("", description="账期日期")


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
) -> str:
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
        # prodid 兜底只在此处做一次（LLM 传参优先），下游不再重复 fallback。
        "prodid": prodid or zc_params.get("prodid") or "",
        "errinfo": errinfo,
        "inv_id": inv_id,
        "cycle": cycle,
    }

    try:
        result = await resources.zhice.query(api_code, params)
        logger.info("智策接口调用完成 api_code=%s", api_code)
        if result.chart is not None:
            get_stream_writer()(
                {
                    "type": "formTable",
                    "answerType": result.chart_type or 0,
                    "content": result.chart,
                }
            )
        return dumps(result.data)
    except Exception as exc:
        logger.exception("调用 get_zhice_info 工具失败 api_code=%s", api_code)
        return dumps({"code": 1, "msg": f"调用 get_zhice_info 工具获取数据失败：{exc}"})
