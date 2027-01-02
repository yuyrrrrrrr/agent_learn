from pydantic import BaseModel, Field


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
