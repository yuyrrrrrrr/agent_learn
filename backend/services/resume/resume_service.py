import asyncio
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents.resume.graph import build_resume_graph
from backend.agents.resume.state import ResumeState
from backend.services.resume.resume_constants import (
    DELETE_RESUME_SQL,
    INSERT_RESUME_SQL,
    MAX_FILE_SIZE,
    SELECT_RESUME_DETAIL,
    SELECT_RESUME_LIST,
    SUPPORT_EXT,
)


class ResumeService:
    graph = build_resume_graph()
    _tasks: set[asyncio.Task] = set()

    @classmethod
    async def del_resume(cls, review_id: str, db: AsyncSession):
        res = await db.execute(text(DELETE_RESUME_SQL), {"id": review_id})
        if res.rowcount == 0:
            raise HTTPException(status_code=400, detail="您删除的记录不存在")

    @classmethod
    def check_file(cls, file: UploadFile):
        suffix = Path(file.filename or "").suffix.lower().lstrip(".")
        if suffix not in SUPPORT_EXT:
            raise HTTPException(status_code=400, detail="文件格式不支持")
        if file.size is not None and file.size > MAX_FILE_SIZE:
            raise HTTPException(status_code=400, detail="文件大小超出限制")

    @classmethod
    async def save_file_temp(cls, file: UploadFile):
        suffix = Path(file.filename or "").suffix.lower()
        pdf_local_path = str(Path(tempfile.gettempdir()) / f"{uuid.uuid4()}{suffix}")
        content = await file.read()
        with open(pdf_local_path, "wb") as output:
            output.write(content)
        return pdf_local_path

    @classmethod
    async def insert_resume(cls, user: dict, db: AsyncSession):
        res = await db.execute(text(INSERT_RESUME_SQL), {
            "student_id": user["user_id"],
            "tenant_id": user["tenant_id"]
        })
        return str(res.fetchone().id)

    @classmethod
    def start_graph(cls, review_id: str, pdf_local_path: str, user: dict):
        init_state: ResumeState = {
            "target_position": "AI大模型应用工程师",
            "messages": [],
            "student_id": user["user_id"],
            "tenant_id": user["tenant_id"],
            "review_id": review_id,
            "pdf_minio_path": "",
            "pdf_local_path": pdf_local_path,
            "raw_text": "",
            "page_count": 0,
            "structured": None,
            "abstract": "",
            "dimension_scores": [],
            "weighted_score": 0.0,
            "issues": [],
            "summary": None,
            "summary_scores": "",
            "high_issues": "",
            "summary_dim_qa_str": "",
            "summary_dim_score_str": "",
            "fallback_used": False,
            "fallback_bool": False,
            "structured_output": None
        }
        task = asyncio.create_task(cls.graph.ainvoke(init_state))
        cls._tasks.add(task)
        task.add_done_callback(cls._tasks.discard)

    @classmethod
    async def get_resume_list(cls, user: dict, db: AsyncSession):
        res = await db.execute(text(SELECT_RESUME_LIST), {
            "student_id": user["user_id"],
            "tenant_id": user["tenant_id"]
        })
        return res.mappings().all()

    @classmethod
    async def get_resume_detail(cls, review_id: str, db: AsyncSession):
        res = await db.execute(text(SELECT_RESUME_DETAIL), {"id": review_id})
        row = res.mappings().fetchone()
        if not row:
            raise HTTPException(status_code=400, detail="简历不存在")
        created_at = row["created_at"]
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if row["status"] in {"pending", "processing"} and (
            datetime.now(timezone.utc) - created_at
        ).total_seconds() > 300:
            return {"status": "failed", "review_id": review_id, "error_msg": "简历审查失败，请稍后重试"}
        return row
