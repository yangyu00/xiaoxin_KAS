"""能开 OAuth + 业务接口客户端，共享 httpx 客户端，凭据全部来自配置。"""
import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, Tuple

import httpx

from app.config.settings import Settings

logger = logging.getLogger(__name__)

# 协议常量：与部署环境无关，不再放进 Settings / .env
TOKEN_PATH = "/openapi/restOauth2Server/access_token"
MAX_ATTEMPTS = 3
BALANCE_API = ("/openapi/httpService/UserService", "qryAccBalance")
BAOYUEFEI_API = ("/openapi/AccountService", "BLARQryBillCallInfo")
# 上游未返回 expires_in 时的保守缓存时长（秒）；有则返回有效期提前 60 秒过期
TOKEN_FALLBACK_TTL = 600.0


@dataclass(frozen=True)
class Endpoint:
    base_url: str
    client_id: str
    client_secret: str
    query_path: str
    method: str
    token_path: str = TOKEN_PATH
    max_attempts: int = MAX_ATTEMPTS

    def url(self, path: str) -> str:
        return f"{self.base_url.rstrip('/')}{path}"


class NengkaiClient:
    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self._client = client
        # 两组凭据仍需按环境注入，但接口路径 / 重试次数由上面的常量统一提供
        self._balance = Endpoint(
            settings.nk_balance_base_url,
            settings.nk_balance_client_id,
            settings.nk_balance_client_secret.get_secret_value(),
            *BALANCE_API,
        )
        self._baoyuefei = Endpoint(
            settings.nk_baoyuefei_base_url,
            settings.nk_baoyuefei_client_id,
            settings.nk_baoyuefei_client_secret.get_secret_value(),
            *BAOYUEFEI_API,
        )
        # client_id -> (access_token, 过期时刻 monotonic)
        self._tokens: Dict[str, Tuple[str, float]] = {}

    async def _token(self, endpoint: Endpoint) -> str:
        now = time.monotonic()
        cached = self._tokens.get(endpoint.client_id)
        if cached and cached[1] > now:
            return cached[0]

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
        body = response.json() or {}
        token = body.get("access_token")
        if not token:
            raise RuntimeError("能开 OAuth 未返回 access_token")

        expires_in = body.get("expires_in")
        if expires_in is None:
            ttl = TOKEN_FALLBACK_TTL
        else:
            try:
                ttl = max(float(expires_in) - 60, 30)
            except (TypeError, ValueError):
                ttl = TOKEN_FALLBACK_TTL
        self._tokens[endpoint.client_id] = (str(token), now + ttl)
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

        self._tokens.pop(ep.client_id, None)  # 失败后不再复用可能已失效的 token
        raise RuntimeError(f"能开余额接口连续 {ep.max_attempts} 次未返回有效数据")

    async def query_baoyuefei(self, tel: str, subsid: str, cycle: str) -> Dict[str, Any]:
        ep = self._baoyuefei
        token = await self._token(ep)
        url = f"{ep.url(ep.query_path)}?method={ep.method}&access_token={token}"
        payload = {"TELNUM": str(tel), "SUBSID": str(subsid), "CYCLE": str(cycle)}
        headers = {"charset": "UTF-8", "Content-Type": "application/json"}

        # 与余额接口对称：原先只有余额会重试，包月费 once-shot 让 max_attempts 形同虚设
        for attempt in range(1, ep.max_attempts + 1):
            try:
                response = await self._client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
                if str(data.get("res_desc") or "").upper() == "SUCCESS":
                    return data
                logger.warning("能开包月费接口第 %s 次返回非成功：%s", attempt, data.get("res_desc"))
            except Exception as exc:
                logger.warning("能开包月费接口第 %s 次调用异常：%s", attempt, exc)
            if attempt < ep.max_attempts:
                await asyncio.sleep(min(0.5 * 2 ** (attempt - 1), 2.0))

        self._tokens.pop(ep.client_id, None)
        raise RuntimeError(f"能开包月费接口连续 {ep.max_attempts} 次未返回有效数据")
