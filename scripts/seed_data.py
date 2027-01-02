import asyncio

from sqlalchemy import text

from backend.services.dependencies import AsyncSessionLocal
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

users = [
    {"username": "admin", "email": "admin@eduagent.local", "pwd": "123456", "role": "admin"},
    {"username": "teacher01", "email": "teacher01@eduagent.local", "pwd": "123456", "role": "teacher"},
    {"username": "student01", "email": "student01@eduagent.local", "pwd": "123456", "role": "student"},
    {"username": "student02", "email": "student02@eduagent.local", "pwd": "123456", "role": "student"},
]

insert_sql = '''
 insert into users (username, email, password_hash, role) values
 (:username, :email,:pwd, :role) on conflict do nothing
'''


async def main():
    async with AsyncSessionLocal() as session:
        try:
            for user in users:
                await session.execute(text(insert_sql), {
                    "username": user.get("username"),
                    "email": user.get("email"),
                    "pwd": pwd_context.hash(user.get("pwd")),
                    "role": user.get("role")
                })
            await session.commit()
            print(f"成功灌入{len(users)}条数据")
        except Exception as e:
            await session.rollback()
            print("数据灌入失败", e)
        pass
    pass


if __name__ == '__main__':
    asyncio.run(main())
