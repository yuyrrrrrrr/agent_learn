from fastapi import APIRouter
from backend.api.v1 import auth

router = APIRouter()

router.include_router(auth.router, prefix="/auth", tags=["认证"])
# tags是给docs看文档中显示的
# fastapi文档的会有分组 tags就是分组的名称

# localhost:8888/auth/login
