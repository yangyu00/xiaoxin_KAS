import json
import logging
from datetime import datetime, timedelta
from typing import Optional, Annotated, Dict, Any

import httpx
from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field
from langchain.tools import tool

from app.config.settings import settings
from app.core.tools.base.registry import tool_registry

logger = logging.getLogger(__name__)
api_client = httpx.AsyncClient(timeout=300)


def _process_yesy_zjyebd(result: Dict[str, Any]) -> Dict[str, Any]:
    """
    专门处理 api_code 为 YESY_ZJYEBD 的返回数据，进行结构重整。
    Args:
        result: 从上游接口获取的原始数据。

    Returns:
        重整后的数据字典。
    """
    # 1. 初始化目标结构
    re_result = {
        "charts": {
            "name": "余额趋势变化图",
            "maxValue": None,
            "x": [],
            "y": [
                {
                    "name": "余额",
                    "data": []
                },
            ],
        },
        "api_data": {}
    }

    # 2. 根据逻辑填充数据
    change_balance_list = result.get('CHANGE_BALANCE', [])
    if isinstance(change_balance_list, list):
        for row in change_balance_list:
            re_result['charts']['x'].append(row.get('日期'))
            re_result['charts']['y'][0]['data'].append(row.get('期初余额'))
        # 将原始数据也存入 api_data
        re_result['api_data']['CHANGE_BALANCE'] = change_balance_list

    return re_result


# 1. 定义输入 Schema (BusinessInfo)
class BusinessInfo(BaseModel):
    """
    Input schema for calling get_zhice_info.
    """
    api_code: Optional[str] = Field(..., description="接口编码，apiCode")
    servnumber: Optional[str] = Field("", description="服务号码，即用户的手机号码。")
    operid: Optional[str] = Field("", description="工号")
    region: Optional[str] = Field("999", description="区域编码，如999、531")
    starttime: Optional[str] = Field("", description="查询开始时间")
    endtime: Optional[str] = Field("", description="查询截至时间")
    time_tj: Optional[str] = Field("", description="停机时间")
    time_jf: Optional[str] = Field("", description="缴费时间")
    prodid: Optional[str] = Field("", description="产品ID编码")
    errinfo: Optional[str] = Field("", description="自定义错误信息")
    inv_id: Optional[str] = Field("", description="资源序号")
    cycle: Optional[str] = Field("", description="账期日期")


# 2. 使用 @tool 装饰器定义工具
@tool_registry.register("executor_tools")
@tool(args_schema=BusinessInfo)
async def get_zhice_info(
        api_code: str,
        operid: str, servnumber: str, region: str,
        starttime: str, endtime: str, time_tj: str, time_jf: str,
        prodid: str, errinfo: str, inv_id: str, cycle: str,
        state: Annotated[dict, InjectedState],
        tool_call_id: Annotated[str, InjectedToolCallId]
) -> Command:
    """
    调用智策中枢API接口查询，用于获取用户的具体数据。
    """
    zc_query_parameter = state.get("zc_query_parameter", {})
    prodid = zc_query_parameter.get("prodid", "")

    # 针对特殊接口的时间参数重整
    # ① 余额变动接口, 查30天余额情况
    if api_code == "YESY_ZJYEBD":
        if not endtime:
            endtime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # 1. 将字符串解析为 datetime 对象
        dt = datetime.strptime(endtime, "%Y-%m-%d %H:%M:%S")
        # 2. 往前推30天，并格式化回字符串，直接覆盖原字典的值
        starttime = (dt - timedelta(days=30)).strftime("%Y-%m-%d 00:00:00")

    # ② 欠费不停机接口, 问题中未提及停机时间时，开始结束时间必须传空字符
    if api_code == "YYSY_QFBTJCX":
        if len(time_tj) != 8 or not time_tj.isdigit():
            starttime = ""
            endtime = ""
        else:
            # 仅当 time_tj 非空时，才执行时间解析与格式化
            try:
                parsed_time = datetime.strptime(time_tj, "%Y%m%d")
                starttime = parsed_time.strftime("%Y-%m-%d 00:00:00")
                endtime = parsed_time.strftime("%Y-%m-%d 23:59:59")
            except ValueError:
                starttime = ""
                endtime = ""

    # ③ 缴费不开机接口, 校验格式
    if api_code == "YESY_JFBKJCX":
        if len(time_jf) == 8 and time_jf.isdigit():
            try:
                datetime.strptime(time_jf, "%Y%m%d")
            except ValueError:
                time_jf = ""
                starttime = ""
                endtime = ""
        else:
            time_jf = ""
            starttime = ""
            endtime = ""

    payload = {
        "staffNo": "00000000",
        "apiCode": f"{api_code}",
        "businessInfo": {
            "operid": operid,
            "servnumber": servnumber,
            "region": region,
            "starttime": starttime,
            "endtime": endtime,
            "time_jf": time_jf,
            "prodid": prodid,
            "errinfo": errinfo,
            "inv_id": inv_id,
            "cycle": cycle

        }
    }

    logger.info(f"正在调用智策中枢信息接口...")
    logger.info(f"接口参数为 {payload}")

    try:
        response = await api_client.post(settings.USER_INFO_API_URL, json=payload)
        response.raise_for_status()
        result = response.json()
        if result["code"] == "-1":
            error_content = json.dumps(
                {"code": -1, "msg": f"调用 get_zhice_info 工具获取数据失败：：{result['msg']}"},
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

        if "YESY_ZJYEBD" in api_code:
            return Command(
                update={
                    "needs_chart": True,
                    "chart_type": 2,
                    "chart_content": _process_yesy_zjyebd(result["result"]),
                    "messages": [
                        ToolMessage(
                            content=json.dumps(result["result"], ensure_ascii=False, indent=2),
                            tool_call_id=tool_call_id
                        )
                    ]
                }
            )

        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=json.dumps(result["result"], ensure_ascii=False, indent=2),
                        tool_call_id=tool_call_id
                    )
                ]
            }
        )

    except Exception as e:
        error_content = json.dumps(
            {"code": 1, "msg": f"调用 get_zhice_info 工具获取数据失败：：{str(e)}"},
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
