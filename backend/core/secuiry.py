'''
 1. 密码加密
 2. 判断密码是否和密文一致
 3. jwt生成token
 4. jwt解码token 得到token中存储的信息
'''
import asyncio
from typing import Callable, Awaitable, T

from backend.core.logger import get_logger
from passlib.context import CryptContext
import jwt
from datetime import datetime, timezone, timedelta
from backend.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

settings = get_settings()

logger = get_logger(__name__)


# 可以将函数调用重试n次 n取决于你传递的参数
# Callable[[int, str], 返回值类型]
# T 泛型参数 -> 没有具体类型 只有运行的时候才指明类型
# * 表示关键字参数和位置参数的分隔符 * 前面随便什么参数 后面必须是关键字参数
# max_attempts最大重试数量
# delay 每次重试之间的间隔是多久
# event 谁来调用这个函数
async def retry_async(
        func: Callable[[], Awaitable[T]],
        *,
        max_attempts: int = 2,
        delay: float = 1.0,
        event: str = ""

) -> T:
    for attempt in range(max_attempts):
        try:
            return await func()
        except Exception:
            # 如果此时走到这里 还进入异常 并且已经到了最后一次
            if attempt == max_attempts - 1:
                logger.error(event=event, message="达到最大重试次数")
                raise
            await asyncio.sleep(delay)
            pass
        pass
    pass


# 密码加密
def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


# 检查明文密码是否和密文密码一致
def verify_password(password, hashed_password) -> bool:
    return pwd_context.verify(password, hashed_password)


# 生成token
# token就是把一个字典数据加密成字符串
# 过期时间必须写在当前字典中的exp属性上 - 它是一个时间戳
def create_access_token(data: dict) -> str:
    # token的有效时间 是一个整数 它是一个时间戳
    payload = data.copy()  # 针对字典进行一次浅拷贝
    # 浅拷贝摆脱外层数据的引用关系
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    # expire = datetime.now(timezone.utc) + timedelta(seconds=3)

    payload.update({'exp': expire})  # 设置token的有效期
    # 基于我们自定义的密钥进行加密 只有基于这个密钥才能解密
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


# 第一个参数 是要加密的数据 第二个参数 是密钥 第三个参数 是加密算法

def decode_access_token(token: str) -> dict | None:
    # 如果key不对 或者你的token超时了 那么解码就会失败
    try:
        # 解码令牌
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        return payload
    except jwt.PyJWTError:

        return None
