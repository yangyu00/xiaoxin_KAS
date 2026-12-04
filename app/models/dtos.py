from pydantic import BaseModel
from typing import Dict, Any, Optional


class AiAlgoRequestDTO(BaseModel):
    access_key: str
    user_query: str
    additional_info: Optional[str]
    zc_query_parameter: Dict[str, Any]
    nk_query_parameter: Dict[str, Any]
    session_id: Optional[str] = ""
    region_num: Optional[str] = ""


class AiAlgoResponseDTO(BaseModel):
    code: int
    message: str
    data: Dict[str, Any] = None
