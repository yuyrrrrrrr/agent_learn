# 这里就是一堆的补丁脚本

# 定义补丁脚本
'''
比如你发现简历审查中缺少了一个权重字段，没有地方存储综合得分， 需要动态添加一个字段

'''
from typing import Tuple

from sqlalchemy import text

from backend.dependencies import AsyncSessionLocal

sql_list: list[Tuple[str, str]] = [
    (
        "添加简历审查表的虚拟删除字段",
        "alter table resume_reviews add column if not exists is_deleted bool default false"
    ),
    (
        "添加简历审查表中的权重分字段",
        "alter table resume_reviews add column if not exists weighted_score float"
    ),
]


async def run_migrations():
    print("开始执行数据库补丁")
    async with AsyncSessionLocal() as session:
        try:
            for name, sql in sql_list:
                await session.execute(text(sql))
                pass
            await session.commit()
        except Exception as e:
            await session.rollback()
            raise e
    print("执行数据库补丁成功")
