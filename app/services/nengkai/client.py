"""能开 OAuth + 业务接口客户端，共享 httpx 客户端，凭据全部来自配置。"""
import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Dict

import httpx

from app.config.settings import Settings

logger = logging.getLogger(__name__)


class NengkaiError(RuntimeError):
    """能开接口调用失败。"""


@dataclass(frozen=True)
class Endpoint:
    base_url: str
    client_id: str
    client_secret: str
    token_path: str
    query_path: str
    method: str
    max_attempts: int = 3

    def url(self, path: str) -> str:
        return f"{self.base_url.rstrip('/')}{path}"


class NengkaiClient:
    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self._client = client
        self._balance = Endpoint(
            base_url=settings.nk_balance_base_url,
            client_id=settings.nk_balance_client_id,
            client_secret=settings.nk_balance_client_secret.get_secret_value(),
            token_path=settings.nk_balance_token_path,
            query_path=settings.nk_balance_query_path,
            method="qryAccBalance",
            max_attempts=settings.nk_balance_max_attempts,
        )
        self._baoyuefei = Endpoint(
            base_url=settings.nk_baoyuefei_base_url,
            client_id=settings.nk_baoyuefei_client_id,
            client_secret=settings.nk_baoyuefei_client_secret.get_secret_value(),
            token_path=settings.nk_baoyuefei_token_path,
            query_path=settings.nk_baoyuefei_query_path,
            method="BLARQryBillCallInfo",
            max_attempts=settings.nk_baoyuefei_max_attempts,
        )

    async def _token(self, endpoint: Endpoint) -> str:
        response = await self._client.post(
            endpoint.url(endpoint.token_path),
            data={
                "grant_type": "client_credentials",
                "client_id": endpoint.client_id,
                "client_secret": endpoint.client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
        token = (response.json() or {}).get("access_token")
        if not token:
            raise NengkaiError("能开 OAuth 未返回 access_token")
        return str(token)

    async def query_balance(self, tel: str) -> Dict[str, Any]:
        ep = self._balance
        token = await self._token(ep)
        url = (
            f"{ep.url(ep.query_path)}?access_token={token}"
            f"&method={ep.method}&format=json"
        )
        payload = {"TELNUM": str(tel), "VERSION": "1.0.0"}
        headers = {
            "Content-Type": "application/json; charset=gbk",
            "Accept-Encoding": "gzip, deflate",
        }

        for attempt in range(1, ep.max_attempts + 1):
            try:
                response = await self._client.post(url, json=payload, timeout=5.0, headers=headers)
                data = response.json()
                if data.get("res_code") == "0" and data.get("res_desc") == "Success":
                    return data.get("result") or {}
                if data.get("res_code") == "966085" and "销户" in str(data.get("res_desc") or ""):
                    return data
                logger.warning("能开余额接口第 %s 次返回非成功：%s", attempt, data.get("res_desc"))
            except Exception as exc:
                logger.warning("能开余额接口第 %s 次调用异常：%s", attempt, exc)
            if attempt < ep.max_attempts:
                await asyncio.sleep(min(0.5 * 2 ** (attempt - 1), 2.0))

        raise NengkaiError(f"能开余额接口连续 {ep.max_attempts} 次未返回有效数据")

    async def query_baoyuefei(self, tel: str, subsid: str, cycle: str) -> Dict[str, Any]:
        ep = self._baoyuefei
        token = await self._token(ep)
        url = f"{ep.url(ep.query_path)}?method={ep.method}&access_token={token}"
        response = await self._client.post(
            url,
            json={"TELNUM": str(tel), "SUBSID": str(subsid), "CYCLE": str(cycle)},
            headers={"charset": "UTF-8", "Content-Type": "application/json"},
        )
        response.raise_for_status()
        data = response.json()
        if str(data.get("res_desc") or "").upper() != "SUCCESS":
            raise NengkaiError(f"能开包月费接口返回失败：{data.get('res_desc')}")
        return data
