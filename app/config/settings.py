import os
from pathlib import Path
from dotenv import load_dotenv

# 获取根目录
BASE_DIR = Path(__file__).resolve().parent.parent.parent
env_path = BASE_DIR / ".env"
load_dotenv(dotenv_path=env_path)


class RedisConfig:
    """Redis 配置类"""
    HOST = os.getenv("REDIS_HOST", "localhost")
    PORT = int(os.getenv("REDIS_PORT", 6379))
    DB = int(os.getenv("REDIS_DB", 0))
    PASSWORD = os.getenv("REDIS_PASSWORD", None)
    # 连接池配置
    MAX_CONNECTIONS = int(os.getenv("REDIS_MAX_CONNECTIONS", 10))
    # 默认过期时间（秒）
    DEFAULT_EXPIRE_SECONDS = int(os.getenv("REDIS_DEFAULT_EXPIRE", 1800))

class Config:
    REDIS: RedisConfig = RedisConfig()

    RUN_MODE = os.getenv("RUN_MODE")

    # --- 1. 模型配置  ---
    EXEC_LLM_API_KEY: str = os.getenv("EXEC_LLM_API_KEY")
    EXEC_LLM_BASE_URL: str = os.getenv("EXEC_LLM_BASE_URL")
    EXEC_LLM_MODEL_NAME: str = os.getenv("EXEC_LLM_MODEL_NAME")
    EXEC_LLM_TEMPERATURE: str = os.getenv("EXEC_LLM_TEMPERATURE", 0.1)

    LLM_MAX_RETRIES: int = 5

    # --- 2. 增加超时与重试配置 ---
    HTTP_REQUEST_TIMEOUT: int = 300
    MAX_TOOL_CALL_ROUNDS: int = 20

    # --- 3. 增加应用通用配置 ---
    API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT: int = int(os.getenv("API_PORT", 23335))

    USER_INFO_API_URL = os.getenv("USER_INFO_API_URL", "http://134.80.191.196:9910/api/rule/query")
    QUERY_KNOWLEDGE_BY_IDS_URL = os.getenv("QUERY_KNOWLEDGE_BY_IDS_URL",
                                           "http://134.84.22.224:33333/api/v1/milvus_op/vectors/query_by_ids")


# 全局实例
settings = Config()
