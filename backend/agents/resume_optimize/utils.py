# backend/agents/resume_optimize/utils.py
# 简历优化 Agent 的通用工具函数（不含节点逻辑）
import json
import re
import tempfile
from pathlib import Path
from typing import Any

from backend.agents.resume.utils import SIX_DIMENSIONS
from backend.agents.resume_optimize.constants import (
    PROVIDER_LABELS,
    QA_PASS_SCORE,
)
from backend.agents.resume_optimize.state import OptimizeScoreResult


def get_task_temp_dir(optimize_id: str) -> Path:
    """获取某个优化任务的本地临时目录（自动创建），用于存放 PDF、Markdown 与 zip 产物。

    目录位于系统临时目录 /resume_optimize/{optimize_id} 下，任务结束后由下载接口读取。
    """
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(optimize_id or "unknown"))
    path = Path(tempfile.gettempdir()) / "resume_optimize" / safe_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def truncate_text(text: str | None, limit: int = 5000) -> str:
    """截断过长文本，避免超出大模型上下文窗口（与审查 Agent 保持一致：默认前 5000 字）。"""
    text = text or ""
    return text if len(text) <= limit else text[:limit]


def format_materials(materials: list[str] | None) -> str:
    """把用户提供的简历素材列表格式化成提示词中的编号列表。"""
    items = [str(m).strip() for m in (materials or []) if str(m).strip()]
    if not items:
        return "（用户未提供额外素材，请严格基于简历审查结果优化）"
    return "\n".join(f"{idx}. {item}" for idx, item in enumerate(items, start=1))


def dumps_json(value: Any) -> str:
    """把任意结构化数据序列化为中文可读 JSON 字符串，用于拼接提示词。"""
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def compute_weighted_score(dimension_scores: list[dict]) -> float:
    """按 SIX_DIMENSIONS 的权重计算六维度加权综合分（0-100，保留 2 位小数）。

    dimension_scores 中每项需包含 weight 与 score；若权重缺失则按维度名回查标准权重。
    """
    weight_by_name = {d["name"]: d["weight"] for d in SIX_DIMENSIONS}
    total = 0.0
    for item in dimension_scores:
        weight = item.get("weight")
        if weight is None:
            weight = weight_by_name.get(item.get("dimension", ""), 0.0)
        try:
            score = float(item.get("score", 0) or 0)
        except (TypeError, ValueError):
            score = 0.0
        # 把分数限制在 0-100，防止模型返回异常值污染加权结果
        score = max(0.0, min(100.0, score))
        total += score * float(weight)
    return round(total, 2)


def score_result_to_detail(score_result: OptimizeScoreResult) -> tuple[list[dict], float, str]:
    """把 LLM 返回的 OptimizeScoreResult 转换成统一结构的六维度明细、加权分和总评。

    返回：
      detail: list[dict]，每项含 key/dimension/weight/score/issues/suggestions，顺序与 SIX_DIMENSIONS 一致
      weighted: 加权综合分（代码层计算，不信任模型自己算的分数）
      overall_comment: 打分模型的总评
    """
    detail: list[dict] = []
    for dim in SIX_DIMENSIONS:
        key = dim["key"]
        judgement = getattr(score_result, key)
        raw_score = float(judgement.score)
        score = max(0.0, min(100.0, raw_score))
        detail.append({
            "key": key,
            "dimension": dim["name"],
            "weight": dim["weight"],
            "score": int(round(score)),  # 维度分保持整数，与审查结果展示一致
            "issues": list(judgement.issues or []),
            "suggestions": list(judgement.suggestions or []),
        })
    weighted = compute_weighted_score(detail)
    return detail, weighted, score_result.overall_comment or ""


def build_next_feedback(detail: list[dict], overall_comment: str, weighted: float) -> dict:
    """整理交给下一轮优化模型的打分反馈（总分 + 各维度剩余问题与建议）。"""
    dimensions = []
    for item in detail:
        dimensions.append({
            "dimension": item.get("dimension", ""),
            "score": item.get("score", 0),
            "issues": item.get("issues", []),
            "suggestions": item.get("suggestions", []),
        })
    return {
        "score": weighted,
        "overall_comment": overall_comment,
        "dimensions": dimensions,
    }


def provider_label(provider: str) -> str:
    """获取模型角色对应的中文展示名。"""
    return PROVIDER_LABELS.get(provider, provider)


def is_answer_passed(score: Any) -> bool:
    """面试题单题判定：分数必须严格高于 7 分才通过（需求 13）。"""
    try:
        return float(score) > QA_PASS_SCORE
    except (TypeError, ValueError):
        return False
