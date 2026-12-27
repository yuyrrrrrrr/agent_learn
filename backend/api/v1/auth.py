import asyncio

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.config import get_settings
from backend.core.secuiry import verify_password, create_access_token
from backend.services.dependencies import get_db

router = APIRouter()  # 子路由


class LoginRequest(BaseModel):
    """登录请求体。"""
    username: str = Field(..., description="用户名或邮箱")
    password: str = Field(..., description="密码")


class LoginResponse(BaseModel):
    """登录成功的响应体。"""
    access_token: str  # JWT 令牌
    token_type: str = "bearer"  # 令牌类型，固定 bearer
    expires_in: int  # 有效期（秒）
    role: str  # 用户角色
    user_id: str  # 用户ID


@router.post("/login")
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        print(req)
        # 查sql 找用户名或者邮箱
        select_sql = '''
        select id,username, email, password_hash, role, tenant_id from users where username =:username or email = :username limit 1
        '''
        res = await db.execute(text(select_sql), {
            "username": req.username
        })
        row = res.fetchone()  # 取字典
        if not row:
            raise HTTPException(status_code=400, detail="用户记录不存在")
        pwd_hash = row.password_hash  # 取值到密文
        # asyncio.to_thread(verify_password, req.password, pwd_hash)
        if not await asyncio.to_thread(lambda: verify_password(req.password, pwd_hash)):
            raise HTTPException(status_code=400, detail="用户密码错误")
        token = await asyncio.to_thread(lambda: create_access_token({
            "user_id": str(row.id),  # 当前用户的id
            "tenant_id": row.tenant_id,  # 当前用户的租户id
            "role": row.role  # 当前用户的角色
        }))
        return LoginResponse(
            access_token=token,
            user_id=str(row.id),
            role=row.role,
            expires_in=get_settings().jwt_access_token_expire_minutes * 60
        )
        # return {
        #     "token": token
        # }
    except Exception as e:
        print("登录失败-----------------------------")
        raise HTTPException(status_code=500, detail=str(e))
    pass
