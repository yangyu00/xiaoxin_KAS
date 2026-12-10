"""GBase（MySQL 协议）连接池，凭据来自 Settings，替代原两套硬编码连接。"""
from typing import Optional

import aiomysql

from app.config.settings import Settings

# 协议常量，不随部署环境变化，不再作为配置键外置
PORT = 5258
DB = "opera"


class GBasePool:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._pool: Optional[aiomysql.Pool] = None

    async def start(self) -> "GBasePool":
        self._pool = await aiomysql.create_pool(
            host=self._settings.gbase_host,
            port=PORT,
            user=self._settings.gbase_user,
            password=self._settings.gbase_password.get_secret_value(),
            db=DB,
            charset="utf8mb4",
            cursorclass=aiomysql.DictCursor,
            autocommit=True,
        )
        return self

    async def fetch_subsid(self, tel: str) -> Optional[str]:
        """按手机号查有效 subsid；替代原 get_subsid_by_tel 的反向 import。"""
        if self._pool is None:
            raise RuntimeError("GBase 连接池未初始化")
        async with self._pool.acquire() as conn:
            async with conn.cursor() as cursor:
                await cursor.execute(
                    "SELECT subsid FROM subscriber WHERE servnumber=%s AND active='1'", (tel,)
                )
                row = await cursor.fetchone()
        subsid = row.get("subsid") if isinstance(row, dict) else None
        return str(subsid) if subsid else None

    async def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            await self._pool.wait_closed()
            self._pool = None
