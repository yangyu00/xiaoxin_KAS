"""AppResources：lifespan 创建一次，经 app.state / Agent state 注入，统一关闭。"""
from dataclasses import dataclass

import httpx

from app.config.settings import Settings
from app.services.gbase import GBasePool
from app.services.nengkai.client import NengkaiClient
from app.services.rag_service import RAGService
from app.services.zhice_service import ZhiceService


@dataclass
class AppResources:
    settings: Settings
    http: httpx.AsyncClient
    rag: RAGService
    zhice: ZhiceService
    nengkai: NengkaiClient
    gbase: GBasePool

    @classmethod
    async def create(cls, settings: Settings) -> "AppResources":
        http = httpx.AsyncClient(timeout=float(settings.http_request_timeout))
        gbase = await GBasePool(settings).start()
        return cls(
            settings=settings,
            http=http,
            rag=RAGService(http, settings.query_knowledge_by_ids_url),
            zhice=ZhiceService(http, settings.user_info_api_url, settings.zhice_staff_no),
            nengkai=NengkaiClient(http, settings),
            gbase=gbase,
        )

    async def aclose(self) -> None:
        await self.gbase.close()
        await self.http.aclose()
