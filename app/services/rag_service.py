"""Milvus 知识库 query_by_ids 客户端，复用共享 httpx 客户端。"""
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger
from pydantic import BaseModel, Field


class QueryByIdsRequest(BaseModel):
    ids: List[str] = Field(...)
    collection_name: Optional[str] = None
    region_num: Optional[str] = None


class RAGService:
    def __init__(self, client: httpx.AsyncClient, url: str, *, default_timeout: float = 60.0):
        self._client = client
        self._url = url
        self._default_timeout = default_timeout

    async def spec_query(
        self,
        ids: List[str],
        collection_name: Optional[str] = None,
        region_num: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """按 ID 查知识，转换为下游使用的 QA 字典列表；失败返回空列表。"""
        if not ids:
            return []

        payload = QueryByIdsRequest(
            ids=[str(i) for i in ids],
            collection_name=collection_name,
            region_num=region_num,
        ).model_dump(exclude_none=True)

        try:
            response = await self._client.post(
                self._url, json=payload, timeout=timeout or self._default_timeout
            )
            response.raise_for_status()
            results = response.json().get("data") or []
        except httpx.HTTPStatusError as exc:
            logger.error(
                "RAG query_by_ids HTTP 错误 ids={} status={} body={}",
                ids,
                exc.response.status_code,
                exc.response.text,
            )
            return []
        except Exception:
            logger.exception("RAG query_by_ids 调用失败 ids={}", ids)
            return []

        qa_list: List[Dict[str, Any]] = []
        for idx, item in enumerate(results):
            if not isinstance(item, dict):
                continue
            metadata = dict(item.get("metadata") or {})  # 复制，避免污染原始响应
            answer = metadata.pop("content", "")
            qa_list.append(
                {
                    "index": idx + 1,
                    "access_key": str(item.get("id") or ""),
                    "question": item.get("text", ""),
                    "answer": answer,
                    "metadata": metadata,
                }
            )
        return qa_list
