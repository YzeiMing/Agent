import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from backend.app.api.routes import ask, upload, auth, admin, kb, feedback
from backend.app.core.database import async_engine, Base

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 创建所有表（生产环境应使用Alembic迁移）
async def create_tables():
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("应用启动")
    async def startup():
        await create_tables()
    await startup()
    yield
    logger.info("应用关闭")
    await async_engine.dispose()

app = FastAPI(title='AI知识库问答系统',lifespan=lifespan)

# 注册路由
app.include_router(auth.router) # 注册、登录
app.include_router(upload.router)
app.include_router(ask.router)

app.include_router(admin.router)
app.include_router(kb.router)      # 知识库管理
app.include_router(feedback.router)


@app.get("/")
def root():
    return {"message": "Hello World"}
