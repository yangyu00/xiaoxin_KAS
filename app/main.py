"""应用入口：app factory + lifespan 资源装配，不再使用模块级 global。"""
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

import uvicorn
from fastapi import FastAPI

from app.api.routes import router
from app.config.settings import get_settings
from app.core.agent.llm_clients import build_exec_llm
from app.core.agent.workflow import MultiAPIWorkflow
from app.core.tools.base.registry import tool_registry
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

        llm = build_exec_llm(settings)
        if settings.llm_health_check_on_startup:
            await llm.ainvoke([("human", "你好")])
            logger.info("✅ LLM 健康检查通过")

        app.state.workflow = MultiAPIWorkflow(llm, resources, settings)
        logger.info(
            "✅ Workflow 初始化完成，已注册工具 %d 个",
            len(tool_registry.get_all_tools("executor_tools")),
        )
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
