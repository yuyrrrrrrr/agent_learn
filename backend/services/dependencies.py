# 提供数据库会话给其他模块使用
# pg
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from backend.services.config import get_settings


settings = get_settings()
# 提供依赖注入函数 给fastapi使用

# 1. 创建引擎
engine = create_async_engine(
    url=settings.database_url,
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

# http状态码
# 2xx 200 201 202  204 (一律成功)
# 3xx(基本成功) 服务器转发
# 4xx (前端的问题) 401(jw token过期或者没传) 400(参数不全或者参数格式有问题) 403(forbidden-被禁止访问) 404（找不到地址） 405
# 5xx (服务器异常) 500 (服务器挂掉了)
