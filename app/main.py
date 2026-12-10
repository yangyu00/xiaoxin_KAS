"""应用入口：app factory + lifespan 资源装配，不再使用模块级 global。"""
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

import uvicorn
from fastapi import FastAPI
from langchain_openai import ChatOpenAI

from app.api.routes import router
from app.config.settings import get_settings
from app.core.agent.workflow import MultiAPIWorkflow
from app.infra.resources import AppResources

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    resources: Optional[AppResources] = None
    logger.info("🚀 应用启动 run_mode=%s", settings.run_mode)
    try:
        resources = await AppResources.create(settings)
        app.state.resources = resources

        llm = ChatOpenAI(
            base_url=settings.exec_llm_base_url,
            model=settings.exec_llm_model_name,
            api_key=settings.exec_llm_api_key.get_secret_value(),
            temperature=settings.exec_llm_temperature,
            timeout=settings.http_request_timeout,
            # 重试共三层，互不覆盖：此处为 SDK 网络层；提示词里是模型层业务重试（≤2 次）；
            # 能开客户端里是上游接口层（MAX_ATTEMPTS）。不要在工具层再加一层。
            max_retries=settings.llm_max_retries,
            stream_options={"include_usage": True},
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        if settings.llm_health_check_on_startup:
            await llm.ainvoke([("human", "你好")])
            logger.info("✅ LLM 健康检查通过")

        app.state.workflow = MultiAPIWorkflow(llm, resources, settings)
        logger.info("✅ Workflow 初始化完成")
        yield
    except Exception:
        logger.critical("❌ 应用启动失败", exc_info=True)
        raise
    finally:
        if resources is not None:
            await resources.aclose()
        app.state.workflow = None
        logger.info("👋 资源已释放，应用关闭")


def create_app() -> FastAPI:
    app = FastAPI(title="xiaoxin KAS", version="0.1.0", lifespan=lifespan)
    app.include_router(router)
    return app


app = create_app()


if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
        server_header=False,
    )
