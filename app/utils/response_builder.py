"""非流式场景的统一响应结构（流式错误改由 SSE error 事件承载）。"""
from app.domain.dtos import AiAlgoResponseDTO


def build_success_response(session_id: str, result: str) -> AiAlgoResponseDTO:
    return AiAlgoResponseDTO(
        code=200,
        message="Success",
        data={"session_id": session_id, "result": result},
    )


def build_error_response(session_id: str, error_msg: str) -> AiAlgoResponseDTO:
    return AiAlgoResponseDTO(
        code=500,
        message=error_msg,
        data={"session_id": session_id},
    )
