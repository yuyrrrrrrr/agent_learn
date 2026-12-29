# 提供数据库会话给其他模块使用
# pg
import asyncio

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from backend.config import get_settings
from backend.core.secuiry import decode_access_token

# 提供依赖注入函数 给fastapi使用

# 1. 创建引擎
engine = create_async_engine(
    url=get_settings().database_url,
    pool_size=20,
    max_overflow=20
)
# 2.创建数据会话对象

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


# 3.提供一个依赖注入函数给fastapi使用
async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            raise e  # 这里一定要向上抛出错误 否则错误在这里就被吞掉了


async def get_current_user(params: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    # 这就是用户请求头带过来的token
    return await asyncio.to_thread(lambda: decode_access_token(params.credentials))
