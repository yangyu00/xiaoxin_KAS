"""对外路由：保持 /multi_api 的 SSE 契约，新增 /health。"""
import logging
from typing import Any, Dict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.domain.dtos import AiAlgoRequestDTO
from app.utils.response_builder import build_error_response

logger = logging.getLogger(__name__)
router = APIRouter()


def _workflow(request: Request):
    workflow = getattr(request.app.state, "workflow", None)
    if workflow is None:
        raise RuntimeError("Workflow 未初始化，服务尚未就绪")
    return workflow


@router.post("/multi_api")
async def multi_api(payload: AiAlgoRequestDTO, request: Request) -> Any:
    try:
        workflow = _workflow(request)
    except RuntimeError as exc:
        return JSONResponse(
            status_code=503,
            content=build_error_response(payload.session_id, str(exc)).model_dump(),
        )

    logger.info(
        "收到 /multi_api 请求 session_id=%s access_key=%s",
        payload.session_id,
        payload.access_key,
    )

    headers: Dict[str, str] = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        workflow.astream(
            access_key=payload.access_key,
            session_id=payload.session_id,
            user_query=payload.user_query,
            region_num=payload.region_num or "999",
            additional_info=payload.additional_info,
            zc_query_parameter=payload.zc_query_parameter,
            nk_query_parameter=payload.nk_query_parameter,
        ),
        media_type="text/event-stream",
        headers=headers,
    )


@router.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}
