"""LLM 客户端工厂：不在 import 时创建连接，参数全部来自 Settings。"""
from langchain_openai import ChatOpenAI

from app.config.settings import Settings


def build_exec_llm(settings: Settings) -> ChatOpenAI:
    return ChatOpenAI(
        base_url=settings.exec_llm_base_url,
        model=settings.exec_llm_model_name,
        api_key=settings.exec_llm_api_key.get_secret_value(),
        temperature=settings.exec_llm_temperature,
        timeout=settings.http_request_timeout,
        max_retries=settings.llm_max_retries,
        stream_options={"include_usage": True},
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
