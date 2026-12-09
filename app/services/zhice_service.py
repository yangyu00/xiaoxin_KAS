"""智策中枢：请求体构造、HTTP 调用与图表数据转换。"""
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx

from app.domain.zhice_params import build_zhice_payload


class ZhiceError(RuntimeError):
    """智策上游返回业务错误。"""


@dataclass
class ZhiceResult:
    data: Any
    chart: Optional[Dict[str, Any]] = None
    chart_type: Optional[int] = None


def build_balance_chart(result: Any) -> Dict[str, Any]:
    """YESY_ZJYEBD：把余额变动列表重整成前端图表结构。"""
    chart: Dict[str, Any] = {
        "charts": {
            "name": "余额趋势变化图",
            "maxValue": None,
            "x": [],
            "y": [{"name": "余额", "data": []}],
        },
        "api_data": {},
    }
    if not isinstance(result, dict):
        return chart

    change_balance_list = result.get("CHANGE_BALANCE") or []
    if isinstance(change_balance_list, list):
        for row in change_balance_list:
            if not isinstance(row, dict):
                continue
            chart["charts"]["x"].append(row.get("日期"))
            chart["charts"]["y"][0]["data"].append(row.get("期初余额"))
        chart["api_data"]["CHANGE_BALANCE"] = change_balance_list
    return chart


class ZhiceService:
    def __init__(self, client: httpx.AsyncClient, url: str, staff_no: str):
        self._client = client
        self._url = url
        self._staff_no = staff_no

    async def query(self, api_code: str, params: Dict[str, Any]) -> ZhiceResult:
        payload = build_zhice_payload(
            api_code, params, staff_no=self._staff_no, prodid_fallback=str(params.get("prodid") or "")
        )
        response = await self._client.post(self._url, json=payload)
        response.raise_for_status()
        body = response.json()

        if str(body.get("code")) == "-1":
            raise ZhiceError(str(body.get("msg") or "智策上游返回失败"))

        result = body.get("result", {})
        if "YESY_ZJYEBD" in api_code:
            return ZhiceResult(data=result, chart=build_balance_chart(result), chart_type=2)
        return ZhiceResult(data=result)
