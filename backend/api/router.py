from fastapi import APIRouter
from backend.api.v1 import auth, resume, resume_optimize

router = APIRouter()

router.include_router(auth.router, prefix="/auth", tags=["认证"])
router.include_router(resume.router, prefix="/resume", tags=["简历审查"])
router.include_router(resume_optimize.router, prefix="/resume-optimize", tags=["简历优化"])

# localhost:8888/api/v1/auth/login
