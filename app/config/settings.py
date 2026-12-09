"""集中式配置：所有密钥与地址只来自环境变量 / .env，源码不内置任何凭据。"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RunMode = Literal["DEV", "TEST", "PROD"]

# 项目根 .env：用绝对路径，避免启动时 cwd 不在项目根导致配置读不到
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """字段名即环境变量名（大小写不敏感，例如 gbase_host <- GBASE_HOST）。"""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 应用
    run_mode: RunMode = "TEST"
    api_host: str = "0.0.0.0"
    api_port: int = 23335
    llm_health_check_on_startup: bool = False

    # LLM
    exec_llm_api_key: SecretStr = Field(...)
    exec_llm_base_url: str = Field(...)
    exec_llm_model_name: str = Field(...)
    exec_llm_temperature: float = 0.1
    llm_max_retries: int = 5
    http_request_timeout: int = 300
    max_tool_call_rounds: int = 20

    # 知识库 / 智策
    query_knowledge_by_ids_url: str = Field(...)
    user_info_api_url: str = Field(...)
    zhice_staff_no: str = "00000000"

    # GBase（实际被使用的单套连接池）
    gbase_host: str = Field(...)
    gbase_port: int = 5258
    gbase_user: str = Field(...)
    gbase_password: SecretStr = Field(...)
    gbase_db: str = "opera"

    # 能开：余额
    nk_balance_base_url: str = Field(...)
    nk_balance_client_id: str = Field(...)
    nk_balance_client_secret: SecretStr = Field(...)
    nk_balance_token_path: str = "/openapi/restOauth2Server/access_token"
    nk_balance_query_path: str = "/openapi/httpService/UserService"
    nk_balance_max_attempts: int = 3

    # 能开：包月费
    nk_baoyuefei_base_url: str = Field(...)
    nk_baoyuefei_client_id: str = Field(...)
    nk_baoyuefei_client_secret: SecretStr = Field(...)
    nk_baoyuefei_token_path: str = "/openapi/restOauth2Server/access_token"
    nk_baoyuefei_query_path: str = "/openapi/AccountService"
    nk_baoyuefei_max_attempts: int = 3


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内唯一配置实例；缺必填项会在首次调用时明确报错。"""
    return Settings()
