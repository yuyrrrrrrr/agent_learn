from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.core.logger import get_logger
from backend.core.secuiry import create_access_token
from backend.dependencies import get_db, get_current_user
from backend.services.auth.auth_service import AuthService
from backend.services.auth.model import LoginRequest, LoginResponse

router = APIRouter()

logger = get_logger(__name__)


@router.post("/login")
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        row = await AuthService.query_user_by_name_or_email(req.username, db)
        if not row:
            raise HTTPException(status_code=400, detail="用户不存在")
        pwd_ok = await AuthService.check_password(req.password, row["password_hash"])
        if not pwd_ok:
            raise HTTPException(status_code=400, detail="用户名或者密码错误")
        token = create_access_token({
            "user_id": str(row["id"]),
            "tenant_id": row["tenant_id"],
            "role": row["role"]
        })
        return LoginResponse(
            access_token=token,
            role=row["role"],
            user_id=str(row["id"]),
            expires_in=get_settings().jwt_access_token_expire_minutes * 60
        )
    except Exception as e:
        logger.info("登录失败", error=e)
        raise e


@router.get("/me")
async def get_user(user=Depends(get_current_user)):
    return user
