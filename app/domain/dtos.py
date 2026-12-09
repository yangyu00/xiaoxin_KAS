"""对外 HTTP 契约模型。"""
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class AiAlgoRequestDTO(BaseModel):
    access_key: str = Field(..., description="主 SOP 对应的知识 ID")
    user_query: str = Field(..., description="用户问题")
    additional_info: Optional[str] = None
    zc_query_parameter: Dict[str, Any] = Field(default_factory=dict)
    nk_query_parameter: Dict[str, Any] = Field(default_factory=dict)
    session_id: str = ""
    region_num: str = ""


class AiAlgoResponseDTO(BaseModel):
    code: int
    message: str
    data: Dict[str, Any] = Field(default_factory=dict)
