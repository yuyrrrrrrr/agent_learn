import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.secuiry import verify_password
from backend.services.auth.auth_contants import login_sql


class AuthService:
    # 根据邮箱或者用户名查询用户
    @staticmethod
    async def query_user_by_name_or_email(val: str, db: AsyncSession):
        res = await db.execute(text(login_sql), {
            "val": val
        })
        return res.mappings().fetchone()

    @staticmethod
    async def check_password(pwd: str, pwd_hash: str):
        return await asyncio.to_thread(lambda: verify_password(pwd, pwd_hash))
