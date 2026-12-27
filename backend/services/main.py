from fastapi import FastAPI
import uvicorn

from backend.services.config import get_settings
from backend.api import router as root_router

from backend.core.logger import configure_logging, get_logger

from backend.db.migrations import run_migrations
from contextlib import asynccontextmanager

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app):
    # 准备工作 配置日志 执行数据库补丁
    configure_logging()
    await run_migrations()
    logger.info("数据库补丁执行完成")
    yield


app = FastAPI(lifespan=lifespan)

app.include_router(root_router.router, prefix="/api/v1")

settings = get_settings()
if __name__ == '__main__':
    uvicorn.run(app, host=settings.app_host, port=settings.app_port)
