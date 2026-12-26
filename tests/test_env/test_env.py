# 测试postgresql
import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from pymilvus import connections


# 测试milvus联通


async def check_postgresql():
    print("测试pg的数据库连接")
    # 1.创建引擎
    engine = create_async_engine(
        "postgresql+asyncpg://root:123456@localhost:5433/hz_edu_agent"
    )
    # 2.创建会话
    local = async_sessionmaker(engine)
    async with local() as session:
        res = await session.execute(text("select 10"))
        if res.scalar() == 10:
            print("pg连接成功")


async def check_milvus():
    print("测试milvus的数据库连接")
    connections.connect(host="localhost", port=19531, alias="default")
    print("milvus连接成功")


async def main():
    task1 = asyncio.create_task(check_postgresql())
    task2 = asyncio.create_task(check_milvus())
    await task1
    await task2


if __name__ == '__main__':
    asyncio.run(main())
