from langchain_openai import ChatOpenAI

from app.config.settings import settings

exec_llm_client = ChatOpenAI(
    base_url=settings.EXEC_LLM_BASE_URL,
    model=settings.EXEC_LLM_MODEL_NAME,
    api_key=settings.EXEC_LLM_API_KEY,
    temperature=settings.EXEC_LLM_TEMPERATURE,
    timeout=settings.HTTP_REQUEST_TIMEOUT,
    max_retries=settings.LLM_MAX_RETRIES,
    stream_options={"include_usage": True},
    extra_body={
        "chat_template_kwargs": {
            "enable_thinking": False
        }
    }
)
