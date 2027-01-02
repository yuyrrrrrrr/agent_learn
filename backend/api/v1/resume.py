from fastapi import APIRouter, Depends, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logger import get_logger
from backend.dependencies import get_current_user, get_db
from backend.services.resume.resume_service import ResumeService

router = APIRouter()
logger = get_logger(__name__)


@router.post("/upload")
async def upload(file: UploadFile = File(...), user: dict = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    ResumeService.check_file(file)
    pdf_local_path = await ResumeService.save_file_temp(file)
    review_id = await ResumeService.insert_resume(user, db)
    ResumeService.start_graph(review_id, pdf_local_path, user)
    return {"review_id": review_id}


@router.get("/reviews/{review_id}")
async def get_reviews_detail(review_id: str, user: dict = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    return await ResumeService.get_resume_detail(review_id, db)


@router.delete("/reviews/{review_id}")
async def del_reviews(review_id: str, user: dict = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    logger.info("开始删除简历")
    await ResumeService.del_resume(review_id, db)
    logger.info("删除简历成功")
    return {}


@router.get("/reviews")
async def get_reviews_list(user: dict = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    res = await ResumeService.get_resume_list(user, db)
    return {"items": res, "total": len(res)}
