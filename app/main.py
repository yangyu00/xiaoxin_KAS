import uvicorn
import logging
import traceback
from typing import AsyncIterator
from fastapi import FastAPI
from contextlib import asynccontextmanager
from starlette.responses import StreamingResponse
from app.config.settings import settings
from app.core.agent.llm_clients import exec_llm_client

from app.core.agent.workflow import MultiAPIWorkflow
from app.models.dtos import AiAlgoRequestDTO
from app.utils.gbase import get_asyncDB2
from app.utils.response_builder import build_error_response


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- 全局变量 ---
workflow = None
gbase_db_pool = None
gbase_db_instance = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global workflow, gbase_db_pool, gbase_db_instance
    logger.info("🚀 应用正在启动...")
    try:
        # --- 初始化 LLM 客户端 ---
        logger.info("🧠 正在检查 LLM 客户端...")
        health_check_response = await exec_llm_client.ainvoke([("human", "你好")])
        logger.info("✅ executor LLM 客户端初始化成功")
        logger.info(exec_llm_client.dict())

        # --- 初始化 Workflow ---
        logger.info("🔧 正在初始化 Workflow...")
        workflow = MultiAPIWorkflow(exec_llm_client=exec_llm_client)
        logger.info("✅ Workflow 初始化成功")

        # --- 初始化gbase数据库连接池 ---
        logger.info("💾 正在初始化gbase数据库连接池...")
        # GetAsyncDB2 返回 (pool, db_instance)
        gbase_db_pool, gbase_db_instance = await get_asyncDB2("opera")
        logger.info("✅ 数据库连接池初始化成功")

        yield
    except Exception as e:
        logger.critical(f"❌ 应用启动失败: {str(e)}")
        raise
    finally:
        logger.info("🧹 应用正在关闭，执行清理...")

        if gbase_db_instance:
            logger.info("💾 正在关闭gbase数据库连接池...")
            await gbase_db_instance.close()
            logger.info("✅ gbase数据库连接池已关闭")

        logger.info("👋 应用已关闭")


# --- 创建 FastAPI 实例 ---
app = FastAPI(title="Multi API", lifespan=lifespan)


# --- 修改路由处理函数 ---
@app.post("/multi_api")
async def multi_api(
        request: AiAlgoRequestDTO
):
    global workflow
    logger.info(f"入参详情: {request}")

    try:
        if not isinstance(workflow, MultiAPIWorkflow):
            raise RuntimeError("Workflow 未正确初始化")

        region_num = request.region_num or "999"

        # --- 返回流式响应 ---
        return StreamingResponse(
            workflow.astream(
                access_key=request.access_key,
                session_id=request.session_id,
                user_query=request.user_query,
                region_num=region_num,
                additional_info=request.additional_info,
                zc_query_parameter=request.zc_query_parameter,
                nk_query_parameter=request.nk_query_parameter
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no"
            }
        )

    except Exception as e:
        logger.error(f"{traceback.format_exc()}")
        return build_error_response(request.session_id, f"服务器内部错误: {str(e)}")


if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.API_HOST, port=settings.API_PORT, reload=False, server_header=False)
