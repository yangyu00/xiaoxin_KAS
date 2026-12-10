"""get_nengkai_info：能开余额 / 包月费查询，图表事件由工具直接写出。"""
import logging
from datetime import datetime
from typing import Annotated

from langchain.tools import tool
from langgraph.config import get_stream_writer
from langgraph.prebuilt import InjectedState
from pydantic import BaseModel, Field

from app.core.tools._json import dumps
from app.infra.resources import AppResources
from app.services.nengkai.baoyuefei import extract_busiinfos, to_display

logger = logging.getLogger(__name__)


class NengkaiQueryArgs(BaseModel):
    api_name: str = Field(..., description="能开接口名称：balance / baoyuefei")


@tool(args_schema=NengkaiQueryArgs)
async def get_nengkai_info(api_name: str, state: Annotated[dict, InjectedState]) -> str:
    """调用能开 API 接口查询用户具体数据。api_name 为 balance 或 baoyuefei。"""
    resources: AppResources = state["resources"]
    nk_params = state.get("nk_query_parameter") or {}
    tel = str(nk_params.get("TELNUM") or "")
    if not tel:
        return dumps({"code": 1, "msg": "缺少必要的 手机号 查询参数"})

    try:
        if api_name == "balance":
            data = await resources.nengkai.query_balance(tel)
            return dumps({"code": 0, "msg": "success", "data": data})

        if api_name == "baoyuefei":
            cycle = str(nk_params.get("CYCLE") or datetime.now().replace(day=1).strftime("%Y%m%d"))
            subsid = await resources.gbase.fetch_subsid(tel)
            if not subsid:
                return dumps({"code": 1, "msg": f"未能根据手机号 {tel} 查询到有效的 subsid"})
            raw = await resources.nengkai.query_baoyuefei(tel, subsid, cycle)
            items = extract_busiinfos(raw)
            get_stream_writer()({"type": "formTable", "answerType": 3, "content": items})
            return dumps({"code": 0, "msg": "success", "data": to_display(items)})

        return dumps({"code": 1, "msg": f"不支持的能开接口名称：{api_name}"})
    except Exception as exc:
        logger.exception("调用 get_nengkai_info 工具失败 api_name=%s", api_name)
        return dumps({"code": 1, "msg": f"调用 get_nengkai_info 工具获取数据失败：{exc}"})
