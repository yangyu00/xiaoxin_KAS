"""集中式配置：所有密钥与地址只来自环境变量 / .env，源码不内置任何凭据。"""
import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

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
        # 保留 ignore：forbid 会把部署机 os.environ 里的无关系统变量也判为错误。
        # 拼错 / 遗留的键由 _warn_unknown_env_keys() 在启动时显式告警，不再静默吞掉。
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
    # SDK 层重试（仅网络/限流）；与提示词里的模型层 2 次业务重试、
    # 能开客户端 MAX_ATTEMPTS 次上游重试是三层独立机制，勿混为一谈。
    llm_max_retries: int = 5
    http_request_timeout: int = 300

    # 知识库 / 智策
    query_knowledge_by_ids_url: str = Field(...)
    user_info_api_url: str = Field(...)
    zhice_staff_no: str = "00000000"

    # GBase（实际被使用的单套连接池；端口与库名是协议常量，见 services/gbase.py）
    gbase_host: str = Field(...)
    gbase_user: str = Field(...)
    gbase_password: SecretStr = Field(...)

    # 能开：余额（路径 / 重试次数是协议常量，见 services/nengkai/client.py）
    nk_balance_base_url: str = Field(...)
    nk_balance_client_id: str = Field(...)
    nk_balance_client_secret: SecretStr = Field(...)

    # 能开：包月费
    nk_baoyuefei_base_url: str = Field(...)
    nk_baoyuefei_client_id: str = Field(...)
    nk_baoyuefei_client_secret: SecretStr = Field(...)


def _warn_unknown_env_keys() -> None:
    """extra="ignore" 会让拼错的键静默失效；这里在启动时把它们显式报出来。

    只校验 .env 文件，不扫描 os.environ——后者含大量与本项目无关的系统变量。
    """
    if not ENV_FILE.is_file():
        return
    known = {name.upper() for name in Settings.model_fields}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key = line.split("=", 1)[0].strip().upper()
        if key not in known:
            logger.warning("忽略未识别的配置键 %s：Settings 中无同名字段，请检查拼写或清理遗留键", key)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内唯一配置实例；缺必填项会在首次调用时明确报错。"""
    _warn_unknown_env_keys()
    return Settings()
