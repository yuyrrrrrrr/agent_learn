# backend/services/resume_optimize/resume_optimize_service.py
# 简历优化 Agent 的服务层：负责 API 编排、图启动/续接、任务查询与下载文件校验
#
# 说明：
#   - 图使用自定义 SQLAlchemyCheckpointSaver 持久化到 Postgres，因此可以在「选择模板」的
#     另一个 HTTP 请求中通过 thread_id 恢复 HITL 中断；
#   - 简历审查阶段复用现有 ResumeService 的文件校验/临时保存与原有简历审查 Agent；
#   - 所有新增逻辑都在本模块及 resume_optimize 包内，不修改原有服务。
import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile
from langgraph.types import Command

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.checkpointer import SQLAlchemyCheckpointSaver
from backend.agents.resume_optimize.constants import (
    DEFAULT_TEMPLATE_ID,
    OPTIMIZE_SCORE_THRESHOLD,
    STATUS_DONE,
    STATUS_GENERATING,
    STATUS_PENDING,
    STATUS_REVIEWING,
    STATUS_WAITING_TEMPLATE,
)
from backend.agents.resume_optimize.graph import build_resume_optimize_graph
from backend.agents.resume_optimize.templates import (
    get_template,
    is_valid_template,
    list_templates,
    template_ids,
)
from backend.core.logger import get_logger
from backend.services.resume.resume_service import ResumeService

logger = get_logger(__name__)


def parse_materials(raw: str | None) -> list[str]:
    """解析前端传入的简历素材：支持 JSON 数组字符串或按换行分隔的纯文本。"""
    text = (raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return [str(item).strip() for item in data if str(item).strip()]
        except Exception:
            pass
    return [line.strip() for line in text.splitlines() if line.strip()]


def _iso(value) -> str | None:
    """把数据库时间字段转为 ISO 字符串，便于 JSON 返回。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _ensure_uuid(value: str) -> str:
    """校验路径参数中的任务 id 是否为合法 UUID，非法时按任务不存在处理。"""
    try:
        return str(uuid.UUID(str(value)))
    except Exception:
        raise HTTPException(status_code=404, detail="简历优化任务不存在")


class ResumeOptimizeService:
    # 全局唯一的图实例（含自定义 Postgres Checkpointer），所有任务通过 thread_id 隔离
    graph = build_resume_optimize_graph(SQLAlchemyCheckpointSaver())
    _tasks: set[asyncio.Task] = set()

    # ── 内部辅助 ──

    @classmethod
    def _spawn(cls, coro):
        """在后台启动协程并保留引用，防止被垃圾回收提前取消。"""
        task = asyncio.create_task(coro)
        cls._tasks.add(task)
        task.add_done_callback(cls._tasks.discard)
        return task

    @classmethod
    async def _invoke_graph(cls, task_id: str, graph_input) -> None:
        """后台执行图：首次运行传初始 State，HITL 续接传 Command(resume=...)。异常统一标记失败。"""
        config = {"configurable": {"thread_id": task_id}}
        try:
            await cls.graph.ainvoke(graph_input, config)
        except Exception as e:
            logger.error("简历优化-图执行失败", optimize_id=task_id, error=e)
            await storage.mark_task_failed(task_id, str(e))

    @classmethod
    async def _get_owned_task(cls, task_id: str, user: dict) -> dict:
        """读取任务并校验归属（学生 + 租户），不存在或越权统一返回 404。"""
        task_id = _ensure_uuid(task_id)
        await storage.ensure_resume_optimize_tables()
        task = await storage.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="简历优化任务不存在")
        if str(task.get("student_id")) != str(user.get("user_id")) or \
                str(task.get("tenant_id")) != str(user.get("tenant_id")):
            raise HTTPException(status_code=404, detail="简历优化任务不存在")
        return task

    @classmethod
    def _build_init_state(
            cls,
            *,
            task_id: str,
            review_id: str,
            user: dict,
            target_position: str,
            materials: list[str],
            pdf_local_path: str,
    ) -> dict:
        """构造 LangGraph 初始 State（包含全部字段，避免缺失字段带来的序列化问题）。"""
        return {
            "optimize_id": task_id,
            "review_id": review_id,
            "student_id": str(user.get("user_id", "")),
            "tenant_id": str(user.get("tenant_id", "")),
            "target_position": target_position,
            "materials": materials,
            "pdf_local_path": pdf_local_path,
            "review_structured": None,
            "review_dimension_scores": [],
            "review_weighted_score": 0.0,
            "review_issues": [],
            "review_summary": None,
            "review_abstract": "",
            "raw_text": "",
            "optimized_resume": None,
            "optimize_score": 0.0,
            "optimize_score_detail": [],
            "optimize_summary": "",
            "optimize_attempts": 0,
            "optimize_iterations": [],
            "last_optimizer_provider": "",
            "last_scorer_provider": "",
            "next_feedback": {},
            "template_catalog": [],
            "preview_pdf_path": "",
            "selected_template": "",
            "optimized_pdf_path": "",
            "transcript": None,
            "qa_rounds": [],
            "qa_items": [],
            "zip_path": "",
            "download_filename": "",
            "status": STATUS_REVIEWING,
            "error_msg": "",
        }

    # ── 创建任务并启动图 ──

    @classmethod
    async def create_and_start(
            cls,
            file: UploadFile,
            user: dict,
            target_position: str,
            materials: list[str],
    ) -> dict:
        """接收一份简历 PDF：保存临时文件 -> 建任务记录 -> 后台运行「审查 -> 优化」图。

        图会在优化完成后暂停在 HITL（等待用户选择模板），状态变为 waiting_template。
        """
        ResumeService.check_file(file)
        target_position = (target_position or "").strip() or "AI大模型应用工程师"
        pdf_local_path = await ResumeService.save_file_temp(file)

        await storage.ensure_resume_optimize_tables()
        task_id = str(uuid.uuid4())
        review_id = str(uuid.uuid4())
        try:
            await storage.create_task_and_review(
                task_id=task_id,
                review_id=review_id,
                student_id=str(user.get("user_id", "")),
                tenant_id=str(user.get("tenant_id", "")),
                target_position=target_position,
                materials=materials,
                pdf_local_path=pdf_local_path,
                status=STATUS_REVIEWING,
            )
        except Exception as e:
            logger.error("简历优化-创建任务失败", error=e)
            raise HTTPException(status_code=500, detail="创建简历优化任务失败")

        init_state = cls._build_init_state(
            task_id=task_id,
            review_id=review_id,
            user=user,
            target_position=target_position,
            materials=materials,
            pdf_local_path=pdf_local_path,
        )
        cls._spawn(cls._invoke_graph(task_id, init_state))
        logger.info("简历优化-任务已创建并启动图", optimize_id=task_id)
        return {
            "optimize_id": task_id,
            "review_id": review_id,
            "status": STATUS_REVIEWING,
        }

    # ── 查询任务详情 ──

    @classmethod
    def _serialize_detail(cls, task: dict) -> dict:
        """把任务表记录整理成前端可读的详情结构（含下载链接与模板列表）。"""
        task_id = str(task["id"])
        status = task.get("status") or STATUS_PENDING
        threshold = OPTIMIZE_SCORE_THRESHOLD
        score = float(task.get("optimize_score") or 0.0)
        preview_path = task.get("preview_pdf_path") or ""
        download_url = (
            f"/api/v1/resume-optimize/tasks/{task_id}/download"
            if status == STATUS_DONE and task.get("zip_path")
            else None
        )
        templates = list_templates()
        return {
            "optimize_id": task_id,
            "review_id": str(task.get("review_id")) if task.get("review_id") else None,
            "status": status,
            "target_position": task.get("target_position", ""),
            "materials": task.get("materials") or [],
            "error_msg": task.get("error_msg") or "",
            # 简历审查 Agent 的结果
            "review": {
                "structured": task.get("review_structured"),
                "weighted_score": task.get("review_weighted_score"),
                "dimension_scores": task.get("review_dimension_scores") or [],
                "issues": task.get("review_issues") or [],
                "summary": task.get("review_summary"),
            },
            # 简历优化 + 多轮打分结果
            "optimization": {
                "score": score if task.get("optimize_attempts") else None,
                "threshold": threshold,
                "passed": score >= threshold if task.get("optimize_attempts") else None,
                "attempts": task.get("optimize_attempts") or 0,
                "score_detail": task.get("optimize_score_detail") or [],
                "iterations": task.get("optimize_iterations") or [],
                "optimized_resume": task.get("optimized_resume"),
            },
            # HITL 模板选择信息
            "template": {
                "default_template": DEFAULT_TEMPLATE_ID,
                "selected_template": task.get("selected_template") or "",
                "preview_url": (
                    f"/api/v1/resume-optimize/tasks/{task_id}/preview" if preview_path else None
                ),
                "templates": templates,
            },
            # 逐字稿与 20 个高频面试题
            "transcript": task.get("transcript"),
            "qa": {
                "count": len(task.get("qa_items") or []),
                "rounds": len(task.get("qa_rounds") or []),
                "items": task.get("qa_items") or [],
            },
            # 下载信息
            "download_url": download_url,
            "download_filename": task.get("download_filename") or "",
            "created_at": _iso(task.get("created_at")),
            "updated_at": _iso(task.get("updated_at")),
        }

    @classmethod
    async def get_task_detail(cls, task_id: str, user: dict) -> dict:
        """获取任务详情（含审查结果、优化分数、模板列表、预览/下载链接）。"""
        task = await cls._get_owned_task(task_id, user)
        return cls._serialize_detail(task)

    @classmethod
    async def list_tasks(cls, user: dict) -> dict:
        """获取当前用户的简历优化任务列表。"""
        await storage.ensure_resume_optimize_tables()
        rows = await storage.list_tasks(
            student_id=str(user.get("user_id", "")),
            tenant_id=str(user.get("tenant_id", "")),
        )
        items = []
        for row in rows:
            task_id = str(row["id"])
            status = row.get("status")
            items.append({
                "optimize_id": task_id,
                "status": status,
                "target_position": row.get("target_position", ""),
                "optimize_score": row.get("optimize_score"),
                "optimize_attempts": row.get("optimize_attempts") or 0,
                "selected_template": row.get("selected_template") or "",
                "download_url": (
                    f"/api/v1/resume-optimize/tasks/{task_id}/download"
                    if status == STATUS_DONE and row.get("zip_path") else None
                ),
                "error_msg": row.get("error_msg") or "",
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
            })
        return {"items": items, "total": len(items)}

    # ── HITL：模板选择后恢复图 ──

    @classmethod
    async def select_template(cls, task_id: str, template_id: str, user: dict) -> dict:
        """用户在 HITL 选择模板：校验状态 -> 后台恢复图（Command(resume=template_id)）。"""
        if not is_valid_template(template_id):
            raise HTTPException(
                status_code=400,
                detail=f"模板不存在，可选模板：{', '.join(template_ids())}",
            )
        task = await cls._get_owned_task(task_id, user)
        status = task.get("status")
        if status != STATUS_WAITING_TEMPLATE:
            if status == STATUS_DONE:
                raise HTTPException(status_code=400, detail="任务已完成，无需重复选择模板")
            if status == STATUS_GENERATING:
                raise HTTPException(status_code=400, detail="模板已选择，正在生成中，请稍候")
            raise HTTPException(status_code=400, detail=f"当前状态（{status}）不支持选择模板")

        # 先切状态，避免并发重复触发恢复
        await storage.update_task(
            task_id,
            status=STATUS_GENERATING,
            selected_template=template_id,
        )
        logger.info("简历优化-恢复图执行后续节点", optimize_id=task_id, template_id=template_id)
        cls._spawn(cls._invoke_graph(task_id, Command(resume=template_id)))
        return {
            "optimize_id": task_id,
            "status": STATUS_GENERATING,
            "selected_template": template_id,
            "template": get_template(template_id),
        }

    # ── 预览 / 下载文件 ──

    @classmethod
    async def get_preview_file(cls, task_id: str, user: dict) -> tuple[str, str]:
        """返回默认模板预览 PDF 的本地路径（供前端展示）。"""
        task = await cls._get_owned_task(task_id, user)
        preview_path = task.get("preview_pdf_path") or ""
        if not preview_path or not Path(preview_path).exists():
            raise HTTPException(status_code=404, detail="预览文件不存在或尚未生成")
        return preview_path, f"resume_preview_{str(task['id'])[:8]}.pdf"

    @classmethod
    async def get_download_file(cls, task_id: str, user: dict) -> tuple[str, str]:
        """返回最终 zip 压缩包的本地路径与下载文件名。"""
        task = await cls._get_owned_task(task_id, user)
        if task.get("status") != STATUS_DONE:
            raise HTTPException(status_code=400, detail="任务尚未完成，暂时无法下载")
        zip_path = task.get("zip_path") or ""
        if not zip_path or not Path(zip_path).exists():
            raise HTTPException(status_code=404, detail="压缩包不存在或已过期")
        filename = task.get("download_filename") or f"resume_optimize_{str(task['id'])[:8]}.zip"
        return zip_path, filename
