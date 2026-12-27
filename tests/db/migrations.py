# 你如果有需要在项目启动之前执行的补丁sql 就在这里处理

import asyncio

from sqlalchemy import text

from backend.services.dependencies import AsyncSessionLocal

_MIGRATIONS: list[tuple[str, str]] = [
    # ("resume", 'alter table resume_views add column weight_score float')
]


#  项目启动前执行 fastapi有一个函数lifespan -> 补丁
async def run_migrations():
    print("开始执行数据库补丁")
    async with AsyncSessionLocal() as session:
        try:
            for name, sql in _MIGRATIONS:
                await session.execute(text(sql))
            await session.commit()
        except Exception as e:
            await session.rollback()
            print("数据库补丁执行出现异常", e)

    pass

# ✅ 关键：只有直接运行这个文件时才执行
if __name__ == "__main__":
    asyncio.run(run_migrations())