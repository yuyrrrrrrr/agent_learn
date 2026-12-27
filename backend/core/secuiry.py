from datetime import datetime, timedelta

from fastapi import HTTPException
from passlib.context import CryptContext
import jwt

from backend.services.config import get_settings
from backend.core.logger import get_logger

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# 实现对密码的带盐加密

def get_password_hash(pwd: str) -> str:
    return pwd_context.hash(pwd)


# 验证明文和带盐加密的密码是否一致
def verify_password(pwd: str, hash_pwd: str) -> bool:
    return pwd_context.verify(pwd, hash_pwd)


settings = get_settings()


def create_access_token(payload: dict):
    data = payload.copy()  # data和原来的payload解除了引用关系
    # 需要设置过期时间
    data.update({"exp": datetime.utcnow() + timedelta(minutes=settings.jwt_access_token_expire_minutes)})
    return jwt.encode(data, settings.jwt_secret_key, settings.jwt_algorithm)


logger = get_logger(__name__)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret_key, settings.jwt_algorithm)
    except Exception as e:
        logger.info("token解析失败")
        raise HTTPException(status_code=401, detail="你的token已过期")
