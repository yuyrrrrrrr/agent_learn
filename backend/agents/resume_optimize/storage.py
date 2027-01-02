# backend/agents/resume_optimize/storage.py
# 简历优化 Agent 的数据库读写辅助函数
# 节点函数通过这里落库（任务状态、优化迭代、逐字稿、面试问题），服务层也复用这里读取任务详情
import asyncio
import json
from typing import Any, Optional

from sqlalchemy import text

from backend.dependencies import AsyncSessionLocal
from backend.services.resume_optimize.resume_optimize_constants import (
    CREATE_TABLES_SQL,
    DELETE_QUESTIONS_BY_CATEGORY_SQL,
    DELETE_TRANSCRIPT_SQL,
    INSERT_ITERATION_SQL,
    INSERT_QUESTION_SQL,
    INSERT_REVIEW_SQL,
    INSERT_TASK_SQL,
    INSERT_TRANSCRIPT_SQL,
    SELECT_TASK_LIST_SQL,
    SELECT_TASK_SQL,
)

# update_task 允许更新的列白名单（防止动态 SQL 注入）
_TASK_COLUMNS = {
    "status",
    "target_position",
    "materials",
    "pdf_local_path",
    "review_structured",
    "review_dimension_scores",
    "review_weighted_score",
    "review_issues",
    "review_summary",
    "review_abstract",
    "optimized_resume",
    "optimize_score",
    "optimize_score_detail",
    "optimize_attempts",
    "optimize_iterations",
    "preview_pdf_path",
    "optimized_pdf_path",
    "selected_template",
    "transcript",
    "qa_rounds",
    "qa_items",
    "zip_path",
    "download_filename",
    "error_msg",
}

# 需要按 JSON 字符串写入的列（Postgres 会自动转成 jsonb）
_TASK_JSON_COLUMNS = {
    "materials",
    "review_structured",
    "review_dimension_scores",
    "review_issues",
    "review_summary",
    "optimized_resume",
    "optimize_score_detail",
    "optimize_iterations",
    "transcript",
    "qa_rounds",
    "qa_items",
}

# 读取时需要确保是 Python 对象的 JSON 列
_TASK_DECODE_JSON_COLUMNS = _TASK_JSON_COLUMNS | {"optimize_score_detail"}

_tables_ready = False
_tables_lock = asyncio.Lock()


def _to_json(value: Any) -> str:
    """把 Python 对象转成 JSON 字符串（兼容中文）。"""
    return json.dumps(value, ensure_ascii=False)


def _decode_json(value: Any) -> Any:
    """数据库返回的 jsonb 在某些驱动下可能是字符串，这里统一解码为 Python 对象。"""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return value
    return value


def _decode_task_row(row: Any) -> Optional[dict]:
    """把任务表一行映射转换为字典，并解码 JSON 字段。"""
    if row is None:
        return None
    data = dict(row)
    for key in _TASK_DECODE_JSON_COLUMNS:
        if key in data and data[key] is not None:
            data[key] = _decode_json(data[key])
    return data


async def ensure_resume_optimize_tables():
    """幂等创建简历优化 Agent 的全部业务表（首次调用时执行一次）。"""
    global _tables_ready
    if _tables_ready:
        return
    async with _tables_lock:
        if _tables_ready:
            return
        async with AsyncSessionLocal() as session:
            try:
                for _, sql in CREATE_TABLES_SQL:
                    await session.execute(text(sql))
                await session.commit()
                _tables_ready = True
            except Exception:
                await session.rollback()
                raise


async def create_task_and_review(
        *,
        task_id: str,
        review_id: str,
        student_id: str,
        tenant_id: str,
        target_position: str,
        materials: list[str],
        pdf_local_path: str,
        status: str,
) -> None:
    """在同一事务中创建 resume_reviews 记录和任务主表记录。

    resume_reviews 记录供原有简历审查 Agent 落库使用（不修改现有表结构与代码）。
    """
    await ensure_resume_optimize_tables()
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text(INSERT_REVIEW_SQL), {
                "id": review_id,
                "student_id": student_id,
                "tenant_id": tenant_id,
            })
            await session.execute(text(INSERT_TASK_SQL), {
                "id": task_id,
                "review_id": review_id,
                "student_id": student_id,
                "tenant_id": tenant_id,
                "status": status,
                "target_position": target_position,
                "materials": _to_json(materials),
                "pdf_local_path": pdf_local_path,
            })
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def update_task(task_id: str, **fields) -> None:
    """按白名单动态更新任务主表的字段（自动处理 jsonb 编码和 updated_at）。"""
    await ensure_resume_optimize_tables()
    if not fields:
        return
    sets: list[str] = []
    params: dict[str, Any] = {"task_id": task_id}
    for key, value in fields.items():
        if key not in _TASK_COLUMNS:
            raise ValueError(f"不支持更新的字段：{key}")
        sets.append(f"{key} = :{key}")
        if key in _TASK_JSON_COLUMNS and value is not None:
            params[key] = _to_json(value)
        else:
            params[key] = value
    sets.append("updated_at = now()")
    sql = f"UPDATE resume_optimize_tasks SET {', '.join(sets)} WHERE id = :task_id"
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text(sql), params)
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_task(task_id: str) -> Optional[dict]:
    """读取单个任务详情（JSON 字段已解码）。"""
    await ensure_resume_optimize_tables()
    async with AsyncSessionLocal() as session:
        row = (await session.execute(text(SELECT_TASK_SQL), {"id": task_id})).mappings().fetchone()
        return _decode_task_row(row)


async def list_tasks(student_id: str, tenant_id: str) -> list[dict]:
    """列出某个学生的全部简历优化任务（不含大字段）。"""
    await ensure_resume_optimize_tables()
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(text(SELECT_TASK_LIST_SQL), {
            "student_id": student_id,
            "tenant_id": tenant_id,
        })).mappings().fetchall()
        return [dict(r) for r in rows]


async def mark_task_failed(task_id: str, error_msg: str) -> None:
    """任务异常失败时更新状态和错误原因。"""
    try:
        await update_task(task_id, status="failed", error_msg=str(error_msg)[:2000])
    except Exception:
        # 失败兜底本身不能再抛异常，否则会掩盖原始错误
        pass


async def save_iteration(
        *,
        task_id: str,
        attempt_no: int,
        optimizer_provider: str,
        scorer_provider: str,
        score: float,
        dimension_scores: list[dict],
        feedback: dict,
        optimized_resume: dict,
) -> None:
    """写入/覆盖一轮「优化-打分」迭代明细。"""
    await ensure_resume_optimize_tables()
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text(INSERT_ITERATION_SQL), {
                "task_id": task_id,
                "attempt_no": attempt_no,
                "optimizer_provider": optimizer_provider,
                "scorer_provider": scorer_provider,
                "score": score,
                "dimension_scores": _to_json(dimension_scores),
                "feedback": _to_json(feedback),
                "optimized_resume": _to_json(optimized_resume),
            })
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def save_transcript(
        *,
        task_id: str,
        structured: dict,
        markdown: str,
        project_questions: list[dict],
) -> None:
    """保存面试逐字稿，并把逐字稿中的 7-10 个项目追问写入面试问题表（category=project）。"""
    await ensure_resume_optimize_tables()
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text(DELETE_TRANSCRIPT_SQL), {"task_id": task_id})
            await session.execute(text(INSERT_TRANSCRIPT_SQL), {
                "task_id": task_id,
                "structured": _to_json(structured),
                "markdown": markdown,
            })
            await session.execute(text(DELETE_QUESTIONS_BY_CATEGORY_SQL), {
                "task_id": task_id,
                "category": "project",
            })
            for idx, item in enumerate(project_questions, start=1):
                await session.execute(text(INSERT_QUESTION_SQL), {
                    "task_id": task_id,
                    "category": "project",
                    "question_no": idx,
                    "question": item.get("question", ""),
                    "answer": item.get("answer", ""),
                    "score": None,
                    "round_no": 1,
                    "passed": True,
                })
            await session.commit()
        except Exception:
            await session.rollback()
            raise
    # 同步任务主表的 transcript 字段，便于任务详情接口直接读取
    await update_task(task_id, transcript=structured)


async def save_common_questions(
        *,
        task_id: str,
        qa_items: list[dict],
        rounds: list[dict],
) -> None:
    """保存 20 个常见面试题与口语化答案（category=common），并更新任务表的轮次/结果字段。"""
    await ensure_resume_optimize_tables()
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text(DELETE_QUESTIONS_BY_CATEGORY_SQL), {
                "task_id": task_id,
                "category": "common",
            })
            for item in qa_items:
                await session.execute(text(INSERT_QUESTION_SQL), {
                    "task_id": task_id,
                    "category": "common",
                    "question_no": int(item.get("question_no", 0)),
                    "question": item.get("question", ""),
                    "answer": item.get("answer", ""),
                    "score": item.get("score"),
                    "round_no": int(item.get("round_no", 1)),
                    "passed": bool(item.get("passed", False)),
                })
            await session.commit()
        except Exception:
            await session.rollback()
            raise
    # 同步任务主表的最终结果与各轮记录（便于详情接口直接读取）
    await update_task(task_id, qa_items=qa_items, qa_rounds=rounds)
